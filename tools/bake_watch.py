"""bake_watch.py <out.csv> [info.txt]: when the game bakes its stadium lighting, how, and who asked for it.

Started by tools/profile-run.cmd; it waits for mlb26.exe, reads a few bytes of it every 5 ms (reads only) and ends with
it. One line per change of the lighting manager's state:
  t_us      time in the profile's clock (info.txt origin_ns), or microseconds since this script started
  flags     manager +0xb9c: bit 0 a bake runs, 0x100 switch the buffers at its end, 0x200 all steps in one frame
  step      manager +0x10
  first     manager +0x288: 0 while the scene has no finished bake (the game then blocks by itself)
  buffer    manager +0xb98, the lighting buffer in use
  asker     ELF address after the call of the last request that started a bake (patches/01.018.000.toml, site 7)
  hour0/1   manager +0x101050, the hour each lighting buffer was (or is being) baked for
  clock     the hour of the game's clock
"""
import ctypes
import struct
import sys
import time
from ctypes import wintypes as w

STUB_VA = 0x2430540
STUB = bytes.fromhex("410fb6c6c4e37bf0c0178d8001ed0000")
MANAGER_VA = 0x39956F0
NOTE_VA = 0x3C757F8
CLOCK_VA = 0x38D67E8  # seconds of the day

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k32.OpenProcess.restype = w.HANDLE
k32.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
k32.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
psapi.EnumProcessModulesEx.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), w.DWORD]
psapi.GetModuleBaseNameW.argtypes = [w.HANDLE, w.HMODULE, w.LPWSTR, w.DWORD]


def find_game():
    """(process handle, image base) of the running mlb26.exe, or None."""
    pids = (w.DWORD * 4096)()
    got = w.DWORD()
    psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(got))
    for pid in pids[: got.value // 4]:
        handle = k32.OpenProcess(0x100410, False, pid)  # SYNCHRONIZE | QUERY_INFORMATION | VM_READ
        if not handle:
            continue
        module = w.HMODULE()
        name = ctypes.create_unicode_buffer(260)
        if psapi.EnumProcessModulesEx(handle, ctypes.byref(module), ctypes.sizeof(module), ctypes.byref(got), 3):
            psapi.GetModuleBaseNameW(handle, module, name, 260)
            if name.value.lower() == "mlb26.exe":
                return handle, module.value
        k32.CloseHandle(w.HANDLE(handle))
    return None


def read(handle, address, size):
    data = ctypes.create_string_buffer(size)
    got = ctypes.c_size_t()
    if k32.ReadProcessMemory(handle, address, data, size, ctypes.byref(got)) and got.value == size:
        return data.raw
    return None


def origin_ns(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("origin_ns "):
                    return int(line.split()[1])
    except OSError:
        pass
    return None


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    started = time.perf_counter_ns()
    game = None
    while not game:
        if time.perf_counter_ns() - started > 120e9:
            sys.exit("mlb26.exe did not start")
        game = find_game()
        if not game:
            time.sleep(0.5)
    handle, base = game

    # The relinker puts the ELF's address 0 at the image base or one 64 KiB step above it.
    delta = None
    while delta is None:
        for candidate in (base, base + 0x1000, base + 0x10000):
            if read(handle, candidate + STUB_VA, len(STUB)) == STUB:
                delta = candidate
        if delta is None:
            if k32.WaitForSingleObject(handle, 500) == 0 or time.perf_counter_ns() - started > 180e9:
                sys.exit("the lighting patch is not in this mlb26.exe")

    origin = None
    last = None
    with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as out:
        out.write("t_us,flags,step,first,buffer,asker,hour0,hour1,clock\n")
        out.flush()
        while k32.WaitForSingleObject(handle, 5) != 0:
            pointer = read(handle, delta + MANAGER_VA, 8)
            manager = struct.unpack("<Q", pointer)[0] if pointer else 0
            state = read(handle, manager, 0xBA0) if manager else None
            if not state:
                continue
            note = struct.unpack("<I", read(handle, delta + NOTE_VA, 4) or bytes(4))[0]
            buffer, flags = struct.unpack_from("<II", state, 0xB98)
            now = (flags, struct.unpack_from("<I", state, 0x10)[0], struct.unpack_from("<I", state, 0x288)[0], buffer,
                   (note - delta) & 0xFFFFFFFF if note else 0)
            hours = struct.unpack("<ff", read(handle, manager + 0x101050, 8) or bytes(8))
            clock = struct.unpack("<f", read(handle, delta + CLOCK_VA, 4) or bytes(4))[0]
            if (now, hours, clock) == last:
                continue
            last = (now, hours, clock)
            if origin is None and len(sys.argv) > 2:
                origin = origin_ns(sys.argv[2])
            t = (time.perf_counter_ns() - (origin or started)) // 1000
            out.write("%d,%#x,%d,%d,%d,%#x,%.5f,%.5f,%.5f\n" % ((t,) + now + hours + (clock / 3600,)))
            out.flush()


main()
