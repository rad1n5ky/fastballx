"""Draws launcher/fastballx.ico: the menu's baseball on its navy ground. py -3 -I tools/make_icon.py

Our own drawing, standard library only. The .ico is tracked; run this only to change it.
"""
import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "launcher" / "fastballx.ico"
SIZES = (16, 24, 32, 48, 64, 128, 256)
NAVY_TOP, NAVY, BALL, SHADE, RED = (0x1d, 0x31, 0x56), (0x0a, 0x15, 0x28), (0xf5, 0xf8, 0xfd), (0xb9, 0xc6, 0xdc), (0xd9, 0x21, 0x3c)
SAMPLES = 4


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def colour(x, y, small):
    """The colour and coverage at a point of the unit square."""
    corner = 0.22
    qx, qy = max(abs(x - 0.5) - (0.5 - corner), 0), max(abs(y - 0.5) - (0.5 - corner), 0)
    if math.hypot(qx, qy) > corner:
        return (0, 0, 0), 0
    radius = 0.40
    dx, dy = (x - 0.5) / radius, (y - 0.5) / radius
    if math.hypot(dx, dy) > 1:
        return mix(NAVY_TOP, NAVY, y), 1
    turn = -0.42
    u, v = dx * math.cos(turn) - dy * math.sin(turn), dx * math.sin(turn) + dy * math.cos(turn)
    base = mix(BALL, SHADE, max(0.0, min(1.0, (dx + dy) * 0.55)))
    thick = 0.075 if small else 0.04
    for side in (-1, 1):
        cx = side * 1.42
        distance, angle = math.hypot(u - cx, v), math.atan2(v, (cx - u) * side)
        if abs(distance - 1.0) < thick:
            return RED, 1
        if not small and abs(distance - 1.0) < 0.14 and abs(angle) < 0.75:
            step = 0.17
            if abs((angle + step / 2) % step - step / 2) < 0.028:
                return RED, 1
    return base, 1


def png(size):
    rows = b""
    small = size <= 32
    for py in range(size):
        rows += b"\0"
        for px in range(size):
            total, cover = [0.0, 0.0, 0.0], 0
            for sy in range(SAMPLES):
                for sx in range(SAMPLES):
                    c, a = colour((px + (sx + 0.5) / SAMPLES) / size, (py + (sy + 0.5) / SAMPLES) / size, small)
                    cover += a
                    total = [t + v * a for t, v in zip(total, c)]
            rows += bytes(round(t / cover) for t in total) if cover else b"\0\0\0"
            rows += bytes([round(255 * cover / SAMPLES ** 2)])

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def main():
    images = [png(s) for s in SIZES]
    out, at = struct.pack("<HHH", 0, 1, len(images)), 6 + 16 * len(images)
    for size, data in zip(SIZES, images):
        out += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), at)
        at += len(data)
    OUT.write_bytes(out + b"".join(images))
    print(f"{OUT}: {at} bytes")


if __name__ == "__main__":
    main()
