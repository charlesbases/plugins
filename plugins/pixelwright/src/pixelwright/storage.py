"""Owned project paths, single-writer locks and atomic current-state storage."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from . import __version__
from .errors import PixelwrightError

if TYPE_CHECKING:
    from .contracts import AssetConfig

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
MARKER = ".pixelwright.json"


def canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _unique_pairs(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise PixelwrightError("plan_invalid", f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream, object_pairs_hook=_unique_pairs)
    except (OSError, ValueError) as exc:
        raise PixelwrightError("tool_error", f"Cannot read JSON file {path}: {exc}") from exc


def atomic_json(path: Path, value: object) -> None:
    temporary = path.with_name(path.name + ".tmp")
    if temporary.is_symlink():
        raise PixelwrightError("path_error", "Atomic-write temporary path must not be a symlink.")
    try:
        with temporary.open("wb") as stream:
            stream.write(canonical(value))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def contained(path: Path, root: Path, *, strict_child: bool = False) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(root.resolve()) or (strict_child and resolved == root.resolve()):
        raise PixelwrightError("path_error", f"Path escapes its owned root: {path}")
    if resolved.is_relative_to(PLUGIN_ROOT):
        raise PixelwrightError("path_error", "Project assets must not be stored inside the plugin installation.")
    return resolved


def native_absolute(value: str, label: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise PixelwrightError("path_error", f"{label} must be a native absolute path, independent of server cwd.")
    return path.resolve()


def check_project_binding(project: Path) -> None:
    bound = os.environ.get("PIXELWRIGHT_BOUND_PROJECT")
    if bound and project != Path(bound):
        raise PixelwrightError("path_error", f"This connection uses {bound}/.venv. Open a connection for the other project.")


class Asset:
    def __init__(self, root: Path, marker: dict, state: dict):
        from .contracts import AssetConfig, parse
        self.root = root
        self.marker = marker
        self.state = state
        self.config = parse(AssetConfig, marker["config"])

    @classmethod
    def create(cls, project_root: str, resource_dir: str, name: str, config: AssetConfig, planner_id: str,
               aseprite_path: str | None = None):
        from .contracts import Identifier, validate_config
        from pydantic import TypeAdapter, ValidationError
        try:
            TypeAdapter(Identifier).validate_python(name)
        except ValidationError as exc:
            raise PixelwrightError("path_error", "asset_name must be a simple identifier.") from exc
        validate_config(config)
        project = native_absolute(project_root, "project_root")
        check_project_binding(project)
        if not project.is_dir():
            raise PixelwrightError("path_error", "project_root must already be an existing project directory.")
        resource = Path(resource_dir)
        resources = contained(resource if resource.is_absolute() else project / resource, project, strict_child=True)
        root = contained(resources / name, resources, strict_child=True)
        if root.exists():
            raise PixelwrightError("path_error", "Asset directory is occupied. Use status for an existing owned asset; never adopt an unowned directory.")
        resources.mkdir(parents=True, exist_ok=True)
        root.mkdir()
        marker = {"owner": "pixelwright", "format": 1, "asset_id": str(uuid.uuid4()),
                  "project_root": str(project), "resource_root": str(resources), "asset_root": str(root),
                  "config": config.model_dump(mode="json"), "planner_id": planner_id,
                  "provenance": {"pixelwright_version": __version__, "contract_version": 1,
                                 "source": "planner-authored complete native RLE", "created_at": time.time()}}
        if aseprite_path is not None:
            marker["aseprite_path"] = aseprite_path
        marker["config_hash"] = digest(marker["config"])
        state = {"format": 1, "asset_id": marker["asset_id"], "config_hash": marker["config_hash"],
                 "phase": "awaiting_plan", "plans": {}, "accepted": {}, "master_hash": None,
                 "composite_hash": None, "pending": None, "atlas": None, "published": None,
                 "last_error": None, "records": [], "toolchain": None}
        asset = cls(root, marker, state)
        atomic_json(root / MARKER, {"payload": marker, "sha256": digest(marker)})
        asset.save()
        return asset

    @classmethod
    def read_marker(cls, asset_path: str) -> tuple[Path, dict]:
        root = native_absolute(asset_path, "asset_path")
        marker_path = contained(root / MARKER, root)
        if not marker_path.is_file():
            raise PixelwrightError("path_error", "No Pixelwright ownership marker at asset_path.")
        marker = cls._envelope(marker_path)
        required = {"owner", "format", "asset_id", "project_root", "resource_root", "asset_root", "config", "config_hash", "planner_id", "provenance"}
        if not required.issubset(marker) or set(marker) - required - {"aseprite_path"} or marker["owner"] != "pixelwright" or marker["format"] != 1:
            raise PixelwrightError("stale_evidence", "Invalid asset ownership marker.")
        if "aseprite_path" in marker:
            binding = marker["aseprite_path"]
            if not isinstance(binding, str) or not binding.strip():
                raise PixelwrightError("stale_evidence", "Recorded aseprite_path must be a nonempty native absolute path.")
            # 二进制暂时不可用时仍允许读取状态；实际启动边界再检查文件。
            native_absolute(binding, "recorded aseprite_path")
        project = native_absolute(marker["project_root"], "recorded project_root")
        check_project_binding(project)
        resources = contained(native_absolute(marker["resource_root"], "recorded resource_root"), project, strict_child=True)
        if contained(root, resources, strict_child=True) != Path(marker["asset_root"]):
            raise PixelwrightError("path_error", "Asset was moved or ownership paths no longer match.")
        if digest(marker["config"]) != marker["config_hash"]:
            raise PixelwrightError("stale_evidence", "Frozen configuration fingerprint changed.")
        return root, marker

    @classmethod
    def load(cls, asset_path: str):
        from .contracts import AssetConfig, parse, validate_config

        root, marker = cls.read_marker(asset_path)
        config = parse(AssetConfig, marker["config"])
        validate_config(config)
        state = cls._envelope(contained(root / "state.json", root))
        if state.get("asset_id") != marker["asset_id"] or state.get("config_hash") != marker["config_hash"]:
            raise PixelwrightError("stale_evidence", "State belongs to a different asset or configuration.")
        return cls(root, marker, state)

    @staticmethod
    def _envelope(path: Path) -> dict:
        envelope = read_json(path)
        if not isinstance(envelope, dict) or set(envelope) != {"payload", "sha256"} or digest(envelope["payload"]) != envelope["sha256"]:
            raise PixelwrightError("stale_evidence", f"Fingerprint mismatch or interrupted write: {path.name}")
        return envelope["payload"]

    def path(self, relative: str) -> Path:
        path = self.root / relative
        resolved = contained(path, self.root, strict_child=True)
        current = path
        while current != self.root:
            if current.is_symlink():
                raise PixelwrightError("path_error", f"Owned paths must not be symlinks: {current}")
            current = current.parent
        return resolved

    def save(self) -> None:
        atomic_json(self.path("state.json"), {"payload": self.state, "sha256": digest(self.state)})

    def record(self, operation: str, **details) -> None:
        self.state["records"].append({"at": time.time(), "operation": operation, **details})
        self.state["records"] = self.state["records"][-100:]

    @contextmanager
    def lock(self):
        path = self.path(".lock")
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            raise PixelwrightError("asset_busy", "Asset is locked. Inspect status; after a crash, confirm the recorded PID has stopped before removing this asset's .lock.") from exc
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump({"pid": os.getpid(), "at": time.time()}, stream)
            # 锁取得前另一个进程可能已提交，必须重新载入当前版本。
            fresh = self.load(str(self.root))
            self.state = fresh.state
            self.marker = fresh.marker
            self.config = fresh.config
            yield self
        finally:
            path.unlink(missing_ok=True)

    def clean_work(self) -> None:
        work = self.path(".work")
        if work.exists():
            # 先验证所有子项，再删除；不跨越符号链接边界。
            for child in work.rglob("*"):
                self.path(str(child.relative_to(self.root)))
            shutil.rmtree(work)

    def assert_file(self, relative: str, expected: str | None) -> None:
        path = self.path(relative)
        if expected is None:
            if path.exists():
                raise PixelwrightError("stale_evidence", f"Unexpected untracked artifact: {relative}")
        elif not path.is_file() or file_hash(path) != expected:
            raise PixelwrightError("stale_evidence", f"Artifact changed since its receipt: {relative}")

    def assert_fresh(self, *, pending_files: bool = True, atlas_files: bool = True) -> None:
        if self.state["phase"] in {"committing", "publishing"}:
            raise PixelwrightError("interrupted_state", "An interrupted multi-file commit requires inspection; no gate will advance automatically.")
        self.assert_file("asset.aseprite", self.state["master_hash"])
        self.assert_file("composite.png", self.state["composite_hash"])
        for layer_id, plan in self.state["plans"].items():
            if self.state["accepted"].get(layer_id, {}).get("plan_hash") != digest(plan):
                raise PixelwrightError("stale_evidence", f"Accepted plan changed: {layer_id}")
        pending = self.state["pending"]
        if pending:
            if digest(pending["plan"]) != pending["plan_hash"] or pending["base_master_hash"] != self.state["master_hash"]:
                raise PixelwrightError("stale_evidence", "Pending plan or its master base changed.")
            if pending_files:
                for name, fingerprint in pending.get("files", {}).items():
                    self.assert_file(name, fingerprint)
        atlas = self.state["atlas"]
        if atlas:
            if atlas["base_master_hash"] != self.state["master_hash"] or digest(atlas["spec"]) != atlas["spec_hash"]:
                raise PixelwrightError("stale_evidence", "Atlas source or plan is stale.")
            if atlas_files:
                for name, fingerprint in atlas["files"].items():
                    self.assert_file(name, fingerprint)
        if self.state["published"]:
            for name, fingerprint in self.state["published"]["files"].items():
                self.assert_file(name, fingerprint)
