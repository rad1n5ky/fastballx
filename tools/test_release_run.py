"""Starts the game of an installed release as the launcher does, presses cross through the first screens to the main menu,
closes the window and says how the game ended. Only stops the game it started.

    py -3 -I tools/test_release_run.py <release folder> [--resolution 1080] [--after-menu 20] [--timeout 300]

The presses go through AnyPS5's scripted pad (APS5_PAD_INPUT_FILE), as in tools/auto_match.py. The first start of a fresh
install ends at the game's own setup (favourite team, difficulty): go through that once by hand, then run this again.
"""
import argparse
import contextlib
import ctypes
import importlib.util
import io
import json
import os
import re
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# "uiEngine: Entering screen: [from->to (state)]" in the game's own log; state 59 is still behind the title
MENU = re.compile(rb"->GameModesMain \((60|0)\)")
WM_CLOSE = 0x10


def pad_input():
    spec = importlib.util.spec_from_file_location("pad_input", ROOT / "engine" / "anyps5" / "tools" / "pad_input.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def close_windows(pid):
    user = ctypes.WinDLL("user32")
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(window, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(window):
            found.append(window)
        return True
    user.EnumWindows(each, 0)
    for window in found:
        user.PostMessageW(window, WM_CLOSE, 0, 0)
    return len(found)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("release", type=Path)
    ap.add_argument("--resolution", default="1080")
    ap.add_argument("--after-menu", type=float, default=20)
    ap.add_argument("--timeout", type=float, default=300)
    a = ap.parse_args()
    engine, log = a.release / "engine", a.release / "game" / "logs" / "anyps5.log"
    pad, presses = ROOT / "work" / "scratch" / "release-pad.txt", pad_input()
    pad.unlink(missing_ok=True)
    began = time.monotonic()
    setup = subprocess.Popen([str(engine / "python" / "python.exe"), "-I", "-X", "utf8", "-m", "installer", "play",
                              "--resolution", a.resolution], cwd=engine, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             env={**os.environ, "APS5_PAD_INPUT_FILE": str(pad)})
    events = []

    def read():
        for line in setup.stdout:
            print(line.decode("utf-8", "replace").rstrip(), flush=True)
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
    reader = threading.Thread(target=read)
    reader.start()
    menu, pressed = None, 0
    while setup.poll() is None:
        time.sleep(1)
        now = time.monotonic() - began
        if menu is None and log.is_file() and MENU.search(log.read_bytes()):
            menu = now
            print(f"menu after {now:.0f} s", flush=True)
        if menu is None and now > 10 and now - pressed > 5:
            pressed = now
            with contextlib.redirect_stdout(io.StringIO()):
                presses.main([str(pad), "cross", "--hold-ms", "500"])
        if menu is not None and now > menu + a.after_menu or now > a.timeout:
            break
    pid = next((e["pid"] for e in events if e.get("type") == "started"), None)
    if setup.poll() is None and pid:
        print(f"closing {close_windows(pid)} window(s)", flush=True)
        try:
            setup.wait(30)
        except subprocess.TimeoutExpired:
            print("the game did not end by itself within 30 s: stopped", flush=True)
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
    setup.wait(30)
    reader.join()
    return 0 if menu is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
