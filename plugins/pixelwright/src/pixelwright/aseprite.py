"""Fixed Aseprite subprocess boundary; never executes caller-provided code."""

import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .contracts import PixelwrightError
from .process import OwnedProcessGroup
from .storage import PLUGIN_ROOT, Asset, atomic_json, file_hash, native_absolute, read_json

SCRIPTS = {"doctor", "render", "inspect", "atlas"}


def executable(aseprite_path: str | None = None) -> Path:
    if aseprite_path is not None:
        if not isinstance(aseprite_path, str) or not aseprite_path.strip():
            raise PixelwrightError("path_error", "aseprite_path must be a nonempty native absolute path.")
        path = native_absolute(aseprite_path, "aseprite_path")
    else:
        selected = os.environ.get("ASEPRITE_BIN") or shutil.which("aseprite") or shutil.which("Aseprite.exe")
        if not selected:
            raise PixelwrightError("tool_error", "Aseprite is missing. Supply aseprite_path to standalone doctor/create_asset, or forward ASEPRITE_BIN/PATH from your host. No substitute renderer is used.")
        path = Path(selected).expanduser().resolve()
    if not path.is_file():
        raise PixelwrightError("tool_error", f"Aseprite executable file is missing: {path}")
    return path


def _run(argv: list[str], cwd: Path, environment: dict, timeout: int = 60) -> dict:
    options = {"cwd": cwd, "env": environment, "stdin": subprocess.DEVNULL,
               "stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "text": True,
               "encoding": "utf-8", "errors": "replace", "shell": False}
    if os.name == "nt":
        # CREATE_SUSPENDED：应用代码只能在加入所属 Job 后执行。
        options["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000004
    else:
        options["start_new_session"] = True
    started = time.monotonic()
    group = OwnedProcessGroup()
    try:
        process = subprocess.Popen(argv, **options)
    except OSError as exc:
        group.close()
        raise PixelwrightError("tool_error", f"Cannot start Aseprite: {exc}") from exc
    try:
        group.attach(process)
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        group.close()
        if process.poll() is None:
            process.kill()
        stdout, stderr = process.communicate()
        raise PixelwrightError("tool_error", f"Aseprite timed out after {timeout}s; owned PID {process.pid} was stopped.",
                               {"pid": process.pid, "returncode": process.returncode, "stderr": stderr[-2048:]}) from exc
    except BaseException:
        group.close()
        if process.poll() is None:
            process.kill()
        process.communicate()
        raise
    finally:
        group.close()
    if process.returncode != 0:
        raise PixelwrightError("tool_error", f"Aseprite exited with code {process.returncode}.",
                               {"pid": process.pid, "stdout": stdout[-2048:], "stderr": stderr[-2048:]})
    return {"pid": process.pid, "returncode": process.returncode, "elapsed_seconds": round(time.monotonic() - started, 3),
            "stdout": stdout[-2048:], "stderr": stderr[-2048:]}


def dependency_status(aseprite_path: str | None = None) -> dict:
    binary = executable(aseprite_path)
    # Aseprite 连 --version 都会初始化崩溃数据库；无素材目录时不启动进程。
    from importlib.metadata import version
    return {"executable": str(binary), "aseprite_version": None,
            "python": platform.python_version(), "python_executable": sys.executable,
            "mcp": version("mcp"), "pillow": version("Pillow"),
            "profile_verified": False, "profile_check": "Pass asset_path to doctor to verify actual app.fs.userConfigPath."}


def execute(asset: Asset, action: str, payload: dict, job_name: str) -> dict:
    if action not in SCRIPTS or not job_name.replace("-", "").isalnum():
        raise PixelwrightError("tool_error", "Only fixed packaged Aseprite actions are supported.")
    job = asset.path(f".work/{job_name}")
    if job.exists():
        for child in job.rglob("*"):
            asset.path(str(child.relative_to(asset.root)))
        shutil.rmtree(job)
    job.mkdir(parents=True)
    profile = asset.path(f".work/{job_name}/profile")
    cache = asset.path(f".work/{job_name}/cache")
    temporary = asset.path(f".work/{job_name}/tmp")
    appdata = asset.path(f".work/{job_name}/appdata")
    localappdata = asset.path(f".work/{job_name}/localappdata")
    for directory in (profile, cache, temporary, appdata, localappdata):
        directory.mkdir()
    binary = executable(asset.marker.get("aseprite_path"))
    environment = os.environ.copy()
    environment.update({"ASEPRITE_USER_FOLDER": str(profile), "XDG_CACHE_HOME": str(cache),
                        "XDG_CONFIG_HOME": str(profile), "APPDATA": str(appdata), "LOCALAPPDATA": str(localappdata),
                        "TEMP": str(temporary), "TMP": str(temporary), "TMPDIR": str(temporary)})
    request = {**payload, "job": str(job), "profile": str(profile)}
    atomic_json(job / "input.json", request)
    script = PLUGIN_ROOT / "lua" / f"{action}.lua"
    command = [str(binary), "--batch", "--script-param", f"input={job / 'input.json'}",
               "--script-param", f"library={PLUGIN_ROOT / 'lua' / 'runtime.lua'}", "--script", str(script)]
    try:
        process = _run(command, job, environment)
        result = read_json(job / "result.json")
        actual_profile = Path(result.get("user_config_path", "")).resolve()
        if actual_profile != profile:
            raise PixelwrightError("tool_error", "Aseprite did not honor the task-local user configuration directory.",
                                   {"expected": str(profile), "actual": str(actual_profile)})
        if result.get("ok") is not True:
            raise PixelwrightError("tool_error", "Aseprite script did not report success.", result)
        result["process"] = process
        result["executable"] = str(binary)
        result["script_hash"] = file_hash(script)
        return result
    except Exception:
        # 失败进程已退出；仅清理该素材内本次作业的候选与配置。
        for child in job.rglob("*"):
            asset.path(str(child.relative_to(asset.root)))
        shutil.rmtree(job)
        raise


def remove_job(asset: Asset, job_name: str) -> None:
    job = asset.path(f".work/{job_name}")
    if job.exists():
        for child in job.rglob("*"):
            asset.path(str(child.relative_to(asset.root)))
        shutil.rmtree(job)
