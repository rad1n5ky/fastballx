"""Save pictures of the game's or a replay's window, to look at a change without a player.

  py -3 -I tools/grab_window.py OUTDIR [--count 16] [--every 0.13] [--after 0] [--title "Source build"]

Waits (at most --wait seconds) until a window whose title contains --title is there, then --after seconds more, and
writes OUTDIR/00.png ... Only that window is copied (PrintWindow), whatever lies over it.
"""

import argparse
import ctypes
import pathlib
import struct
import time
import zlib
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
PW_CLIENTONLY, PW_RENDERFULLCONTENT = 1, 2


class BitmapInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG), ("planes", wintypes.WORD),
                ("bits", wintypes.WORD), ("rest", wintypes.DWORD * 6)]


for name, result, arguments in [
    ("GetDC", wintypes.HDC, [wintypes.HWND]),
    ("ReleaseDC", ctypes.c_int, [wintypes.HWND, wintypes.HDC]),
    ("PrintWindow", wintypes.BOOL, [wintypes.HWND, wintypes.HDC, wintypes.UINT]),
]:
    function = getattr(user32, name)
    function.restype, function.argtypes = result, arguments
for name, result, arguments in [
    ("CreateCompatibleDC", wintypes.HDC, [wintypes.HDC]),
    ("CreateCompatibleBitmap", wintypes.HBITMAP, [wintypes.HDC, ctypes.c_int, ctypes.c_int]),
    ("SelectObject", wintypes.HGDIOBJ, [wintypes.HDC, wintypes.HGDIOBJ]),
    ("DeleteObject", wintypes.BOOL, [wintypes.HGDIOBJ]),
    ("DeleteDC", wintypes.BOOL, [wintypes.HDC]),
    ("GetDIBits", ctypes.c_int, [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                                 ctypes.c_void_p, wintypes.UINT]),
]:
    function = getattr(gdi32, name)
    function.restype, function.argtypes = result, arguments


def find(title: str) -> int:
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(window, _):
        text = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(window, text, 512)
        if title in text.value and user32.IsWindowVisible(window):
            found.append(window)
        return True

    user32.EnumWindows(visit, 0)
    return found[0] if found else 0


def write_png(path: pathlib.Path, width: int, height: int, bgrx: bytes) -> None:
    rgb = bytearray(width * height * 3)
    for channel in range(3):
        rgb[channel::3] = bgrx[2 - channel::4]
    rows = b"".join(b"\0" + rgb[y * width * 3:(y + 1) * width * 3] for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 1)) + chunk(b"IEND", b""))


def grab(window: int) -> tuple[int, int, bytes]:
    rect = wintypes.RECT()
    user32.GetClientRect(window, ctypes.byref(rect))
    width, height = rect.right, rect.bottom
    screen = user32.GetDC(window)
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
    old = gdi32.SelectObject(memory, bitmap)
    user32.PrintWindow(window, memory, PW_CLIENTONLY | PW_RENDERFULLCONTENT)
    gdi32.SelectObject(memory, old)
    info = BitmapInfo(40, width, -height, 1, 32)
    data = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(memory, bitmap, 0, height, data, ctypes.byref(info), 0)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(window, screen)
    return width, height, data.raw[:width * height * 4]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=pathlib.Path)
    parser.add_argument("--count", type=int, default=16)
    parser.add_argument("--every", type=float, default=0.13)
    parser.add_argument("--after", type=float, default=0.0)
    parser.add_argument("--wait", type=float, default=60.0)
    parser.add_argument("--title", default="Source build")
    options = parser.parse_args()
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    end = time.monotonic() + options.wait
    while not (window := find(options.title)):
        if time.monotonic() > end:
            raise SystemExit("no such window")
        time.sleep(0.2)
    time.sleep(options.after)
    options.out.mkdir(parents=True, exist_ok=True)
    pictures = []
    for _ in range(options.count):
        start = time.monotonic()
        pictures.append(grab(window))
        time.sleep(max(0.0, options.every - (time.monotonic() - start)))
    for i, picture in enumerate(pictures):
        write_png(options.out / f"{i:02}.png", *picture)
    print(f"{options.count} pictures in {options.out}")


if __name__ == "__main__":
    main()
