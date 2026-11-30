"""Print a small authored RLE plan; no rendered input is read."""

import argparse
import json


def main() -> None:
    parser = argparse.ArgumentParser(description="Print a 4x4 centered-square plan for the specification's palette.")
    parser.add_argument("--layer-id", default="base")
    arguments = parser.parse_args()
    rows = []
    for y in range(4):
        rows.append([[4, "clear"]] if y in (0, 3) else [[1, "clear"], [2, "ink"], [1, "clear"]])
    plan = {"id": arguments.layer_id, "rows": rows,
            "rationale": "A centered two-by-two solid square with a one-pixel transparent margin.",
            "checks": [{"kind": "bounds", "id": "bounds", "rect": {"x": 1, "y": 1, "width": 2, "height": 2}},
                       {"kind": "probe", "id": "center", "point": {"x": 1, "y": 1}, "palette_id": "ink"},
                       {"kind": "line", "id": "top", "start": {"x": 1, "y": 1}, "end": {"x": 2, "y": 1}, "palette_id": "ink"}]}
    print(json.dumps(plan, indent=2))


if __name__ == "__main__":
    main()
