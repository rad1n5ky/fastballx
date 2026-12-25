"""Switches one number in the running game's own data together with a live A/B (tools/live_ab.py).

`live_ab.py run` rewrites a live file with a marker key; this program follows that file and writes the game's
number for the marker's value, so `live_ab.py report` compares the two like any other switch. It works from
outside the game and costs the game nothing. It writes only when the number is one it knows (the original or
one of the test values), and puts the original back when the stop file appears.

  py -3 -I tools/game_value_ab.py --file live.txt --stop-file stop.txt --marker KYTY_LIVE_TEST_CP_SPIN_US \
      --va 0x31bef98 --original -14 --value 0=-14 --value 1=-10

--va is the address in the unwrapped eboot.elf (as in patches/*.toml); the relinked program has it at
module base + va + 0x10000.
"""

import argparse
import ctypes
import os
import struct
import sys
import time
from ctypes import wintypes

ACCESS = 0x100438  # wait, query, read, write
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k32.OpenProcess.restype = wintypes.HANDLE
k32.CloseHandle.argtypes = [wintypes.HANDLE]
k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
for name in ("ReadProcessMemory", "WriteProcessMemory"):
    getattr(k32, name).argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                   ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                                       ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
psapi.GetModuleBaseNameW.argtypes = [wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]


def read(handle, address):
    data, got = ctypes.create_string_buffer(4), ctypes.c_size_t()
    if not k32.ReadProcessMemory(handle, address, data, 4, ctypes.byref(got)) or got.value != 4:
        return None
    return struct.unpack("<f", data.raw)[0]


def write(handle, address, value):
    data, got = ctypes.create_string_buffer(struct.pack("<f", value), 4), ctypes.c_size_t()
    return bool(k32.WriteProcessMemory(handle, address, data, 4, ctypes.byref(got))) and got.value == 4


def find_game(offset, known):
    """The mlb26.exe whose number is one of the known values (the launcher starts more than one process)."""
    pids, got = (wintypes.DWORD * 4096)(), wintypes.DWORD()
    psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(got))
    for pid in pids[: got.value // 4]:
        handle = k32.OpenProcess(ACCESS, False, pid)
        if not handle:
            continue
        module, name = wintypes.HMODULE(), ctypes.create_unicode_buffer(260)
        if psapi.EnumProcessModulesEx(handle, ctypes.byref(module), ctypes.sizeof(module), ctypes.byref(got), 3):
            psapi.GetModuleBaseNameW(handle, module, name, 260)
            if name.value.lower() == "mlb26.exe" and read(handle, module.value + offset) in known:
                return handle, module.value + offset, pid
        k32.CloseHandle(handle)
    return None


def marker_value(path, marker):
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            for line in f:
                key, _, value = line.strip().partition("=")
                if key == marker:
                    return value
    except OSError:
        pass
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", required=True)
    parser.add_argument("--stop-file", required=True)
    parser.add_argument("--marker", required=True)
    parser.add_argument("--va", type=lambda x: int(x, 0), required=True)
    parser.add_argument("--original", type=float, required=True)
    parser.add_argument("--value", action="append", required=True, help="<marker value>=<number>")
    parser.add_argument("--log", help="write the messages to this file")
    args = parser.parse_args()
    if args.log:
        sys.stdout = open(args.log, "w", encoding="utf-8")
    # As the game holds them: 1.134 has no exact 32-bit form and would not be recognized when read back.
    single = lambda x: struct.unpack("<f", struct.pack("<f", float(x)))[0]
    values = {k: single(v) for k, _, v in (x.partition("=") for x in args.value)}
    args.original = single(args.original)
    known = {args.original, *values.values()}

    game = None
    while game is None:
        if os.path.exists(args.stop_file):
            return 0
        game = find_game(args.va + 0x10000, known)
        if game is None:
            time.sleep(0.5)
    handle, address, pid = game
    print(f"game {pid}: number at {address:#x} is {read(handle, address)}", flush=True)

    writes = 0
    while k32.WaitForSingleObject(handle, 0) == 0x102 and not os.path.exists(args.stop_file):
        want = values.get(marker_value(args.file, args.marker))
        now = read(handle, address)
        if want is not None and now is not None and now != want:
            if now not in known:
                print(f"the number is {now}, not one of {sorted(known)}: left alone", flush=True)
                return 1
            if write(handle, address, want):
                writes += 1
                print(f"{time.strftime('%H:%M:%S')} {now} -> {want}", flush=True)
        time.sleep(0.02)
    if k32.WaitForSingleObject(handle, 0) == 0x102:
        write(handle, address, args.original)
    print(f"end, {writes} changes", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
