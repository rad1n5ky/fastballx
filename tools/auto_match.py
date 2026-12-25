"""auto_match.py <game log> <pad file> [--period 2.5] [--limit 1500]: plays an exhibition match without a player.

Started next to the game (tools/auto_match.sh does both), with APS5_PAD_INPUT_FILE=<pad file> in the game's environment:
AnyPS5's pad takes presses from that file (engine/anyps5/tools/pad_input.py writes them). It follows the game's own log
("uiEngine: Entering screen: [from->to (state)]"): title, main menu, the third entry (Exhibition), the teams and stadium
as they are, the lineups, then cross every --period seconds: it pitches, swings and skips scenes, so plays keep coming.
Ends when the game does, after --limit seconds, or (exit code 1) when an expected screen does not come.
The route is that of refs/show26-pc/tools/prewarm26.py.
"""
import argparse
import contextlib
import ctypes
import importlib.util
import io
import pathlib
import re
import subprocess
import sys
import time

ENTER = re.compile(rb"uiEngine: Entering screen: \[.*?->(.*?) \((\d+)\)\]")
spec = importlib.util.spec_from_file_location("pad_input", "C:/fbx/engine/anyps5/tools/pad_input.py")
pad_input = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pad_input)

ap = argparse.ArgumentParser()
ap.add_argument("log")
ap.add_argument("pad")
ap.add_argument("--period", type=float, default=2.5)
ap.add_argument("--limit", type=float, default=1500)
arg = ap.parse_args()
log = pathlib.Path(arg.log)
begin = time.monotonic()
seen = []  # screens entered and not looked at yet: (name, state)
offset = 0
rest = b""


# No other program is started while the match runs: each would run on the command thread's core for a moment.
kernel32 = ctypes.WinDLL("kernel32")
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
game = None  # its process handle, once it was seen


def running():
    global game
    if game is None:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq mlb26.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
        if m := re.search(r'"mlb26\.exe","(\d+)"', out):
            game = kernel32.OpenProcess(0x100000, False, int(m[1]))  # SYNCHRONIZE
        return game is not None
    return kernel32.WaitForSingleObject(game, 0) == 0x102  # WAIT_TIMEOUT: still running


def say(text):
    print(f"auto_match {time.monotonic() - begin:6.1f}s: {text}", flush=True)


def poll():
    global offset, rest
    try:
        with log.open("rb") as f:
            f.seek(offset)
            data = f.read()
    except OSError:
        return
    offset += len(data)
    lines = (rest + data).split(b"\n")
    rest = lines.pop()
    for line in lines:
        if m := ENTER.search(line):
            seen.append((m[1].decode("latin1"), int(m[2])))


def press(button, ms):
    with contextlib.redirect_stdout(io.StringIO()):
        pad_input.main([arg.pad, button, "--hold-ms", str(ms)])


def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        poll()
        time.sleep(0.2)
    if not running():
        say("the game ended")
        sys.exit(0)


def wait_for(names, timeout, advance=0.0, ms=600):
    """The first of `names` ("screen" or "screen:state") entered since the last call; cross every `advance` seconds."""
    end = time.monotonic() + timeout
    again = time.monotonic() + advance
    while time.monotonic() < end:
        poll()
        while seen:
            name, state = seen.pop(0)
            for want in names:
                if want in (name, f"{name}:{state}"):
                    say(want)
                    return want
        if advance and time.monotonic() >= again:
            press("cross", ms)
            again = time.monotonic() + advance
        wait(0.2)
    say(f"no {' / '.join(names)} after {timeout} s: stopped")
    sys.exit(1)


for _ in range(120):
    if running():
        break
    time.sleep(0.5)
wait_for(["TitleLoadingScreen"], 240, advance=5)
wait_for(["ol_OnlineEntry:0"], 160, advance=7)
wait_for(["GameModesMain:60", "GameModesMain:0"], 60)
wait(4)
if any(name == "Selection Box 2" for name, _ in seen):  # "resume the game?"
    say("a dialog: cross")
    press("cross", 350)
    wait(4)
for _ in range(2):
    press("down", 180)
    wait(2)
press("cross", 450)
wait_for(["TeamSelect"], 45)
wait(4)
press("cross", 350)
wait_for(["StadiumSelect"], 45, advance=4, ms=350)
wait(5)
press("cross", 350)
panel = wait_for(["StartingLineup", "SelectStarter", "PreGameLineup"], 140, advance=8, ms=350)
if panel != "StartingLineup":
    wait_for(["StartingLineup"], 140, advance=4, ms=350)
wait_for(["Scorebar"], 260, advance=5)
say("the match is on")
while time.monotonic() - begin < arg.limit:
    wait(arg.period)
    press("cross", 550)
say("time is up")
