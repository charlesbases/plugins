"""手写 RGBA、几何与图集坐标的科学校准。"""

import copy
import hashlib
import json
import unittest
from pathlib import Path

from PIL import Image

from support import CLEAR, GOLD, INK, SQUARE_RGBA, config, scratch_case, square_plan
from pixelwright.contracts import AssetConfig, AtlasSpec, LayerPlan, Point, parse, validate_config, validate_plan
from pixelwright.verification import geometry, line_points, verify_atlas, verify_inspection


def canonical_hash(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


class VerificationTests(unittest.TestCase):
    def inspect_square(self, plan, pixels=SQUARE_RGBA):
        with scratch_case("inspection-calibration") as folder:
            root = Path(folder)
            Image.frombytes("RGBA", (4, 4), pixels).save(root / "base.png")
            Image.frombytes("RGBA", (4, 4), SQUARE_RGBA).save(root / "composite.png")
            inspection = {"width": 4, "height": 4, "frames": 1,
                          "layers": [{"name": "base", "file": "base.png", "opacity": 255, "normal_blend": True,
                                      "visible": True, "background": False, "cel_opacity": 255, "z_index": 0, "cel_count": 1}]}
            return verify_inspection(parse(AssetConfig, config()), [parse(LayerPlan, plan)], inspection, root, "layer", "base")

    def test_exact_pixels_pass_without_visual_approval(self):
        report = self.inspect_square(square_plan())
        self.assertEqual(report["classification"], "pass")
        self.assertEqual(report["layer_pixels"]["base"]["checked_pixels"], 16)
        self.assertIs(report["visual_approval"], False)

    def test_wrong_geometry_is_not_implementation_mismatch(self):
        plan = square_plan(); plan["checks"][1]["palette_id"] = "gold"
        report = self.inspect_square(plan)
        self.assertEqual(report["classification"], "plan_geometry_failure")
        self.assertEqual(report["layer_pixels"]["base"]["mismatch_count"], 0)
        self.assertEqual(report["geometry"]["base"]["checks"][1]["samples"], [{"x": 1, "y": 1, "actual": list(INK)}])

    def test_corruption_has_exact_coordinate_count_and_precedence(self):
        pixels = bytearray(SQUARE_RGBA); pixels[20:24] = bytes(GOLD)
        report = self.inspect_square(square_plan(), bytes(pixels))
        self.assertEqual(report["classification"], "implementation_mismatch")
        self.assertEqual(report["layer_pixels"]["base"]["mismatch_count"], 1)
        self.assertEqual(report["layer_pixels"]["base"]["samples"], [{"x": 1, "y": 1, "expected": list(INK), "actual": list(GOLD)}])

    def test_line_edge_and_transparent_neighbor_calibration(self):
        plan = square_plan()
        plan["checks"] += [{"kind": "line", "id": "top", "start": {"x": 1, "y": 1}, "end": {"x": 2, "y": 1}, "palette_id": "ink"},
                           {"kind": "edge", "id": "upper_edge", "start": {"x": 1, "y": 1}, "end": {"x": 2, "y": 1},
                            "palette_id": "ink", "outside": {"x": 0, "y": -1}, "outside_palette_id": "clear"}]
        native = parse(AssetConfig, config())
        validate_plan(parse(LayerPlan, plan), native)
        self.assertTrue(geometry(SQUARE_RGBA, parse(LayerPlan, plan), native)["passed"])
        plan["checks"][-1]["outside_palette_id"] = "ink"
        report = geometry(SQUARE_RGBA, parse(LayerPlan, plan), native)
        self.assertFalse(report["passed"])
        self.assertEqual(report["checks"][-1]["checked_pixels"], 4)
        self.assertEqual(report["checks"][-1]["failure_count"], 2)
        self.assertEqual([(p["x"], p["y"], p["outside"]) for p in report["checks"][-1]["samples"]], [(1, 0, True), (2, 0, True)])
        plan["checks"][-2]["palette_id"] = "gold"
        self.assertEqual(geometry(SQUARE_RGBA, parse(LayerPlan, plan), native)["checks"][-2]["failure_count"], 2)

    def test_named_shared_guides_and_parallel_cross_product(self):
        value = config()
        value["guides"] = {"points": {"a": {"x": 1, "y": 1}, "b": {"x": 2, "y": 1}, "c": {"x": 1, "y": 2}, "d": {"x": 2, "y": 2}},
                           "lines": {"top": {"start": "a", "end": "b"}, "bottom": {"start": "c", "end": "d"}, "left": {"start": "a", "end": "c"}},
                           "parallel": [{"first": "top", "second": "bottom"}]}
        plan = square_plan()
        plan["checks"] += [{"kind": "guide_line", "id": "guide_top", "guide": "top", "palette_id": "ink"},
                           {"kind": "guide_line", "id": "guide_left", "guide": "left", "palette_id": "ink"}]
        native = parse(AssetConfig, value); validate_config(native)
        self.assertTrue(geometry(SQUARE_RGBA, parse(LayerPlan, plan), native)["passed"])
        value["guides"]["points"]["d"]["y"] = 3
        report = geometry(SQUARE_RGBA, parse(LayerPlan, plan), parse(AssetConfig, value))
        self.assertFalse(report["passed"])
        self.assertEqual(report["checks"][-1]["cross_product"], 1)
        value["guides"]["points"]["a"]["y"] = 0
        report = geometry(SQUARE_RGBA, parse(LayerPlan, plan), parse(AssetConfig, value))
        self.assertFalse(report["checks"][2]["passed"])
        self.assertFalse(report["checks"][3]["passed"])

    def test_native_line_samples(self):
        cases = [((0, 0), (4, 2), [(0, 0), (1, 1), (2, 1), (3, 2), (4, 2)]),
                 ((3, 0), (0, 3), [(3, 0), (2, 1), (1, 2), (0, 3)]),
                 ((1, 1), (1, 3), [(1, 1), (1, 2), (1, 3)])]
        for start, end, expected in cases:
            self.assertEqual(list(line_points(Point(x=start[0], y=start[1]), Point(x=end[0], y=end[1]))), expected)

    def test_independent_shelves_subset_pixels_padding_and_metadata(self):
        native = parse(AssetConfig, config(["base", "detail"]))
        detail = square_plan("detail")
        detail["rows"] = [[[4, "clear"]], [[4, "clear"]], [[2, "clear"], [1, "gold"], [1, "clear"]], [[4, "clear"]]]
        detail["checks"] = [{"kind": "bounds", "id": "bounds", "rect": {"x": 2, "y": 2, "width": 1, "height": 1}},
                            {"kind": "probe", "id": "center", "point": {"x": 2, "y": 2}, "palette_id": "gold"}]
        plans = [parse(LayerPlan, square_plan()), parse(LayerPlan, detail)]
        spec = parse(AtlasSpec, {"max_width": 8, "padding": 1, "entries": [
            {"name": "square", "layer_ids": ["base"], "crop": {"x": 1, "y": 1, "width": 2, "height": 2}, "anchor": {"x": 1, "y": 2}, "state": "idle", "direction": "front"},
            {"name": "strip", "layer_ids": ["base"], "crop": {"x": 0, "y": 1, "width": 3, "height": 1}, "anchor": {"x": 0, "y": 1}, "state": "idle", "direction": "side"},
            {"name": "detail", "layer_ids": ["base", "detail"], "crop": {"x": 2, "y": 0, "width": 1, "height": 3}, "anchor": {"x": 1, "y": 3}, "state": "active", "direction": "back"}]})
        rectangles = [{"x": 1, "y": 1, "width": 2, "height": 2}, {"x": 4, "y": 1, "width": 3, "height": 1}, {"x": 1, "y": 4, "width": 1, "height": 3}]
        entries = []
        for entry, rectangle in zip(spec.entries, rectangles):
            entries.append({**entry.model_dump(), "rect": rectangle, "canvas": {"width": 4, "height": 4}})
        metadata = {"format": 1, "width": 8, "height": 8, "padding": 1, "entries": entries,
                    "source_master_hash": "known-master", "source_plan_hashes": {p.id: canonical_hash(p.model_dump(mode="json")) for p in plans},
                    "spec_hash": canonical_hash(spec.model_dump(mode="json")), "rotation": False, "scale": 1}
        expected = Image.new("RGBA", (8, 8), CLEAR)
        for point, color in {(1, 1): INK, (2, 1): INK, (1, 2): INK, (2, 2): INK,
                             (5, 1): INK, (6, 1): INK, (1, 5): INK, (1, 6): GOLD}.items():
            expected.putpixel(point, color)
        with scratch_case("atlas-oracle") as folder:
            path = Path(folder) / "atlas.png"; expected.save(path)
            report = verify_atlas(native, plans, spec, metadata, path, "known-master")
            self.assertTrue(report["passed"])
            self.assertEqual(report["pixels"]["checked_pixels"], 64)
            bad = copy.deepcopy(metadata); bad["entries"][1]["anchor"]["x"] = 1
            self.assertFalse(verify_atlas(native, plans, spec, bad, path, "known-master")["metadata_match"])
            expected.putpixel((7, 7), GOLD); expected.save(path)
            report = verify_atlas(native, plans, spec, metadata, path, "known-master")
            self.assertEqual(report["classification"], "implementation_mismatch")
            self.assertEqual(report["pixels"]["mismatch_count"], 1)
            self.assertEqual(report["pixels"]["samples"][0], {"x": 7, "y": 7, "expected": list(CLEAR), "actual": list(GOLD)})
