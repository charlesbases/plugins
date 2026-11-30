"""Expose the tool catalog before the game is selected, then hand stdio to its MCP SDK."""

import argparse
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS.parent / "src"))

from pixelwright.errors import PixelwrightError
from pixelwright.process import owned_subprocess
from pixelwright.project_env import PYTHON_FLAGS, check_cancelled, prepare_project, project_directory
from pixelwright.storage import Asset

PROTOCOL = "io.modelcontextprotocol/protocolVersion"
CONTRACT = SCRIPTS.parent / "skills/pixelwright/references/spec.md"


def encode(message: dict) -> bytes:
    return (json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


class ClientInput:
    def __init__(self, source):
        self.pending = deque()
        self.changed = threading.Condition()
        self.closed = False
        self.active = None
        threading.Thread(target=self._read, args=(source,), daemon=True).start()

    @staticmethod
    def _is_cancel(line, request_id):
        try:
            msg = json.loads(line)
        except ValueError:
            return False
        return (isinstance(msg, dict) and msg.get("method") == "notifications/cancelled"
                and isinstance(msg.get("params"), dict) and msg["params"].get("requestId") == request_id)

    def _read(self, source):
        try:
            for line in source:
                with self.changed:
                    if self.active and self._is_cancel(line, self.active[0]):
                        self.active[1].set()
                    self.pending.append(line)
                    self.changed.notify()
        finally:
            with self.changed:
                self.closed = True
                if self.active:
                    self.active[1].set()
                self.changed.notify()

    def __iter__(self):
        while True:
            with self.changed:
                self.changed.wait_for(lambda: self.pending or self.closed)
                if not self.pending:
                    return
                line = self.pending.popleft()
            yield line

    @contextmanager
    def preparing(self, request_id):
        stopped = threading.Event()
        with self.changed:
            self.active = (request_id, stopped)
            if self.closed or any(self._is_cancel(line, request_id) for line in self.pending):
                stopped.set()
        try:
            yield stopped
        finally:
            with self.changed:
                self.active = None

    def handoff(self, stopped, worker_input, request):
        # 取消通知和首次执行以同一把锁确定先后；移交后由 SDK 处理取消。
        with self.changed:
            check_cancelled(stopped)
            worker_input.write(encode(request))
            worker_input.flush()
            self.active = None


def stream_input(source, destination):
    try:
        for block in source:
            destination.write(block)
            destination.flush()
    except (OSError, ValueError):
        pass
    finally:
        try:
            destination.close()
        except OSError:
            pass


def sdk_handshake(worker, opening, stopped):
    replies = queue.Queue(maxsize=1)

    def exchange():
        try:
            worker.stdin.write(encode(opening))
            worker.stdin.flush()
            reply = worker.stdout.readline()
        except (OSError, ValueError) as exc:
            reply = exc
        replies.put(reply)

    threading.Thread(target=exchange, daemon=True).start()
    deadline = time.monotonic() + 60
    while True:
        check_cancelled(stopped)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise PixelwrightError("environment_error", "The project MCP SDK handshake timed out.")
        try:
            response = replies.get(timeout=min(remaining, 0.2))
        except queue.Empty:
            continue
        if isinstance(response, Exception):
            raise response
        return response


def serve_project(source, output, root: Path, initialize: dict | None, first: dict, stopped):
    python = prepare_project(str(root), stopped)
    env = dict(os.environ, PIXELWRIGHT_BOUND_PROJECT=str(root))
    with owned_subprocess([str(python), *PYTHON_FLAGS, str(SCRIPTS / "server.py")], cwd=root, env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        # 握手时 SDK 尚未启动。重放协商，再逐字节转发首个工具请求、通知和后续请求。
        opening = initialize or {"jsonrpc": "2.0", "id": "activate", "method": "server/discover",
                                 "params": {"_meta": first["params"]["_meta"]}}
        response = sdk_handshake(worker, opening, stopped)
        if not response or "result" not in json.loads(response):
            raise PixelwrightError("environment_error", f"The MCP SDK could not start with {python}. See stderr.")
        if initialize:
            worker.stdin.write(encode({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        source.handoff(stopped, worker.stdin, first)
        threading.Thread(target=stream_input, args=(source, worker.stdin), daemon=True).start()
        while block := worker.stdout.read1(65536):
            output.write(block)
            output.flush()
        return worker.wait()


def first_project(name: str, args: dict) -> Path | None:
    if name == "doctor" and args.get("asset_path") is not None and args.get("aseprite_path") is not None:
        raise PixelwrightError("plan_invalid", "Supply asset_path or aseprite_path, not both.")
    if args.get("project_root") is not None:
        return project_directory(args["project_root"])
    if args.get("asset_path") is not None:
        if not isinstance(args["asset_path"], str):
            raise PixelwrightError("path_error", "Supply a native absolute asset_path.")
        _, marker = Asset.read_marker(args["asset_path"])
        root = project_directory(marker["project_root"])
        if (root / ".venv/pyvenv.cfg").is_file():
            return root
        raise PixelwrightError("project_required", f"Pass project_root={str(root)!r} to doctor to prepare this asset's game.")
    if name == "doctor":
        return None
    raise PixelwrightError("project_required", "Supply the game's absolute project_root to doctor or create_asset.")


def standalone_doctor(args: dict):
    path = args.get("aseprite_path")
    if path is not None and not isinstance(path, str):
        raise PixelwrightError("path_error", "aseprite_path must be a native absolute path.")
    try:
        from pixelwright.server import doctor
    except ImportError as exc:
        raise PixelwrightError("project_required", "Pass the game's absolute project_root to doctor to prepare its .venv.") from exc
    return doctor(aseprite_path=path).model_dump(mode="json", by_alias=True, exclude_none=True)


def tool_failure(exc: PixelwrightError) -> dict:
    value = exc.result()
    return {"isError": True, "structuredContent": value, "content": [{"type": "text", "text": json.dumps(value)}]}


class Discovery:
    def __init__(self):
        self.catalog = json.loads((SCRIPTS / "catalog.json").read_text(encoding="utf-8"))
        self.schemas = {tool["name"]: tool["inputSchema"] for tool in self.catalog["tools/list"]["tools"]}
        self.initialize = None

    def describe(self, message, modern):
        method = message["method"]
        if method == "initialize":
            offered = message["params"].get("protocolVersion")
            result = dict(self.catalog["initialize"])
            if offered in self.catalog["handshake_versions"]:
                result["protocolVersion"] = offered
            self.initialize = message
            return result
        if method == "server/discover" and modern:
            return self.catalog[method]
        if method == "ping":
            return {}
        if method in ("tools/list", "resources/list"):
            return self.catalog[method]
        if method == "resources/templates/list":
            return {"resourceTemplates": []}
        if method == "prompts/list":
            return {"prompts": []}
        if method == "resources/read" and message["params"].get("uri") == "pixelwright://contract":
            return {"contents": [{"uri": "pixelwright://contract", "mimeType": "text/markdown", "text": CONTRACT.read_text(encoding="utf-8")}]}
        return None

    def tool_arguments(self, params):
        name, args = params.get("name"), params.get("arguments", {})
        if not isinstance(name, str) or name not in self.schemas or not isinstance(args, dict):
            raise PixelwrightError("plan_invalid", "Supply a registered tool and an arguments object.")
        schema = self.schemas[name]
        unknown = set(args) - schema["properties"].keys()
        if unknown:
            raise PixelwrightError("plan_invalid", f"Unsupported tool arguments: {sorted(unknown)}")
        missing = set(schema.get("required", [])) - args.keys()
        if missing:
            raise PixelwrightError("plan_invalid", f"Missing required arguments: {sorted(missing)}")
        return name, args


def serve(source, output):
    discovery = Discovery()
    for line in source:
        try:
            message = json.loads(line)
        except (ValueError, UnicodeError):
            output.write(encode({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}))
            output.flush()
            continue
        if not isinstance(message, dict) or "id" not in message:
            continue
        method, params = message.get("method"), message.get("params", {})
        reply = {"jsonrpc": "2.0", "id": message["id"]}
        if not isinstance(params, dict) or not isinstance(method, str) or message.get("jsonrpc") != "2.0":
            reply["error"] = {"code": -32600, "message": "Invalid request"}
        else:
            message["params"] = params
            meta = params.get("_meta", {})
            modern = isinstance(meta, dict) and meta.get(PROTOCOL) in discovery.catalog["server/discover"]["supportedVersions"]
            if not modern and discovery.initialize is None and method not in ("initialize", "ping"):
                reply["error"] = {"code": -32601 if method == "server/discover" else -32600, "message": "Initialize the connection first."}
            elif method == "tools/call":
                try:
                    name, args = discovery.tool_arguments(params)
                    root = first_project(name, args)
                    if root is not None:
                        with source.preparing(message["id"]) as stopped:
                            return serve_project(source, output, root, discovery.initialize, message, stopped)
                    reply["result"] = standalone_doctor(args)
                except PixelwrightError as exc:
                    if exc.code == "request_cancelled":
                        reply["error"] = {"code": -32800, "message": str(exc)}
                    else:
                        reply["result"] = tool_failure(exc)
                except (OSError, ValueError) as exc:
                    reply["result"] = tool_failure(PixelwrightError("environment_error", f"Cannot prepare the project runtime: {exc}"))
            else:
                result = discovery.describe(message, modern)
                if result is None:
                    reply["error"] = {"code": -32601, "message": f"Unknown method or resource: {method}"}
                else:
                    reply["result"] = result
            if modern and "result" in reply and method not in ("initialize", "server/discover", "ping"):
                defaults = discovery.catalog["server/discover"]
                reply["result"] = {**{k: defaults[k] for k in ("_meta", "ttlMs", "cacheScope", "resultType")}, **reply["result"]}
        output.write(encode(reply))
        output.flush()
    return 0


def terminate(signum, _frame):
    # Unwind the owned subprocess and its process group before releasing the setup lock.
    raise SystemExit(128 + signum)


def main():
    if os.name != "nt":
        signal.signal(signal.SIGTERM, terminate)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-project", metavar="ABSOLUTE_GAME_ROOT", help="Prepare dependencies before an MCP host's first-call timeout.")
    options = parser.parse_args()
    if options.prepare_project is not None:
        try:
            print(prepare_project(options.prepare_project))
        except (PixelwrightError, OSError, ValueError) as exc:
            parser.exit(1, f"{exc}\n")
        return 0
    # 独立读取器在切换解释器时保留已经预读的输入。
    source = open(sys.stdin.fileno(), "rb", closefd=False)
    try:
        return serve(ClientInput(source), sys.stdout.buffer)
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
