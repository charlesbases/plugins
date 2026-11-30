"""Prepare the calling game's .venv with only the Python standard library."""

import errno
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Event

from .errors import PixelwrightError
from .process import owned_subprocess

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
REQUIREMENTS = PLUGIN_ROOT / "requirements.txt"
LOCK = ".pixelwright-setup.lock"
CREATING = ".pixelwright-creating"
PYTHON_FLAGS = ["-I", "-B", "-X", "utf8"]


def project_directory(value: str) -> Path:
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise PixelwrightError("path_error", "Supply the game's native absolute project_root.")
    root = Path(value).resolve()
    if not root.is_dir() or root == root.parent or root.is_relative_to(PLUGIN_ROOT):
        raise PixelwrightError("path_error", f"Expected an existing game project directory: {root}")
    godot = next((p for p in (root, *root.parents) if (p / "project.godot").is_file()), None)
    if godot is not None and godot != root:
        raise PixelwrightError("path_error", f"Use the directory containing project.godot: {godot}")
    return root


def _local(path: Path, root: Path) -> Path:
    if not path.resolve().is_relative_to(root):
        raise PixelwrightError("path_error", f"Project environment path resolves outside {root}: {path}")
    return path


@contextmanager
def _setup_lock(directory: Path, cancelled: Event | None):
    # 文件保留在虚拟环境中。进程退出时系统会释放锁；删除锁文件会让等待者锁住不同的文件。
    with _local(directory / LOCK, directory).open("a+b") as lock:
        deadline = time.monotonic() + 180
        while True:
            check_cancelled(cancelled)
            try:
                if os.name == "nt":
                    import msvcrt
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise PixelwrightError("environment_busy", f"Another setup is still running in {directory}. Retry the call.") from exc
                time.sleep(0.1)
            else:
                break
        yield


def check_cancelled(cancelled: Event | None):
    if cancelled is not None and cancelled.is_set():
        raise PixelwrightError("request_cancelled", "Project setup was cancelled.")


def _python(python: Path, args: list[str], *, root: Path, cancelled: Event | None, capture: bool = False) -> str:
    check_cancelled(cancelled)
    env = os.environ.copy()
    # 保留索引、代理和离线镜像设置；安装位置由已校验的解释器决定。
    for name in ("PIP_PYTHON", "PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_USER", "PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["PIP_NO_CACHE_DIR"] = "1"
    env["PIP_NO_INPUT"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with owned_subprocess([str(python), *PYTHON_FLAGS, *args], cwd=root, env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if capture else sys.stderr,
                          stderr=sys.stderr, text=True, encoding="utf-8") as child:
        deadline = time.monotonic() + 180
        while True:
            check_cancelled(cancelled)
            left = deadline - time.monotonic()
            if left <= 0:
                raise PixelwrightError("environment_error", f"Python setup timed out in {root / '.venv'}. Retry after checking the package index.")
            try:
                output, _ = child.communicate(timeout=min(left, 0.25) if cancelled is not None else left)
                break
            except subprocess.TimeoutExpired:
                continue
        if child.returncode:
            raise PixelwrightError("environment_error", f"Python setup failed in {root / '.venv'} (exit {child.returncode}). See the launcher stderr and retry.")
        return output or ""


# 由目标解释器自己确认虚拟环境归属和包版本；POSIX 的标准 venv 解释器可以是符号链接。
_PROBE = """
import importlib.metadata as md, importlib.util, json, sys, sysconfig
from pathlib import Path
directory = Path(sys.argv[1])
if sys.version_info < (3, 11) or sys.prefix == sys.base_prefix or Path(sys.prefix).resolve() != directory:
    sys.exit("Expected an isolated Python 3.11+ interpreter in " + str(directory))
for key in ("purelib", "platlib", "scripts", "data"):
    if not Path(sysconfig.get_path(key)).resolve().is_relative_to(directory):
        sys.exit("Python package destination resolves outside " + str(directory))
def installed(name):
    try:
        dist = md.distribution(name)
        return dist.version if Path(dist.locate_file("")).resolve().is_relative_to(directory) else None
    except md.PackageNotFoundError:
        return None
try:
    from mcp.server.mcpserver import MCPServer
    from PIL import Image
    usable = True
except (ImportError, OSError):
    usable = False
print(json.dumps({"versions": {name: installed(name) for name in sys.argv[2:]},
                  "has_pip": importlib.util.find_spec("pip") is not None, "usable": usable}))
"""


def prepare_project(value: str, cancelled: Event | None = None) -> Path:
    check_cancelled(cancelled)
    root = project_directory(value)
    directory = root / ".venv"
    if directory.resolve() != directory:
        raise PixelwrightError("path_error", f".venv must reside directly in {root}.")
    directory.mkdir(exist_ok=True)
    config = _local(directory / "pyvenv.cfg", directory)
    marker = _local(directory / CREATING, directory)
    executable_dir = _local(directory / ("Scripts" if os.name == "nt" else "bin"), directory)
    python = executable_dir / ("python.exe" if os.name == "nt" else "python")
    if any(entry.name != LOCK for entry in directory.iterdir()) and not (config.is_file() or marker.is_file()):
        raise PixelwrightError("environment_error", f"Existing {directory} is not a Python venv. Its contents were preserved.")
    pins = dict(line.split("==", 1) for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.lstrip().startswith("#"))
    with _setup_lock(directory, cancelled):
        if marker.exists() or not config.is_file():
            if not marker.exists() and any(entry.name != LOCK for entry in directory.iterdir()):
                raise PixelwrightError("environment_error", f"Existing {directory} is not a Python venv. Its contents were preserved.")
            marker.touch(exist_ok=True)
            _python(Path(sys.executable), ["-m", "venv", str(directory)], root=root, cancelled=cancelled)
            marker.unlink()
        if not python.is_file():
            raise PixelwrightError("environment_error", f"The existing virtual environment has no interpreter: {python}")
        settings = dict(tuple(part.strip().lower() for part in line.split("=", 1))
                        for line in config.read_text(encoding="utf-8").splitlines() if "=" in line)
        if settings.get("include-system-site-packages") != "false":
            raise PixelwrightError("environment_error", f"Use an isolated .venv with include-system-site-packages = false: {directory}")
        probe = ["-c", _PROBE, str(directory), *pins]
        current = json.loads(_python(python, probe, root=root, capture=True, cancelled=cancelled))
        if current["versions"] == pins and current["usable"]:
            return python
        if not current["has_pip"]:
            _python(python, ["-m", "ensurepip"], root=root, cancelled=cancelled)
        # CLI --python takes precedence over any interpreter in pip.ini / pip.conf.
        pip = ["-m", "pip", "--python", str(python)]
        listing = _python(python, [*pip, "config", "list"], root=root, cancelled=cancelled, capture=True)
        settings = dict(line.split("=", 1) for line in listing.splitlines() if "=" in line)
        if ":env:.no-input" not in settings:
            raise PixelwrightError("environment_error", "Cannot verify pip's install destination. Check pip config list output.")
        for section in ("global", "install"):
            for option in ("target", "prefix", "root"):
                key = f"{section}.{option}"
                if settings.get(key, "''") not in ("''", '""'):
                    raise PixelwrightError("environment_error", f"Remove the {key} installation redirect from pip configuration to use {directory}.")
        install = [*pip, "install", "--require-virtualenv", "--no-user"]
        if current["versions"] == pins:
            install.append("--force-reinstall")
        _python(python, [*install, "-r", str(REQUIREMENTS)], root=root, cancelled=cancelled)
        current = json.loads(_python(python, probe, root=root, capture=True, cancelled=cancelled))
        if current["versions"] != pins or not current["usable"]:
            raise PixelwrightError("environment_error", f"The project environment could not load the packages in {REQUIREMENTS}.")
    return python
