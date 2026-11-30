"""独立测试夹具：预先给定像素、外部 SDK 生命周期与测试目录所有权。"""

import base64
import ctypes
import hashlib
import json
import os
import shutil
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

PLUGIN = Path(__file__).resolve().parents[1]
REPOSITORY = PLUGIN.parents[1]
SCRATCH = Path(os.environ.get("PIXELWRIGHT_TEST_ROOT", str(REPOSITORY / ".temp/pixelwright-validation/t2"))).resolve()
sys.path.insert(0, str(PLUGIN / "src"))
CLEAR = (0, 0, 0, 0)
INK = (32, 40, 56, 255)
GOLD = (213, 153, 71, 255)
PALETTE = {"clear": list(CLEAR), "ink": list(INK), "gold": list(GOLD)}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def scratch_case(name):
    SCRATCH.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(prefix=name + "-", dir=SCRATCH)


def config(layers=None):
    return {"width": 4, "height": 4, "palette": PALETTE, "layers": layers or ["base"],
            "requirements": [{"id": "silhouette", "text": "A centered two-pixel square with native hard edges."}]}


def square_plan(layer="base"):
    return {"id": layer, "rows": [[[4, "clear"]], [[1, "clear"], [2, "ink"], [1, "clear"]],
                                  [[1, "clear"], [2, "ink"], [1, "clear"]], [[4, "clear"]]],
            "rationale": "Predetermined centered square; the expected RGBA matrix is written independently.",
            "checks": [{"kind": "bounds", "id": "bounds", "rect": {"x": 1, "y": 1, "width": 2, "height": 2}},
                       {"kind": "probe", "id": "center", "point": {"x": 1, "y": 1}, "palette_id": "ink"}]}


SQUARE_RGBA = bytes(CLEAR * 4 + CLEAR + INK * 2 + CLEAR + CLEAR + INK * 2 + CLEAR + CLEAR * 4)


def rgba(matrix, palette):
    return bytes(channel for row in matrix for color in row for channel in palette[color])


def encode_rows(matrix):
    # 只编码先验像素表；不能读取被测渲染器、解码器或图片。
    encoded = []
    for row in matrix:
        runs = []
        for color in row:
            if runs and runs[-1][1] == color:
                runs[-1][0] += 1
            else:
                runs.append([1, color])
        encoded.append(runs)
    return encoded


def merge(matrices, palette):
    height, width = len(matrices[0]), len(matrices[0][0])
    result = [["clear"] * width for _ in range(height)]
    for matrix in matrices:
        for y, row in enumerate(matrix):
            for x, color in enumerate(row):
                if palette[color][3] == 255:
                    result[y][x] = color
    return rgba(result, palette)


def review_args(target, verdict="accept"):
    return {"target": target, "reviewer_id": "synthetic-calibration-reviewer", "verdict": verdict,
            "observations": "Synthetic interface calibration only; this is not an authentic host aesthetic review.",
            "requirement_checks": [{"id": "silhouette", "passed": verdict == "accept",
                                    "observation": "Synthetic acceptance/rejection fixture; no aesthetic claim."}],
            "clean_viewed": True, "native_viewed": True,
            "independent_session": "synthetic-calibration-not-a-real-independent-session"}


class StdioSession:
    def __init__(self, session, events):
        self.session, self.events = session, events

    async def call(self, name, expected=True, **arguments):
        result = await self.session.call_tool(name, arguments)
        serialized = result.model_dump(mode="json", by_alias=True)
        value = serialized.get("structuredContent")
        if value is None:
            text = next((c["text"] for c in serialized.get("content", []) if c["type"] == "text"), "")
            try:
                value = json.loads(text)
            except json.JSONDecodeError:
                value = {"sdk_error": text}
        self.events.append({"tool": name, "isError": serialized.get("isError", False), "result": json.loads(json.dumps(value))})
        if expected is not None:
            if serialized.get("isError", False) != (not expected):
                raise AssertionError(f"{name}: expected success {expected}, got {serialized}")
            if expected and value.get("ok") is not True:
                raise AssertionError(f"{name}: no successful structured result: {value}")
        if any(c["type"] == "image" for c in serialized.get("content", [])):
            value["_image"] = base64.b64decode(next(c["data"] for c in serialized["content"] if c["type"] == "image"))
        return value


@asynccontextmanager
async def external_session(label, executable=None):
    SCRATCH.mkdir(parents=True, exist_ok=True)
    events = []
    lifecycle = SCRATCH / (label + "-lifecycle.json")
    launcher = SCRATCH / "observed_server.py"
    launcher.write_text('''import atexit, json, os, runpy, sys\nfrom pathlib import Path\np=Path(sys.argv[1])\np.write_text(json.dumps({"pid":os.getpid(),"exited":False,"environment":{k:os.environ.get(k) for k in ("HOME","USERPROFILE","CODEX_HOME")}}))\ndef done():\n d=json.loads(p.read_text());d["exited"]=True;p.write_text(json.dumps(d))\natexit.register(done)\nrunpy.run_path(sys.argv[2],run_name="__main__")\n''', encoding="utf-8")
    environment = os.environ.copy()
    environment.update({"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    if executable is not None:
        environment["ASEPRITE_BIN"] = str(executable)
    log_path = SCRATCH / (label + "-stdio.log")
    try:
        with log_path.open("w", encoding="utf-8") as log:
            params = StdioServerParameters(command=sys.executable, args=["-B", str(launcher), str(lifecycle), str(PLUGIN / "scripts/server.py")],
                                           env=environment, cwd=SCRATCH)
            async with stdio_client(params, errlog=log) as streams:
                async with ClientSession(*streams, read_timeout_seconds=90) as session:
                    initialized = await session.initialize()
                    write_json(SCRATCH / (label + "-initialize.json"), initialized.model_dump(mode="json", by_alias=True))
                    yield StdioSession(session, events)
    finally:
        write_json(SCRATCH / (label + "-events.json"), events)
    state = json.loads(lifecycle.read_text())
    if not state["exited"] or process_alive(state["pid"]):
        raise AssertionError(f"External stdio server did not exit normally: {state}")
    if any(state["environment"][key] != os.environ.get(key) for key in state["environment"]):
        raise AssertionError("External server changed inherited user home identity.")
    log_text = log_path.read_text(encoding="utf-8")
    if "Failed to parse" in log_text or "Invalid JSON" in log_text:
        raise AssertionError("Protocol stdout pollution detected by the official client.")


def process_alive(pid, wait_ms=0):
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.WaitForSingleObject.restype = ctypes.c_uint32
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x100000, False, pid)
    if not handle:
        error = ctypes.get_last_error()
        if error == 87:
            return False
        raise OSError(error, "Cannot inspect owned process liveness")
    try:
        result = kernel.WaitForSingleObject(handle, wait_ms)
        if result not in (0, 258):
            raise OSError(ctypes.get_last_error(), "Cannot wait for owned process")
        return result == 258
    finally:
        kernel.CloseHandle(handle)


def personal_profile_snapshot():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    destination = SCRATCH / "personal-profile-before"
    manifest_path = SCRATCH / "profile-before.json"
    if manifest_path.exists():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = {"roots": {}, "captured_before_first_ase": True,
                "prior_t1_issue": "Historical unreconstructable T1 Sentry rotation predates this snapshot; no restoration claim."}
    for name in ("APPDATA", "LOCALAPPDATA"):
        source = Path(os.environ[name]) / "Aseprite"
        files = {}
        if source.exists():
            for entry in [source, *sorted(source.rglob("*"))]:
                relative = str(entry.relative_to(source))
                stat = entry.stat()
                files[relative] = {"directory": entry.is_dir(), "size": stat.st_size,
                                   "mtime_ns": stat.st_mtime_ns, "ctime_ns": stat.st_ctime_ns,
                                   "atime_ns": stat.st_atime_ns, "mode": stat.st_mode,
                                   "attributes": getattr(stat, "st_file_attributes", None)}
                if entry.is_file():
                    raw = entry.read_bytes()
                    files[relative]["sha256"] = hashlib.sha256(raw).hexdigest()
                    copy = destination / name / relative
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    copy.write_bytes(raw)
                    shutil.copystat(entry, copy)
        manifest["roots"][str(source)] = files
    write_json(manifest_path, manifest)
    return manifest


def personal_profile_changes(manifest):
    changes = []
    for root_name, before in manifest["roots"].items():
        root = Path(root_name)
        entries = {str(p.relative_to(root)): p for p in [root, *sorted(root.rglob("*"))]} if root.exists() else {}
        if set(entries) != set(before):
            changes.append({"root": root_name, "added": sorted(set(entries) - set(before)), "removed": sorted(set(before) - set(entries))})
        for relative in set(entries) & set(before):
            p, original = entries[relative], before[relative]
            stat = p.stat()
            current = {"directory": p.is_dir(), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns,
                       "ctime_ns": stat.st_ctime_ns, "atime_ns": stat.st_atime_ns,
                       "mode": stat.st_mode, "attributes": getattr(stat, "st_file_attributes", None)}
            if p.is_file():
                current["sha256"] = sha(p)
            if current != original:
                changes.append({"path": str(p), "before": original, "after": current})
    return changes


def restore_profile_read_access_times(manifest):
    # 先核对字节和全部其他元数据；只恢复本测试读取造成的访问时间变化。
    changes = personal_profile_changes(manifest)
    for change in changes:
        if "before" not in change:
            return changes
        keys = {key for key in change["before"] if change["before"][key] != change["after"][key]}
        if keys != {"atime_ns"}:
            return changes
    restored = []
    for root_name, entries in manifest["roots"].items():
        for relative in sorted(entries, key=lambda name: len(Path(name).parts), reverse=True):
            original = entries[relative]
            path = Path(root_name) / relative
            os.utime(path, ns=(original["atime_ns"], original["mtime_ns"]))
            restored.append((path, original))
    remaining = []
    for path, original in restored:
        stat = path.stat()
        if (stat.st_atime_ns, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_mode, stat.st_size, getattr(stat, "st_file_attributes", None)) != (
                original["atime_ns"], original["mtime_ns"], original["ctime_ns"], original["mode"], original["size"], original["attributes"]):
            remaining.append({"path": str(path), "metadata_restoration_failed": True})
    write_json(SCRATCH / "profile-access-restoration.json", {"observed_read_access_differences": changes,
               "contents_and_other_metadata_unchanged": True, "entries_checked": len(restored), "remaining": remaining})
    return remaining
