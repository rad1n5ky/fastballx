"""Reads or changes the running game's render size through the engine's own switch (docs/port-notes.md, upscalers).

    py -3 -I tools/render_size.py                       the values now
    py -3 -I tools/render_size.py --scale 0.6667        3D scene at 2/3 of the output, the output stays
    py -3 -I tools/render_size.py --samples 0           multisampling (0: none), as the engine stores it

The engine (01.018.000) keeps what the next set of render targets will be in globals and looks at a flag once a frame:
with it set, 0x768750 waits for the GPU and makes the targets again. This writes the values, then the flag. A
development tool; the game must be started by the same user.
"""
import argparse
import ctypes
import struct
from ctypes import wintypes

PE_HEADER = 0x10000   # an ELF address of the unwrapped eboot is that much further into mlb26.exe
LEVEL, SCALE, KIND, FLAG_A = 0x36b00c4, 0x31bf044, 0x31bf05c, 0x31bf048
SAMPLES = (0x31bf04c, 0x31bf050, 0x31bf054, 0x31bf058)
APPLY, MODE, RECORDS, RECORD_SIZE = 0x36b01bc, 0x36925d0, 0x3691990, 0x620
TABLE = 0x2d34270

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
psapi = ctypes.WinDLL('psapi', use_last_error=True)
k32.OpenProcess.restype = wintypes.HANDLE
for f in (k32.ReadProcessMemory, k32.WriteProcessMemory):
    f.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
psapi.GetModuleBaseNameW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD]


class Game:
    def __init__(self, name='mlb26.exe'):
        pids, got = (wintypes.DWORD * 4096)(), wintypes.DWORD()
        psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(got))
        for pid in pids[:got.value // 4]:
            h = k32.OpenProcess(0x0438, False, pid)   # query, read, write, operation
            if not h:
                continue
            module, need, text = ctypes.c_void_p(), wintypes.DWORD(), ctypes.create_unicode_buffer(260)
            if psapi.EnumProcessModulesEx(h, ctypes.byref(module), ctypes.sizeof(module), ctypes.byref(need), 3) and \
                    psapi.GetModuleBaseNameW(h, module, text, 260) and text.value.lower() == name:
                self.h, self.base = h, module.value
                return
            k32.CloseHandle(h)
        raise SystemExit(f'{name} is not running')

    def read(self, va, fmt):
        buf, n = ctypes.create_string_buffer(struct.calcsize(fmt)), ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, self.base + PE_HEADER + va, buf, len(buf), ctypes.byref(n)):
            raise ctypes.WinError(ctypes.get_last_error())
        v = struct.unpack(fmt, buf.raw)
        return v[0] if len(v) == 1 else v

    def write(self, va, fmt, *values):
        data, n = struct.pack(fmt, *values), ctypes.c_size_t()
        if not k32.WriteProcessMemory(self.h, self.base + PE_HEADER + va, data, len(data), ctypes.byref(n)):
            raise ctypes.WinError(ctypes.get_last_error())


def show(g):
    print('table  ', g.read(TABLE, '<18I'))
    print('wanted  level', g.read(LEVEL, '<i'), 'scale', g.read(SCALE, '<f'), 'kind', g.read(KIND, '<B'), 'a',
          g.read(FLAG_A, '<B'), 'samples', [g.read(a, '<i') for a in SAMPLES], 'apply', g.read(APPLY, '<B'))
    print('mode   ', g.read(MODE, '<i'))
    for i in range(2):
        r = RECORDS + i * RECORD_SIZE
        print(f'record {i} level', g.read(r, '<i'), 'scale', g.read(r + 4, '<f'), 'flags', g.read(r + 8, '<4B'), 'kind',
              g.read(r + 0x10, '<i'), 'samples', g.read(r + 0x20, '<4i'), 'scene', g.read(r + 0x88, '<2i'))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--scale', type=float)
    ap.add_argument('--samples', type=int)
    ap.add_argument('--level', type=int)
    a = ap.parse_args()
    g = Game()
    show(g)
    if a.scale is None and a.samples is None and a.level is None:
        return
    if a.scale is not None:
        g.write(SCALE, '<f', a.scale)
    if a.samples is not None:
        for at in SAMPLES:
            g.write(at, '<i', a.samples)
    if a.level is not None:
        g.write(LEVEL, '<i', a.level)
    g.write(APPLY, '<B', 1)
    import time
    time.sleep(1)
    print('after a second:')
    show(g)


if __name__ == '__main__':
    main()
