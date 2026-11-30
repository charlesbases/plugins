"""原创 48×40 建筑校准素材；先验坐标，不读取任何旧图片。"""

from support import encode_rows

WIDTH, HEIGHT = 48, 40
LAYERS = ["floor", "left_wall", "right_wall", "trim", "door", "window", "empty"]
PALETTE = {"clear": [0, 0, 0, 0], "outline": [39, 35, 48, 255], "floor_dark": [104, 65, 58, 255],
           "floor_light": [144, 93, 69, 255], "left": [170, 113, 99, 255], "left_light": [194, 139, 111, 255],
           "right": [110, 79, 96, 255], "right_light": [134, 94, 112, 255], "trim": [76, 71, 89, 255],
           "trim_light": [115, 111, 121, 255], "wood": [100, 55, 48, 255], "wood_light": [144, 83, 58, 255],
           "gold": [222, 168, 77, 255], "glass": [67, 121, 139, 255], "glass_light": [110, 175, 181, 255]}


def asset_config():
    return {"width": WIDTH, "height": HEIGHT, "palette": PALETTE, "layers": LAYERS,
            "requirements": [{"id": "silhouette", "text": "Original validation vignette: floor, two walls, low trim, door and window, fixed 2:1 axes."}],
            "guides": {"points": {"corner": {"x": 24, "y": 16}, "left": {"x": 4, "y": 26},
                                   "right": {"x": 44, "y": 26}, "front": {"x": 24, "y": 36}},
                       "lines": {"left_axis": {"start": "corner", "end": "left"},
                                 "front_axis": {"start": "right", "end": "front"}},
                       "parallel": [{"first": "left_axis", "second": "front_axis"}]}}


def planned_layer(name):
    matrix = [["clear"] * WIDTH for _ in range(HEIGHT)]
    if name == "floor":
        for y in range(16, 37):
            radius = 2 * min(y - 16, 36 - y)
            for x in range(24 - radius, 25 + radius):
                matrix[y][x] = "outline" if x in (24 - radius, 24 + radius) else ("floor_light" if (x + 2 * y) % 12 < 6 else "floor_dark")
        rect, probe, color = (4, 16, 41, 21), (24, 36), "outline"
    elif name in ("left_wall", "right_wall"):
        xs = range(4, 24) if name == "left_wall" else range(24, 45)
        for x in xs:
            top = 12 - x // 2 if name == "left_wall" else (x - 24) // 2
            for y in range(top, top + 17):
                face = "left" if name == "left_wall" else "right"
                matrix[y][x] = "outline" if y in (top, top + 16) or x in (4, 24, 44) else (face + "_light" if (x + y) % 11 == 0 else face)
        rect, probe, color = ((4, 1, 20, 26), (4, 10), "outline") if name == "left_wall" else ((24, 0, 21, 27), (24, 0), "outline")
    elif name == "trim":
        for x in range(4, 45):
            bottom = 28 - x // 2 if x < 24 else 16 + (x - 24) // 2
            for y in range(bottom - 2, bottom + 1):
                matrix[y][x] = "trim_light" if y == bottom - 2 else "trim"
        rect, probe, color = (4, 14, 41, 13), (24, 14), "trim_light"
    elif name == "door":
        for x in range(9, 17):
            top = 15 - x // 2
            for y in range(top, top + 12):
                matrix[y][x] = "outline" if x in (9, 16) or y == top else ("wood_light" if x % 3 == 0 else "wood")
        matrix[18][14] = "gold"
        rect, probe, color = (9, 7, 8, 16), (14, 18), "gold"
    elif name == "window":
        for x in range(31, 39):
            top = 6 + (x - 24) // 2
            for y in range(top, top + 7):
                matrix[y][x] = "outline" if x in (31, 38) or y in (top, top + 6) else ("gold" if x == 34 or y == top + 3 else ("glass_light" if x < 34 else "glass"))
        rect, probe, color = (31, 9, 8, 11), (31, 9), "outline"
    else:
        assert name == "empty"
        rect, probe, color = None, (0, 0), "clear"
    bounds = None if rect is None else dict(zip(("x", "y", "width", "height"), rect))
    plan = {"id": name, "rows": encode_rows(matrix), "rationale": "Authored native architecture calibration before rendering; not a game design or aesthetic approval.",
            "checks": [{"kind": "bounds", "id": "bounds", "rect": bounds},
                       {"kind": "probe", "id": "probe", "point": {"x": probe[0], "y": probe[1]}, "palette_id": color}]}
    return plan, matrix
