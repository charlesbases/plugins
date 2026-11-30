"""外部 SDK、真实隔离 Aseprite、逐层门槛及发布寿命回归。"""

import copy
import io
import json
import os
import shutil
import unittest
from pathlib import Path

from PIL import Image
import jsonschema

from support import (SCRATCH, encode_rows, external_session, merge, restore_profile_read_access_times,
                     personal_profile_snapshot, review_args, rgba, scratch_case, sha, write_json)
from artwork import HEIGHT, LAYERS, PALETTE, WIDTH, asset_config, planned_layer
from ase_reader import read_native_ase


class McpWorkflowTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("ASEPRITE_BIN"):
            raise unittest.SkipTest("Set ASEPRITE_BIN to the licensed executable for real integration checks.")
        cls.profile_before = personal_profile_snapshot()

    async def asyncTearDown(self):
        changes = restore_profile_read_access_times(self.profile_before)
        write_json(SCRATCH / "profile-after.json", {"changes": changes, "read_access_times_restored": True})
        self.assertEqual(changes, [], "Personal profile changed; preserve evidence and attribute before any restoration.")

    async def review(self, client, asset, target, verdict="accept", **overrides):
        arguments = review_args(target, verdict); arguments.update(overrides)
        return await client.call("review", expected=verdict == "accept", asset_path=asset, **arguments)

    async def test_discovery_schemas_resource_and_actual_errors(self):
        async with external_session("discovery") as client:
            result = await client.session.list_tools()
            tools = result.model_dump(mode="json", by_alias=True)["tools"]
            expected = {"doctor", "create_asset", "submit_plan", "render_layer", "verify", "review", "compose", "export_atlas", "status", "preview"}
            self.assertEqual({tool["name"] for tool in tools}, expected)
            for tool in tools:
                jsonschema.Draft202012Validator.check_schema(tool["inputSchema"])
                self.assertEqual(tool["inputSchema"]["type"], "object")
            write_json(SCRATCH / "discovery-tool-schemas.json", tools)
            resource = await client.session.read_resource("pixelwright://contract")
            self.assertIn("native contract v1", resource.model_dump(mode="json", by_alias=True)["contents"][0]["text"])
            doctor = await client.call("doctor")
            self.assertIsNone(doctor["aseprite_version"])
            self.assertFalse(doctor["profile_verified"])
            error = await client.call("doctor", expected=False, invented=True)
            self.assertEqual(error["error"]["code"], "plan_invalid")
            error = await client.call("status", expected=False, asset_path="relative/path")
            self.assertEqual(error["error"]["code"], "path_error")
            error = await client.call("create_asset", expected=False, project_root=str(SCRATCH), resource_dir="resources", asset_name="bad", config={"width": 4}, planner_id="calibration")
            self.assertIn("sdk_error", error)

    async def _accept_pending(self, client, asset):
        rendered = await client.call("render_layer", asset_path=asset, implementer_id="synthetic-calibration-implementer")
        self.assertEqual(rendered["phase"], "rendered")
        report = await client.call("verify", asset_path=asset, target="layer", verifier_id="synthetic-calibration-verifier")
        self.assertFalse(report["receipt"]["report"]["visual_approval"])
        await self.review(client, asset, "layer")
        await client.call("compose", asset_path=asset)
        checked = await client.call("verify", asset_path=asset, target="composite", verifier_id="synthetic-calibration-verifier")
        await self.review(client, asset, "composite")
        return checked["receipt"]["report"]

    async def _publish(self, client, asset, spec):
        await client.call("export_atlas", asset_path=asset, spec=spec, implementer_id="synthetic-calibration-implementer")
        verified = await client.call("verify", asset_path=asset, target="atlas", verifier_id="synthetic-calibration-verifier")
        self.assertFalse(verified["receipt"]["report"]["visual_approval"])
        return await self.review(client, asset, "atlas")

    async def test_real_seven_layer_sample_revision_and_atlas_lifetime(self):
        project = SCRATCH / "original 项目 with spaces"
        if project.exists():
            self.assertEqual((project / ".t2-owned").read_text(), "pixelwright-t2")
            self.assertTrue(project.resolve().is_relative_to(SCRATCH))
            shutil.rmtree(project)
        project.mkdir(); (project / ".t2-owned").write_text("pixelwright-t2")
        matrices, plans = {}, {}
        async with external_session("full-flow") as client:
            created = await client.call("create_asset", project_root=str(project), resource_dir="resources", asset_name="architecture", config=asset_config(), planner_id="synthetic-calibration-planner")
            asset, root = created["asset_path"], Path(created["asset_path"])
            doctor = await client.call("doctor", asset_path=asset)
            self.assertTrue(doctor["profile_verified"])
            self.assertEqual(Path(doctor["actual_user_config_path"]).resolve(), root / ".work/doctor/profile")
            self.assertEqual(doctor["process"]["returncode"], 0)
            self.assertFalse((root / ".work/doctor").exists())
            error = await client.call("export_atlas", expected=False, asset_path=asset, spec=self.sample_atlas()[0], implementer_id="calibration")
            self.assertEqual(error["error"]["code"], "phase_error")
            for tool, arguments in (("compose", {}), ("submit_plan", {"plan": planned_layer("empty")[0], "planner_id": "calibration"})):
                error = await client.call(tool, expected=False, asset_path=asset, **arguments)
                self.assertEqual(error["error"]["code"], "phase_error")
            for index, layer in enumerate(LAYERS):
                plan, matrix = planned_layer(layer)
                plans[layer], matrices[layer] = plan, matrix
                if index == 1:
                    input_path = root / ".work/plan-input.json"; input_path.parent.mkdir(exist_ok=True)
                    write_json(input_path, plan)
                    await client.call("submit_plan", asset_path=asset, plan_file=str(input_path), planner_id="synthetic-calibration-planner")
                    self.assertFalse(input_path.exists())
                else:
                    await client.call("submit_plan", asset_path=asset, plan=plan, planner_id="synthetic-calibration-planner")
                await client.call("render_layer", asset_path=asset, implementer_id="synthetic-calibration-implementer")
                if index == 0:
                    error = await client.call("verify", expected=False, asset_path=asset, target="layer", verifier_id="synthetic-calibration-implementer")
                    self.assertEqual(error["error"]["code"], "identity_conflict")
                verified = await client.call("verify", asset_path=asset, target="layer", verifier_id="synthetic-calibration-verifier")
                self.assertFalse(verified["receipt"]["report"]["visual_approval"])
                preview = await client.call("preview", asset_path=asset, target="composite", include_image=True)
                self.assertLessEqual(len(preview["_image"]), 500_000)
                with Image.open(io.BytesIO(preview["_image"])) as shown:
                    self.assertEqual(shown.convert("RGBA").tobytes(), merge(list(matrices.values()), PALETTE))
                if index == 0:
                    for override, code in (({"requirement_checks": []}, "review_incomplete"), ({"reviewer_id": "synthetic-calibration-implementer"}, "identity_conflict"), ({"clean_viewed": False}, "review_incomplete")):
                        arguments = review_args("layer"); arguments.update(override)
                        error = await client.call("review", expected=False, asset_path=asset, **arguments)
                        self.assertEqual(error["error"]["code"], code)
                    error = await client.call("compose", expected=False, asset_path=asset)
                    self.assertEqual(error["error"]["code"], "phase_error")
                    rejected = await self.review(client, asset, "layer", "reject")
                    self.assertEqual(rejected["phase"], "layer_verified")
                    matrix[26][24] = "floor_dark" if matrix[26][24] != "floor_dark" else "floor_light"
                    plan["rows"] = encode_rows(matrix)
                    await client.call("submit_plan", asset_path=asset, plan=plan, planner_id="synthetic-calibration-planner")
                    await client.call("render_layer", asset_path=asset, implementer_id="synthetic-calibration-implementer")
                    await client.call("verify", asset_path=asset, target="layer", verifier_id="synthetic-calibration-verifier")
                await self.review(client, asset, "layer")
                await client.call("compose", asset_path=asset)
                if index < len(LAYERS) - 1:
                    error = await client.call("submit_plan", expected=False, asset_path=asset, plan=planned_layer(LAYERS[index + 1])[0], planner_id="calibration")
                    self.assertEqual(error["error"]["code"], "phase_error")
                await client.call("verify", asset_path=asset, target="composite", verifier_id="synthetic-calibration-verifier")
                await self.review(client, asset, "composite")
                self.assertFalse((root / ".work").exists())
                width, height, native_layers = read_native_ase(root / "asset.aseprite")
                self.assertEqual((width, height), (WIDTH, HEIGHT))
                self.assertEqual([entry["name"] for entry in native_layers], LAYERS[:index + 1])
                for entry in native_layers:
                    self.assertEqual(bytes(entry["pixels"]), rgba(matrices[entry["name"]], PALETTE))
                with Image.open(root / "composite.png") as composite:
                    self.assertEqual(composite.convert("RGBA").tobytes(), merge(list(matrices.values()), PALETTE))
            write_json(SCRATCH / "empty-cel-evidence.json", {"layer": native_layers[-1]["name"], "cel_present": native_layers[-1]["cel_present"]})
            spec, rectangles = self.sample_atlas()
            await self._publish(client, asset, spec)
            self.check_sample_atlas(root, spec, rectangles, matrices)
            before = {name: (root / name).read_bytes() for name in ("asset.aseprite", "atlas.png", "atlas.json")}
            published = json.loads((root / "state.json").read_text())["payload"]["published"]
            revised = copy.deepcopy(plans["door"])
            new_matrix = copy.deepcopy(matrices["door"]); new_matrix[18][14] = "wood_light"
            revised["rows"] = encode_rows(new_matrix)
            revised["checks"][1]["palette_id"] = "wood_light"
            revision = {"rect": {"x": 14, "y": 18, "width": 1, "height": 1}, "reason": "Change a single door stud pixel.", "geometry_reason": "The explicit probe color follows the planned one-pixel replacement."}
            outside = copy.deepcopy(revised); outside["rows"][0] = [[48, "gold"]]
            error = await client.call("submit_plan", expected=False, asset_path=asset, plan=outside, revision=revision, planner_id="calibration")
            self.assertEqual(error["error"]["code"], "plan_invalid")
            await client.call("submit_plan", asset_path=asset, plan=revised, revision=revision, planner_id="calibration")
            self.assert_published_unchanged(root, before, published)
            await client.call("render_layer", asset_path=asset, implementer_id="synthetic-calibration-implementer")
            await client.call("verify", asset_path=asset, target="layer", verifier_id="synthetic-calibration-verifier")
            await self.review(client, asset, "layer", "reject")
            self.assert_published_unchanged(root, before, published)
        async with external_session("pending-restart", executable=SCRATCH / "missing-aseprite.exe") as client:
            status = await client.call("status", asset_path=asset)
            self.assertEqual(status["phase"], "layer_verified")
            error = await client.call("render_layer", expected=False, asset_path=asset, implementer_id="synthetic-calibration-implementer")
            self.assertEqual(error["error"]["code"], "tool_error")
            self.assert_published_unchanged(root, before, published)
 
            self.assertFalse((root / ".work").exists())
            self.assertFalse((root / ".lock").exists())
        async with external_session("revision-commit") as client:
            report = await self._accept_pending(client, asset)
            for item in report["protected_content"].values():
                self.assertTrue(item["passed"])
            self.assertEqual(report["protected_content"]["composite_outside_rect"]["checked_pixels"], WIDTH * HEIGHT - 1)
            self.assertFalse((root / "atlas.png").exists())
            self.assertFalse((root / "atlas.json").exists())
            old_layers = {entry["name"]: bytes(entry["pixels"]) for entry in read_native_ase_bytes(before["asset.aseprite"])}
            _, _, current_layers = read_native_ase(root / "asset.aseprite")
            for entry in current_layers:
                actual = bytes(entry["pixels"])
                old = old_layers[entry["name"]]
                offset = (18 * WIDTH + 14) * 4
                if entry["name"] == "door":
                    self.assertEqual(actual[:offset] + actual[offset + 4:], old[:offset] + old[offset + 4:])
                    self.assertEqual(actual[offset:offset + 4], bytes(PALETTE["wood_light"]))
                else:
                    self.assertEqual(actual, old)
            matrices["door"] = new_matrix
            with Image.open(root / "composite.png") as image:
                self.assertEqual(image.convert("RGBA").tobytes(), merge(list(matrices.values()), PALETTE))
            await self._publish(client, asset, spec)
            self.check_sample_atlas(root, spec, rectangles, matrices)
            before = {name: (root / name).read_bytes() for name in ("asset.aseprite", "atlas.png", "atlas.json")}
            published = json.loads((root / "state.json").read_text())["payload"]["published"]
        async with external_session("reexport-failure", executable=SCRATCH / "missing-aseprite.exe") as client:
            error = await client.call("export_atlas", expected=False, asset_path=asset, spec=spec, implementer_id="synthetic-calibration-implementer")
            self.assertEqual(error["error"]["code"], "tool_error")
            self.assert_published_unchanged(root, before, published)
        async with external_session("reexport-repair") as client:
            replacement = copy.deepcopy(spec); replacement["entries"][0]["anchor"]["x"] = 23
            await client.call("export_atlas", asset_path=asset, spec=replacement, implementer_id="synthetic-calibration-implementer")
            await client.call("verify", asset_path=asset, target="atlas", verifier_id="synthetic-calibration-verifier")
            await self.review(client, asset, "atlas", "reject")
            self.assert_published_unchanged(root, before, published)
            await self.review(client, asset, "atlas")
            self.assertNotEqual((root / "atlas.json").read_bytes(), before["atlas.json"])
            self.assertEqual((root / "asset.aseprite").read_bytes(), before["asset.aseprite"])
            self.check_sample_atlas(root, replacement, rectangles, matrices)
            source_state = (root / "state.json").read_bytes()
            clean = await client.call("preview", asset_path=asset, target="composite", include_image=True)
            (SCRATCH / "clean-full.png").write_bytes(clean["_image"])
            detail = await client.call("preview", asset_path=asset, target="composite", crop={"x": 7, "y": 6, "width": 12, "height": 18}, scale=4.0, include_image=True)
            (SCRATCH / "native-detail-nearest.png").write_bytes(detail["_image"])
            self.assertEqual(detail["preview_size"], [48, 72])
            with Image.open(io.BytesIO(detail["_image"])) as crop:
                expected_source = Image.frombytes("RGBA", (WIDTH, HEIGHT), merge(list(matrices.values()), PALETTE))
                for y in range(72):
                    for x in range(48):
                        self.assertEqual(crop.getpixel((x, y)), expected_source.getpixel((7 + x // 4, 6 + y // 4)))
            self.assertLessEqual(len(clean["_image"]) + len(detail["_image"]), 500_000)
            self.assertEqual((root / "state.json").read_bytes(), source_state)
            self.assertEqual(sorted(p.name for p in root.iterdir()), [".pixelwright.json", "asset.aseprite", "atlas.json", "atlas.png", "composite.png", "state.json"])
            status = await client.call("status", asset_path=asset)
            self.assertEqual(status["phase"], "complete")
            write_json(SCRATCH / "sample-summary.json", {"asset_path": asset, "dimensions": [WIDTH, HEIGHT], "layers": LAYERS,
                       "master_sha256": sha(root / "asset.aseprite"), "composite_sha256": sha(root / "composite.png"),
                       "preview_bytes": [len(clean["_image"]), len(detail["_image"])], "synthetic_calibration_only": True})

    def assert_published_unchanged(self, root, before, published):
        for name, expected in before.items():
            self.assertEqual((root / name).read_bytes(), expected, name)
        self.assertEqual(json.loads((root / "state.json").read_text())["payload"]["published"], published)

    def sample_atlas(self):
        definitions = [("room", LAYERS, (0, 0, 48, 40), (24, 36), "idle", "front"),
                       ("wall", ["left_wall"], (4, 1, 20, 26), (0, 26), "bare", "left"),
                       ("door", ["door"], (9, 7, 8, 16), (4, 16), "closed", "left"),
                       ("window", ["window"], (31, 9, 8, 11), (4, 11), "lit", "right"),
                       ("floor_crop", ["floor"], (20, 26, 4, 3), (2, 3), "idle", "front")]
        entries = [{"name": name, "layer_ids": layers, "crop": dict(zip(("x", "y", "width", "height"), crop)),
                    "anchor": {"x": anchor[0], "y": anchor[1]}, "state": state, "direction": direction}
                   for name, layers, crop, anchor, state, direction in definitions]
        rectangles = [(1, 1, 48, 40), (50, 1, 20, 26), (71, 1, 8, 16), (1, 42, 8, 11), (10, 42, 4, 3)]
        return {"max_width": 82, "padding": 1, "entries": entries}, rectangles

    def check_sample_atlas(self, root, spec, rectangles, matrices):
        metadata = json.loads((root / "atlas.json").read_text())
        self.assertEqual(len(metadata["entries"]), len(spec["entries"]))
        self.assertEqual((metadata["width"], metadata["height"]), (82, 54))
        expected = Image.new("RGBA", (82, 54), (0, 0, 0, 0))
        with Image.open(root / "atlas.png") as actual:
            actual = actual.convert("RGBA")
            for entry, record, rect in zip(spec["entries"], metadata["entries"], rectangles):
                self.assertEqual(record["rect"], dict(zip(("x", "y", "width", "height"), rect)))
                for key in ("crop", "anchor", "layer_ids", "state", "direction"):
                    self.assertEqual(record[key], entry[key])
                source = Image.frombytes("RGBA", (WIDTH, HEIGHT), merge([matrices[name] for name in entry["layer_ids"]], PALETTE))
                crop = entry["crop"]
                region = source.crop((crop["x"], crop["y"], crop["x"] + crop["width"], crop["y"] + crop["height"]))
                x, y, w, h = rect
                self.assertEqual(actual.crop((x, y, x + w, y + h)).tobytes(), region.tobytes())
                expected.paste(region, (x, y))
            self.assertEqual(actual.tobytes(), expected.tobytes())
        self.assertEqual(metadata["source_master_hash"], sha(root / "asset.aseprite"))
        self.assertEqual(metadata["scale"], 1)
        self.assertIs(metadata["rotation"], False)


def read_native_ase_bytes(raw):
    with scratch_case("baseline-native") as folder:
        path = Path(folder) / "baseline.aseprite"; path.write_bytes(raw)
        return read_native_ase(path)[2]
