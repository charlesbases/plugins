"""Check the installed manifest entry from an interpreter without the runtime dependencies."""

import asyncio
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from support import PLUGIN, SCRATCH, config

SCRIPTS = PLUGIN / "scripts"
sys.path.insert(0, str(SCRIPTS))
from build_catalog import collect
from launch import sdk_handshake
from pixelwright.errors import PixelwrightError
from pixelwright.process import owned_subprocess

BASE = sys._base_executable
DECLARATION = json.loads((PLUGIN / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["pixelwright"]
ENTRY = [arg.replace("${PLUGIN_ROOT}", str(PLUGIN)) for arg in DECLARATION["args"]]


def offline(directory):
    return dict(os.environ, PIP_NO_INDEX="1", PIP_FIND_LINKS=directory.resolve().as_uri(), PYTHONDONTWRITEBYTECODE="1")


def wheels(test):
    value = os.environ.get("PIXELWRIGHT_TEST_WHEELHOUSE")
    if not value:
        test.skipTest("Set PIXELWRIGHT_TEST_WHEELHOUSE to the downloaded runtime wheels.")
    return Path(value)


def prepare(root, env):
    return subprocess.run([BASE, "-I", "-X", "utf8", *ENTRY, "--prepare-project", str(root)], cwd=PLUGIN, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=190)


@asynccontextmanager
async def client_for(env, log):
    options = StdioServerParameters(command=BASE, args=["-I", "-X", "utf8", *ENTRY], env=env, cwd=PLUGIN)
    async with stdio_client(options, errlog=log) as streams, ClientSession(*streams, read_timeout_seconds=180) as client:
        yield client


class ProjectStartupTests(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        self.directory = tempfile.TemporaryDirectory(prefix="项目 runtime ", dir=SCRATCH)
        self.addCleanup(self.directory.cleanup)
        self.project = Path(self.directory.name).resolve()
        (self.project / "project.godot").write_text("config_version=5\n", encoding="utf-8")

    def test_invalid_project_and_occupied_environment_preserve_files(self):
        art = self.project / "art"
        art.mkdir()
        self.assertNotEqual(prepare(art, offline(art)).returncode, 0)
        self.assertFalse((art / ".venv").exists())
        environment = self.project / ".venv"
        environment.mkdir()
        sentinel = environment / "keep.txt"
        sentinel.write_bytes(b"existing project data")
        outcome = prepare(self.project, offline(art))
        self.assertNotEqual(outcome.returncode, 0)
        self.assertIn("not a Python venv", outcome.stderr)
        self.assertEqual(list(environment.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"existing project data")

    def test_file_mirror_and_foreign_interpreter_cannot_redirect_installation(self):
        wheel_dir = wheels(self)
        foreign = self.project / "unrelated-environment"
        subprocess.run([BASE, "-I", "-B", "-m", "venv", "--without-pip", str(foreign)], check=True)
        foreign_python = foreign / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        outside = self.project / "unrelated-target"
        ini = self.project / "pip.ini"
        env = {k: v for k, v in os.environ.items() if not k.startswith("PIP_")}
        env.update(PIP_CONFIG_FILE=str(ini), PIP_PYTHON=str(foreign_python), PIP_TARGET=str(outside))
        ini_base = (f"[global]\nno-index = true\nfind-links = {wheel_dir.resolve().as_uri()}\n"
                    f"python = {foreign_python}\n[install]\nuser = true\n")
        for option in ("target", "prefix", "root"):
            with self.subTest(option=option):
                ini.write_text(ini_base + f"{option} = {outside}\n", encoding="utf-8")
                failed = prepare(self.project, env)
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn("install." + option, failed.stderr)
                self.assertFalse(outside.exists())
        ini.write_text(ini_base, encoding="utf-8")
        outcome = prepare(self.project, env)
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertIn(wheel_dir.resolve().as_uri(), outcome.stderr)
        self.assertEqual(Path(outcome.stdout.strip()).parent.parent, self.project / ".venv")
        self.assertFalse(outside.exists())
        self.assertFalse(list(foreign.rglob("*.dist-info")))

    def test_failed_download_then_concurrent_retry_and_offline_reuse(self):
        wheel_dir = wheels(self)
        empty = self.project / "empty-index"
        empty.mkdir()
        failed = prepare(self.project, offline(empty))
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("setup failed", failed.stderr)
        venv = self.project / ".venv"
        sentinel = venv / "my-existing-file"
        sentinel.write_bytes(b"preserve")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(prepare, self.project, offline(wheel_dir)) for _ in range(2)]
            results = [job.result() for job in jobs]
        for result in results:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(Path(result.stdout.strip()).parent.parent, venv)
        self.assertEqual(sum("Successfully installed" in result.stderr for result in results), 1)
        reused = prepare(self.project, offline(empty))
        self.assertEqual(reused.returncode, 0, reused.stderr)
        self.assertEqual(reused.stderr.strip(), "")
        self.assertEqual(sentinel.read_bytes(), b"preserve")

    def test_cancellation_during_setup_never_creates_asset_and_allows_retry(self):
        wheel_dir = wheels(self)
        outcome = asyncio.run(self._cancel_and_retry(wheel_dir))
        self.assertEqual(outcome, "awaiting_plan")

    def test_disconnect_during_setup_does_not_create_asset(self):
        asyncio.run(self._cancel_and_retry(wheels(self), disconnect=True))

    def test_cancellation_interrupts_a_stalled_sdk_handshake(self):
        stopped = threading.Event()
        ready = self.project / "received"
        slow_sdk = ("import sys,time; from pathlib import Path; sys.stdin.buffer.readline(); "
                    "Path('received').touch(); time.sleep(8)")
        with owned_subprocess([BASE, "-I", "-B", "-c", slow_sdk], cwd=self.project,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                reading = pool.submit(sdk_handshake, child, {"method": "initialize"}, stopped)
                deadline = time.monotonic() + 5
                while not ready.exists() and time.monotonic() < deadline:
                    time.sleep(.01)
                stopped.set()
                self.assertTrue(ready.exists())
                with self.assertRaises(PixelwrightError) as failure:
                    reading.result(timeout=3)
                self.assertEqual(failure.exception.code, "request_cancelled")
                self.assertIsNone(child.poll())
        self.assertIsNotNone(child.poll())

    async def _cancel_and_retry(self, wheel_dir, disconnect=False):
        with (self.project / "cancel.log").open("wb") as log:
            proc = await asyncio.create_subprocess_exec(BASE, "-I", "-X", "utf8", *ENTRY, cwd=PLUGIN,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=log, env=offline(wheel_dir))
            async def send(method, params, request_id=None):
                msg = {"jsonrpc": "2.0", "method": method, "params": params}
                if request_id is not None:
                    msg["id"] = request_id
                proc.stdin.write((json.dumps(msg) + "\n").encode())
                await proc.stdin.drain()

            async def response(request_id):
                data = json.loads(await asyncio.wait_for(proc.stdout.readline(), timeout=150))
                self.assertEqual(data["id"], request_id)
                return data

            try:
                await send("initialize", {"protocolVersion":"2025-11-25", "capabilities":{},
                           "clientInfo":{"name":"setup-cancellation-test", "version":"1"}}, 1)
                await response(1)
                await send("notifications/initialized", {})
                args = {"project_root": str(self.project), "resource_dir": "art", "asset_name": "tile",
                        "planner_id": "startup-test", "config": config()}
                await send("tools/call", {"name": "create_asset", "arguments": args}, 2)
                async with asyncio.timeout(10):
                    while not (self.project / ".venv").is_dir():
                        await asyncio.sleep(.02)
                if disconnect:
                    proc.stdin.close()
                    cancelled = await asyncio.wait_for(response(2), timeout=10)
                    self.assertEqual(cancelled["error"]["code"], -32800)
                    await asyncio.wait_for(proc.wait(), 10)
                    self.assertEqual(proc.returncode, 0)
                    self.assertFalse((self.project / "art").exists())
                    return
                await send("notifications/cancelled", {"requestId": 2, "reason": "stop while installing"})
                cancelled = await response(2)
                self.assertEqual(cancelled["error"]["code"], -32800)
                self.assertFalse((self.project / "art").exists())
                await send("tools/call", {"name":"create_asset", "arguments":args}, 3)
                created = (await response(3))["result"]
                self.assertFalse(created.get("isError", False), created)
                return created["structuredContent"]["phase"]
            finally:
                proc.stdin.close()
                try:
                    await asyncio.wait_for(proc.wait(), 10)
                except TimeoutError:
                    proc.kill()
                    await proc.wait()

    def test_current_catalog_equals_live_sdk(self):
        self.assertEqual(json.loads((SCRIPTS / "catalog.json").read_text(encoding="utf-8")), asyncio.run(collect()))

    def test_cold_activation_native_tools_resume_and_project_boundary(self):
        wheel_dir = wheels(self)
        asyncio.run(self._exercise_connection(wheel_dir))

    async def _exercise_connection(self, wheel_dir):
        mirror = self.project / "test-index"
        mirror.mkdir()
        env = offline(mirror)
        venv = self.project / ".venv"
        binary = os.environ.get("ASEPRITE_BIN", sys.executable)
        other = self.project.parent / "other-game"
        with (self.project / "sdk.log").open("w", encoding="utf-8") as log:
            async with client_for(env, log) as client:
                await client.initialize()
                tools = await client.list_tools()
                self.assertEqual(len(tools.tools), 10)
                self.assertTrue((await client.read_resource("pixelwright://contract")).contents)
                self.assertFalse(venv.exists())
                bad = await client.call_tool("doctor", {"project_root": "relative"})
                self.assertTrue(bad.is_error)
                self.assertFalse(venv.exists())
                failed = await client.call_tool("doctor", {"project_root": str(self.project), "aseprite_path": binary})
                self.assertTrue(failed.is_error)
                self.assertEqual(failed.structured_content["error"]["code"], "environment_error")
                for wheel in wheel_dir.glob("*.whl"):
                    shutil.copyfile(wheel, mirror / wheel.name)
                result = await client.call_tool("doctor", {"project_root": str(self.project), "aseprite_path": binary})
                self.assertFalse(result.is_error, result)
                self.assertEqual(Path(result.structured_content["python_executable"]).parent.parent, venv)
                self.assertEqual((result.structured_content["mcp"], result.structured_content["pillow"]), ("2.3.0", "13.0.0"))
                self.assertEqual((await client.list_tools()).tools, tools.tools)
                rejected = await client.call_tool("doctor", {"project_root": str(other), "aseprite_path": binary})
                self.assertTrue(rejected.is_error)
                self.assertEqual(rejected.structured_content["error"]["code"], "path_error")
                created = await client.call_tool("create_asset", {"project_root": str(self.project), "resource_dir": "art/sprites",
                    "asset_name": "tile", "planner_id": "project-startup-test", "config": config(), "aseprite_path": binary})
                self.assertFalse(created.is_error, created)
            asset = self.project / "art/sprites/tile"
            self.assertEqual(sorted(p.name for p in asset.iterdir()), [".pixelwright.json", "state.json"])
            async with client_for(offline(self.project), log) as client:
                await client.discover()
                self.assertEqual(len((await client.list_tools()).tools), 10)
                resumed = await client.call_tool("status", {"asset_path": str(asset)})
                self.assertFalse(resumed.is_error, resumed)
                self.assertEqual(resumed.structured_content["phase"], "awaiting_plan")
                result = await client.call_tool("doctor", {"aseprite_path": binary})
                self.assertEqual(Path(result.structured_content["python_executable"]).parent.parent, venv)
        self.assertFalse((self.project / "resources").exists())
