"""显式可执行文件绑定：外部 SDK、重启、原生像素和个人配置边界。"""

import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from support import (CLEAR, GOLD, INK, PLUGIN, SCRATCH, SQUARE_RGBA, config,
                     external_session, personal_profile_snapshot, process_alive,
                     restore_profile_read_access_times, review_args, scratch_case,
                     sha, square_plan, write_json)
from ase_reader import read_native_ase
from pixelwright import workflow


# 预期像素先独立给定，不通过生产 RLE 解码器或待测输出反推。
HIGHLIGHT_RGBA = bytes(CLEAR * 6 + GOLD + CLEAR * 9)
COMPOSITE_RGBA = bytes(CLEAR * 4 + CLEAR + INK + GOLD + CLEAR
                       + CLEAR + INK * 2 + CLEAR + CLEAR * 4)
ATLAS_RGBA = bytes(CLEAR * 14 + INK + GOLD + CLEAR * 4 + INK * 2 + CLEAR * 14)
HIGHLIGHT_PLAN = {
    "id": "highlight",
    "rows": [[[4, "clear"]], [[2, "clear"], [1, "gold"], [1, "clear"]],
             [[4, "clear"]], [[4, "clear"]]],
    "rationale": "One predeclared gold pixel at (2, 1), above the centered ink square.",
    "checks": [
        {"kind": "bounds", "id": "bounds", "rect": {"x": 2, "y": 1, "width": 1, "height": 1}},
        {"kind": "probe", "id": "highlight", "point": {"x": 2, "y": 1}, "palette_id": "gold"},
    ],
}
FINAL_FILES = [".pixelwright.json", "asset.aseprite", "atlas.json", "atlas.png", "composite.png", "state.json"]


class ExecutableBindingTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        selected = os.environ.get("ASEPRITE_BIN")
        if not selected:
            raise unittest.SkipTest("Set ASEPRITE_BIN to the licensed executable for real integration checks.")
        cls.binary = Path(selected).resolve(strict=True)
        if not cls.binary.is_file():
            raise AssertionError("The integration executable must be an existing file.")
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.missing_binary = SCRATCH / "intentionally-missing-aseprite.exe"
        if cls.missing_binary.exists():
            raise AssertionError("The missing-executable fixture is unexpectedly occupied.")
        cls.profile_before = personal_profile_snapshot()
        cls.source_before = {str(p.relative_to(PLUGIN)): sha(p) for p in PLUGIN.rglob("*") if p.is_file()}
        # 只在本测试类期间移除含 Aseprite 的 PATH 项；不改变用户目录身份。
        entries = [entry for entry in os.environ.get("PATH", "").split(os.pathsep)
                   if entry and not any((Path(entry) / name).is_file() for name in ("aseprite", "Aseprite.exe"))]
        environment = patch.dict(os.environ, {"PATH": os.pathsep.join(entries)})
        environment.start()
        cls.addClassCleanup(environment.stop)
        if shutil.which("aseprite") or shutil.which("Aseprite.exe"):
            raise AssertionError("Aseprite must not be discoverable on the binding-test PATH.")

    @classmethod
    def tearDownClass(cls):
        current = {str(p.relative_to(PLUGIN)): sha(p) for p in PLUGIN.rglob("*") if p.is_file()}
        if current != cls.source_before:
            raise AssertionError("The binding tests changed plugin source or packaged files.")

    async def asyncSetUp(self):
        self.native_processes = []

    async def asyncTearDown(self):
        remaining = restore_profile_read_access_times(self.profile_before)
        write_json(SCRATCH / (self._testMethodName + "-boundaries.json"), {
            "profile_changes": remaining,
            "native_processes": self.native_processes,
            "synthetic_calibration_only": True,
        })
        self.assertEqual(remaining, [], "Personal profile changed; preserve and attribute before any restoration.")

    def assert_native_process_exited(self, process, operation):
        self.assertGreater(process["pid"], 0)
        self.assertEqual(process["returncode"], 0)
        alive = process_alive(process["pid"])
        self.native_processes.append({"operation": operation, "pid": process["pid"],
                                      "returncode": process["returncode"], "alive_after": alive})
        self.assertFalse(alive, "An owned native process remained alive after the tool returned.")

    def assert_native_layers(self, path, expected):
        width, height, layers = read_native_ase(path)
        self.assertEqual((width, height), (4, 4))
        self.assertEqual([layer["name"] for layer in layers], list(expected))
        for layer in layers:
            self.assertTrue(layer["cel_present"])
            self.assertEqual(bytes(layer["pixels"]), expected[layer["name"]])

    async def test_standalone_explicit_doctor_reports_dependencies_without_launch(self):
        # 直接路径的启动哨兵补充外部协议验证，不能代替实际 SDK 调用。
        with patch.dict(os.environ, {"ASEPRITE_BIN": str(self.missing_binary)}):
            with patch("pixelwright.aseprite._run", side_effect=AssertionError("Standalone doctor launched Aseprite")) as launch:
                guarded = workflow.doctor(aseprite_path=str(self.binary))
            launch.assert_not_called()
        self.assertFalse(guarded["profile_verified"])
        async with external_session("binding-standalone", executable=self.missing_binary) as client:
            discovered = await client.session.list_tools()
            schemas = {tool["name"]: tool["inputSchema"] for tool in discovered.model_dump(mode="json", by_alias=True)["tools"]}
            for name in ("doctor", "create_asset"):
                self.assertIn("aseprite_path", schemas[name]["properties"])
                self.assertNotIn("aseprite_path", schemas[name].get("required", []))
            missing = await client.call("doctor", expected=False)
            self.assertEqual(missing["error"]["code"], "tool_error")
            doctor = await client.call("doctor", aseprite_path=str(self.binary))
            self.assertEqual(Path(doctor["executable"]), self.binary)
            self.assertEqual(Path(doctor["python_executable"]), Path(sys.executable))
            self.assertEqual(doctor["python"], platform.python_version())
            self.assertEqual((doctor["mcp"], doctor["pillow"]), ("2.3.0", "13.0.0"))
            self.assertIsNone(doctor["aseprite_version"])
            self.assertFalse(doctor["profile_verified"])
            self.assertNotIn("process", doctor)
            self.assertNotIn("actual_user_config_path", doctor)
        write_json(SCRATCH / "binding-standalone-summary.json", {
            "native_launch_guard_calls": launch.call_count,
            "environment_executable_missing": not self.missing_binary.exists(),
            "aseprite_on_path": bool(shutil.which("aseprite") or shutil.which("Aseprite.exe")),
            "doctor": doctor,
        })

    async def test_invalid_explicit_paths_do_not_fallback_or_write(self):
        cases = [("relative", "relative/aseprite.exe", "path_error"),
                 ("missing", str(self.missing_binary), "tool_error"),
                 ("empty", "", "path_error"), ("blank", "   ", "path_error"),
                 ("wrong-type", 17, "sdk_error")]
        with scratch_case("binding-invalid") as folder:
            project = Path(folder)
            for environment_name, environment_binary in (("missing", self.missing_binary), ("valid", self.binary)):
                async with external_session("binding-invalid-" + environment_name, executable=environment_binary) as client:
                    for label, value, code in cases:
                        with self.subTest(environment=environment_name, case=label):
                            for name, arguments in (("doctor", {}), ("create_asset", {
                                "project_root": str(project), "resource_dir": "resources/sprites",
                                "asset_name": "rejected", "config": config(), "planner_id": "synthetic-calibration-planner",
                            })):
                                result = await client.call(name, expected=False, aseprite_path=value, **arguments)
                                if code == "sdk_error":
                                    self.assertIn("sdk_error", result)
                                    self.assertTrue(result["sdk_error"])
                                else:
                                    self.assertEqual(result["error"]["code"], code)
                                self.assertEqual(list(project.iterdir()), [], "Rejected binding created project resources.")

    async def test_bound_asset_survives_missing_environment_restart(self):
        project = Path(tempfile.mkdtemp(prefix="binding 项目 with spaces-", dir=SCRATCH))
        unnormalized = str(self.binary.parent) + os.sep + "." + os.sep + self.binary.name
        expected_layers = {}
        async with external_session("binding-create-commit", executable=self.missing_binary) as client:
            created = await client.call("create_asset", project_root=str(project), resource_dir="resources/sprites",
                                        asset_name="bound-square", config=config(["base", "highlight"]),
                                        planner_id="synthetic-calibration-planner", aseprite_path=unnormalized)
            asset, root = created["asset_path"], Path(created["asset_path"])
            self.assertEqual(root, project / "resources/sprites/bound-square")
            self.assertEqual(sorted(p.name for p in root.iterdir()), [".pixelwright.json", "state.json"])
            marker_bytes = (root / ".pixelwright.json").read_bytes()
            marker = json.loads(marker_bytes)
            self.assertEqual(set(marker), {"payload", "sha256"})
            self.assertEqual(marker["payload"]["aseprite_path"], str(self.binary))
            self.assertEqual(marker["payload"]["resource_root"], str(project / "resources/sprites"))
            canonical = json.dumps(marker["payload"], ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
            self.assertEqual(marker["sha256"], hashlib.sha256(canonical).hexdigest())
            doctor = await client.call("doctor", asset_path=asset)
            self.assertTrue(doctor["profile_verified"])
            self.assertEqual(Path(doctor["executable"]), self.binary)
            self.assertEqual(Path(doctor["actual_user_config_path"]).resolve(), root / ".work/doctor/profile")
            self.assertFalse((root / ".work/doctor").exists())
            self.assert_native_process_exited(doctor["process"], "bound-doctor")
            frozen = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            for override in (str(self.binary), str(self.missing_binary)):
                rejected = await client.call("doctor", expected=False, asset_path=asset, aseprite_path=override)
                self.assertEqual(rejected["error"]["code"], "plan_invalid")
                self.assertEqual({str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}, frozen)
            for plan, pixels in ((square_plan(), SQUARE_RGBA), (HIGHLIGHT_PLAN, HIGHLIGHT_RGBA)):
                layer = plan["id"]
                await client.call("submit_plan", asset_path=asset, plan=plan, planner_id="synthetic-calibration-planner")
                if layer == "base":
                    rejected = await client.call("render_layer", expected=False, asset_path=asset,
                                                 implementer_id="synthetic-calibration-implementer", aseprite_path=str(self.binary))
                    self.assertEqual(rejected["error"]["code"], "plan_invalid")
                rendered = await client.call("render_layer", asset_path=asset, implementer_id="synthetic-calibration-implementer")
                self.assertEqual(rendered["phase"], "rendered")
                expected_layers[layer] = pixels
                self.assert_native_layers(root / ".work/candidate.aseprite", expected_layers)
                state = json.loads((root / "state.json").read_text(encoding="utf-8"))["payload"]
                self.assertEqual(Path(state["toolchain"]["executable"]), self.binary)
                self.assert_native_process_exited(state["toolchain"]["last_render_process"], "render-" + layer)
                for target in ("layer", "composite"):
                    if target == "composite":
                        await client.call("compose", asset_path=asset)
                    verified = await client.call("verify", asset_path=asset, target=target, verifier_id="synthetic-calibration-verifier")
                    self.assertTrue(verified["receipt"]["report"]["passed"])
                    self.assertFalse(verified["receipt"]["report"]["visual_approval"])
                    accepted = await client.call("review", asset_path=asset, **review_args(target))
                self.assertEqual(accepted["phase"], "ready_for_atlas" if layer == "highlight" else "awaiting_plan")
                self.assertFalse((root / ".work").exists())
                self.assertFalse((root / ".lock").exists())
                self.assert_native_layers(root / "asset.aseprite", expected_layers)
            master_before = sha(root / "asset.aseprite")
            self.assertEqual((root / ".pixelwright.json").read_bytes(), marker_bytes)

        async with external_session("binding-reopen-publish", executable=self.missing_binary) as client:
            reopened = await client.call("status", asset_path=asset)
            self.assertEqual(reopened["phase"], "ready_for_atlas")
            self.assertEqual(reopened["accepted_layers"], ["base", "highlight"])
            self.assertIsNone(reopened["lock"])
            doctor = await client.call("doctor", asset_path=asset)
            self.assertTrue(doctor["profile_verified"])
            self.assertEqual(Path(doctor["executable"]), self.binary)
            self.assert_native_process_exited(doctor["process"], "reopened-doctor")
            spec = {"max_width": 6, "padding": 1, "entries": [{
                "name": "square", "layer_ids": ["base", "highlight"],
                "crop": {"x": 0, "y": 0, "width": 4, "height": 4},
                "anchor": {"x": 2, "y": 3}, "state": "idle", "direction": "front",
            }]}
            await client.call("export_atlas", asset_path=asset, spec=spec, implementer_id="synthetic-calibration-implementer")
            verified = await client.call("verify", asset_path=asset, target="atlas", verifier_id="synthetic-calibration-verifier")
            self.assertFalse(verified["receipt"]["report"]["visual_approval"])
            published = await client.call("review", asset_path=asset, **review_args("atlas"))
            self.assertEqual(published["phase"], "complete")
            status = await client.call("status", asset_path=asset)
            self.assertEqual(status["phase"], "complete")
            self.assertIsNone(status["lock"])

        self.assertEqual(sorted(p.name for p in root.iterdir()), FINAL_FILES)
        self.assertEqual(list(root.rglob("*.aseprite")), [root / "asset.aseprite"])
        self.assertEqual(sha(root / "asset.aseprite"), master_before)
        self.assertEqual((root / ".pixelwright.json").read_bytes(), marker_bytes)
        self.assert_native_layers(root / "asset.aseprite", expected_layers)
        for name, size, pixels in (("composite.png", (4, 4), COMPOSITE_RGBA), ("atlas.png", (6, 6), ATLAS_RGBA)):
            with Image.open(root / name) as image:
                self.assertEqual(image.size, size)
                self.assertEqual(image.convert("RGBA").tobytes(), pixels)
        metadata = json.loads((root / "atlas.json").read_text(encoding="utf-8"))
        self.assertEqual((metadata["width"], metadata["height"]), (6, 6))
        self.assertEqual(metadata["entries"][0]["rect"], {"x": 1, "y": 1, "width": 4, "height": 4})
        for name, value in spec["entries"][0].items():
            self.assertEqual(metadata["entries"][0][name], value)
        self.assertEqual(metadata["source_master_hash"], master_before)
        self.assertEqual(metadata["scale"], 1)
        self.assertIs(metadata["rotation"], False)
        self.assertFalse((root / ".work").exists())
        self.assertFalse((root / ".lock").exists())
        self.assertEqual([p.name for p in project.iterdir()], ["resources"])
        write_json(SCRATCH / "binding-roundtrip-summary.json", {
            "asset_path": asset, "executable": str(self.binary), "native_size": [4, 4],
            "layers": list(expected_layers), "layer_rgba_sha256": {
                name: hashlib.sha256(pixels).hexdigest() for name, pixels in expected_layers.items()},
            "composite_rgba_sha256": hashlib.sha256(COMPOSITE_RGBA).hexdigest(),
            "atlas_rgba_sha256": hashlib.sha256(ATLAS_RGBA).hexdigest(),
            "files": {name: sha(root / name) for name in FINAL_FILES},
            "native_processes": self.native_processes, "synthetic_calibration_only": True,
        })
