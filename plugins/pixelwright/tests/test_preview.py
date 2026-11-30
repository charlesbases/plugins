"""真实高熵 PNG 的 500 KB 上限与无损局部预览。"""

import io
import json
import os
import random
import unittest
from pathlib import Path

from PIL import Image

from support import (SCRATCH, encode_rows, external_session, personal_profile_snapshot, restore_profile_read_access_times,
                     scratch_case, sha, write_json)


class PreviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_encoded_limit_crop_and_source_preservation(self):
        if not os.environ.get("ASEPRITE_BIN"):
            self.skipTest("Set ASEPRITE_BIN for the real preview boundary.")
        before = personal_profile_snapshot()
        rng = random.Random(2819)
        palette = {f"p{i}": [i % 256, i // 256, rng.randrange(256), 255] for i in range(1024)}
        matrix = [[f"p{rng.randrange(1024)}" for _ in range(512)] for _ in range(512)]
        config = {"width": 512, "height": 512, "layers": ["noise"], "palette": palette,
                  "requirements": [{"id": "native", "text": "A deterministic preplanned native test field."}]}
        plan = {"id": "noise", "rows": encode_rows(matrix), "rationale": "Preplanned high-entropy field tests the actual encoded PNG budget.",
                "checks": [{"kind": "bounds", "id": "bounds", "rect": {"x": 0, "y": 0, "width": 512, "height": 512}},
                           {"kind": "probe", "id": "origin", "point": {"x": 0, "y": 0}, "palette_id": matrix[0][0]}]}
        try:
            with scratch_case("preview-budget") as folder:
                async with external_session("preview-budget") as client:
                    result = await client.call("create_asset", project_root=folder, resource_dir="resources", asset_name="budget", config=config, planner_id="calibration")
                    asset = result["asset_path"]; root = Path(asset)
                    await client.call("submit_plan", asset_path=asset, plan=plan, planner_id="calibration")
                    await client.call("render_layer", asset_path=asset, implementer_id="implementer")
                    frozen = json.loads((root / "state.json").read_text())["payload"]["pending"]["plan_hash"]
                    files = {name: sha(root / ".work" / name) for name in ("candidate.aseprite", "layer.png", "composite.png")}
                    error = await client.call("preview", expected=False, asset_path=asset, target="composite", include_image=True)
                    self.assertEqual(error["error"]["code"], "preview_too_large")
                    self.assertGreater(error["error"]["details"]["bytes"], 500_000)
                    crop = await client.call("preview", asset_path=asset, target="composite", crop={"x": 11, "y": 13, "width": 32, "height": 24}, scale=2.0, include_image=True)
                    self.assertEqual(crop["native_size"], [512, 512])
                    self.assertEqual(crop["preview_size"], [64, 48])
                    self.assertEqual(crop["preview_bytes"], len(crop["_image"]))
                    self.assertLessEqual(len(crop["_image"]), 500_000)
                    with Image.open(io.BytesIO(crop["_image"])) as actual:
                        for y in range(48):
                            for x in range(64):
                                self.assertEqual(actual.getpixel((x, y)), tuple(palette[matrix[13 + y // 2][11 + x // 2]]))
                    self.assertEqual({name: sha(root / ".work" / name) for name in files}, files)
                    self.assertEqual(json.loads((root / "state.json").read_text())["payload"]["pending"]["plan_hash"], frozen)
                    for arguments in ({"scale": 0.0}, {"crop": {"x": 511, "y": 0, "width": 2, "height": 1}}):
                        await client.call("preview", expected=False, asset_path=asset, target="composite", **arguments)
                    write_json(SCRATCH / "preview-limit-evidence.json", {"full_encoded_bytes": error["error"]["details"]["bytes"],
                               "crop_encoded_bytes": len(crop["_image"]), "source_unchanged": True, "plan_hash": frozen})
        finally:
            self.assertEqual(restore_profile_read_access_times(before), [])
