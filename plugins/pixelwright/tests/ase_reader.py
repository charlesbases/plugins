"""只读独立 ASE 校验器：固定单帧 RGBA 测试子集，不依赖生产 Lua。"""

import struct
import zlib
from pathlib import Path


def read_native_ase(path):
    raw = Path(path).read_bytes()
    size, magic, frames, width, height, depth = struct.unpack_from("<IHHHHH", raw)
    if (size, magic, frames, depth) != (len(raw), 0xA5E0, 1, 32):
        raise AssertionError("Unexpected ASE header")
    frame_size, frame_magic, old_chunks = struct.unpack_from("<IHH", raw, 128)
    if frame_magic != 0xF1FA or frame_size + 128 != len(raw):
        raise AssertionError("Unexpected static ASE frame")
    count = struct.unpack_from("<I", raw, 140)[0] or old_chunks
    offset, layers, cels = 144, [], []
    for _ in range(count):
        chunk_size, kind = struct.unpack_from("<IH", raw, offset)
        payload = raw[offset + 6:offset + chunk_size]
        if kind == 0x2004:
            flags, layer_type, child, _, _, blend, opacity = struct.unpack_from("<HHHHHHB", payload)
            length = struct.unpack_from("<H", payload, 16)[0]
            name = payload[18:18 + length].decode("utf-8")
            if (layer_type, child, blend, opacity, flags & 1) != (0, 0, 0, 255, 1):
                raise AssertionError("Unexpected layer metadata")
            layers.append({"name": name, "pixels": bytearray(width * height * 4), "cel_present": False})
        elif kind == 0x2005:
            index, x, y, opacity, cel_type, z_index = struct.unpack_from("<HhhBHh", payload)
            if cel_type not in (0, 2) or opacity != 255 or z_index != 0:
                raise AssertionError("Unexpected cel metadata")
            cel_width, cel_height = struct.unpack_from("<HH", payload, 16)
            pixels = zlib.decompress(payload[20:]) if cel_type == 2 else payload[20:]
            if len(pixels) != cel_width * cel_height * 4:
                raise AssertionError("Malformed cel pixels")
            cels.append((index, x, y, cel_width, cel_height, pixels))
        offset += chunk_size
    if offset != len(raw):
        raise AssertionError("Unexpected trailing ASE bytes")
    for index, x, y, cel_width, cel_height, pixels in cels:
        layer = layers[index]; layer["cel_present"] = True
        for row in range(cel_height):
            begin = ((y + row) * width + x) * 4
            layer["pixels"][begin:begin + cel_width * 4] = pixels[row * cel_width * 4:(row + 1) * cel_width * 4]
    return width, height, layers
