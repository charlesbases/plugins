"""严格公开计划与路径合同；预期由测试单独定义。"""

import copy
import os
import shutil
import stat
import subprocess
import unittest
from pathlib import Path

from support import PLUGIN, SCRATCH, config, scratch_case, square_plan, write_json
from pixelwright.contracts import AssetConfig, AtlasSpec, LayerPlan, PixelwrightError, parse, validate_atlas, validate_config, validate_plan
from pixelwright.storage import Asset, read_json


class ContractTests(unittest.TestCase):
    def assert_domain(self, code, operation):
        with self.assertRaises(PixelwrightError) as caught:
            operation()
        self.assertEqual(caught.exception.code, code)

    def test_full_plan_and_explicit_transparency(self):
        native = parse(AssetConfig, config())
        validate_config(native)
        validate_plan(parse(LayerPlan, square_plan()), native)
        empty = square_plan()
        empty["rows"] = [[[4, "clear"]] for _ in range(4)]
        empty["checks"][0]["rect"] = None
        empty["checks"][1]["palette_id"] = "clear"
        validate_plan(parse(LayerPlan, empty), native)

    def test_rejects_incomplete_unknown_noninteger_and_unsupported_plan(self):
        native = parse(AssetConfig, config())
        cases = []
        p = square_plan(); del p["rows"]; cases.append(("missing", p, "plan_incomplete"))
        p = square_plan(); p["rows"].pop(); cases.append(("missing_row", p, "plan_incomplete"))
        p = square_plan(); p["rows"][0] = [[3, "clear"]]; cases.append(("short_row", p, "plan_incomplete"))
        p = square_plan(); p["rows"][0] = [[4, "unknown"]]; cases.append(("unknown_palette", p, "plan_invalid"))
        p = square_plan(); p["rows"][0] = [[4.0, "clear"]]; cases.append(("float_run", p, "plan_invalid"))
        p = square_plan(); p["checks"][1]["point"]["x"] = 1.0; cases.append(("float_point", p, "plan_invalid"))
        p = square_plan(); p["rotation"] = 90; cases.append(("unsupported", p, "plan_invalid"))
        p = square_plan(); p["checks"][1]["id"] = "bounds"; cases.append(("duplicate_check", p, "plan_invalid"))
        p = square_plan(); p["checks"][0]["rect"]["x"] = 3; cases.append(("bounds", p, "plan_invalid"))
        p = square_plan(); p["rows"][0] = [[0, "clear"], [4, "ink"]]; cases.append(("zero_run", p, "plan_invalid"))
        for label, value, code in cases:
            with self.subTest(label=label):
                self.assert_domain(code, lambda: validate_plan(parse(LayerPlan, value), native))

    def test_rejects_invalid_config_and_guides(self):
        cases = []
        for alpha in (1, 127, 254):
            value = copy.deepcopy(config()); value["palette"]["ink"][3] = alpha; cases.append(value)
        value = copy.deepcopy(config()); value["palette"]["clear"] = [5, 0, 0, 0]; cases.append(value)
        value = copy.deepcopy(config()); value["layers"] = ["base", "base"]; cases.append(value)
        value = copy.deepcopy(config()); value["requirements"] *= 2; cases.append(value)
        value = copy.deepcopy(config()); value["width"] = True; cases.append(value)
        value = copy.deepcopy(config()); value["guides"] = {"points": {"a": {"x": 4, "y": 0}}}; cases.append(value)
        value = copy.deepcopy(config()); value["guides"] = {"lines": {"a": {"start": "missing", "end": "absent"}}}; cases.append(value)
        value = copy.deepcopy(config()); value["guides"] = {"parallel": [{"first": "missing", "second": "missing"}]}; cases.append(value)
        for index, value in enumerate(cases):
            with self.subTest(index=index):
                self.assert_domain("plan_invalid", lambda: validate_config(parse(AssetConfig, value)))

    def test_atlas_selection_crop_anchor_and_order(self):
        native = parse(AssetConfig, config(["base", "detail"]))
        valid = {"max_width": 6, "padding": 1, "entries": [{"name": "front", "layer_ids": ["base", "detail"],
                 "crop": {"x": 1, "y": 1, "width": 2, "height": 2}, "anchor": {"x": 2, "y": 2}, "state": "idle", "direction": "front"}]}
        validate_atlas(parse(AtlasSpec, valid), native)
        for field, replacement in (("layer_ids", ["detail", "base"]), ("layer_ids", ["base", "base"]),
                                   ("layer_ids", ["absent"]), ("crop", {"x": 3, "y": 1, "width": 2, "height": 2}),
                                   ("anchor", {"x": 3, "y": 0})):
            with self.subTest(field=field, replacement=replacement):
                value = copy.deepcopy(valid); value["entries"][0][field] = replacement
                self.assert_domain("plan_invalid", lambda: validate_atlas(parse(AtlasSpec, value), native))

    def test_paths_nonowned_directories_and_symlink_escape(self):
        with scratch_case("boundaries") as folder:
            project = Path(folder)
            native = parse(AssetConfig, config())
            existing = project / "resources" / "existing"
            existing.mkdir(parents=True); sentinel = existing / "keep.txt"; sentinel.write_bytes(b"nonowned")
            for resource, name in (("resources", "existing"), ("..", "escape"), (".", "same"), ("resources", "../escape")):
                self.assert_domain("path_error", lambda: Asset.create(str(project), resource, name, native, "calibration"))
            self.assertEqual(sentinel.read_bytes(), b"nonowned")
            self.assert_domain("path_error", lambda: Asset.create(str(PLUGIN), "tests", "forbidden", native, "calibration"))
            outside = project / "outside"; outside.mkdir()
            asset = Asset.create(str(project), "resources", "owned", native, "calibration")
            try:
                (asset.root / ".work").symlink_to(outside, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"Native symlink creation unavailable: {exc}")
            try:
                self.assert_domain("path_error", lambda: asset.path(".work/anything"))
                self.assert_domain("path_error", lambda: Asset.create(str(asset.root), ".work", "escape", native, "calibration"))
            finally:
                (asset.root / ".work").unlink()

    def test_duplicate_json_keys_rejected(self):
        with scratch_case("duplicate-json") as folder:
            path = Path(folder) / "plan.json"
            path.write_text('{"id":"base","id":"other"}', encoding="utf-8")
            self.assert_domain("plan_invalid", lambda: read_json(path))

    @unittest.skipUnless(os.name == "nt", "Native Windows junction boundary")
    def test_native_junction_escape_preserves_external_directory(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Existing Node executable required; this test installs nothing.")
        with scratch_case("junction-boundary") as folder:
            root = Path(folder)
            project = root / "project"; project.mkdir()
            outside = root / "outside"; outside.mkdir()
            sentinel = outside / "keep.txt"; sentinel.write_bytes(b"outside-resource-sentinel")
            native = parse(AssetConfig, config())
            asset = Asset.create(str(project), "resources", "owned", native, "calibration")
            junction = asset.root / ".work"
            environment = os.environ.copy()
            environment["NODE_DISABLE_COMPILE_CACHE"] = "1"
            script = "require('node:fs').symlinkSync(process.argv[1],process.argv[2],'junction')"
            result = subprocess.run([node, "-e", script, str(outside), str(junction)], env=environment,
                                    capture_output=True, text=True, encoding="utf-8", timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            try:
                self.assertEqual(junction.lstat().st_reparse_tag, stat.IO_REPARSE_TAG_MOUNT_POINT)
                self.assertEqual(junction.resolve(), outside.resolve())
                self.assert_domain("path_error", lambda: asset.path(".work/unwanted.png"))
                self.assert_domain("path_error", lambda: Asset.create(str(project), str(junction), "escaped", native, "calibration"))
                self.assertEqual(sentinel.read_bytes(), b"outside-resource-sentinel")
                self.assertEqual([p.name for p in outside.iterdir()], ["keep.txt"])
                write_json(SCRATCH / "junction-evidence.json", {"node": node, "native_junction": True,
                           "resolved_escape_rejected": True, "outside_unchanged": True, "symbolic_link_privilege_test": "separate skipped case"})
            finally:
                junction.rmdir()
