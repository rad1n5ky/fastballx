"""Guest memory out of a frame recording (docs/frame-replay.md), as the game had left it before a recorded frame.

    py -3 -I tools/replay_mem.py <recording folder> <address> <bytes> [--frame N] [--as f|x|hex]

Reads memory.bin at the address and lays the bytes over it that changed up to the start of frame N (default: all).
"""
import argparse
import pathlib
import struct


def regions(folder):
    data = (folder / 'state.bin').read_bytes()
    at = 16

    def skip_list(size):
        nonlocal at
        count = struct.unpack_from('<Q', data, at)[0]
        at += 8
        start = at
        at += count * size
        return start, count

    # The first list's element size (Memory::ReplayBlock) is not written down here: take the one that makes the second
    # list a sane list of regions.
    count = struct.unpack_from('<Q', data, at)[0]
    for size in range(16, 129, 8):
        try:
            second = at + 8 + count * size
            n = struct.unpack_from('<Q', data, second)[0]
            if not 0 < n < 100000:
                continue
            out = [struct.unpack_from('<QQQQ', data, second + 8 + i * 32) for i in range(n)]
        except struct.error:
            continue
        if all(r[1] and not r[1] & 0xfff and r[3] in (0, 1) for r in out):
            return out
    raise SystemExit('state.bin was not understood')


class Memory:
    def __init__(self, folder, frame=None):
        self.folder = pathlib.Path(folder)
        self.regions = regions(self.folder)
        self.file = open(self.folder / 'memory.bin', 'rb')
        self.events = (self.folder / 'events.bin').read_bytes()
        self.frame = frame

    def runs(self):
        data, at, frame = self.events, 16, 0
        while at + 40 <= len(data):
            kind, _, _, _, _, size = struct.unpack_from('<IIQQQQ', data, at)
            at += 40
            if kind == 1:
                run, end = at, min(at + size, len(data) - 16)
                while run < end:
                    address, length, _ = struct.unpack_from('<QII', data, run)
                    yield address, length, run + 16
                    run += 16 + ((length + 7) & ~7)
            at += size
            if kind == 3:
                frame += 1
                if self.frame is not None and frame > self.frame:
                    return

    def read(self, address, size):
        out = bytearray(size)
        for vaddr, length, offset, _ in self.regions:
            lo, hi = max(address, vaddr), min(address + size, vaddr + length)
            if lo < hi:
                self.file.seek(offset + lo - vaddr)
                out[lo - address:hi - address] = self.file.read(hi - lo)
        for vaddr, length, at in self.runs():
            lo, hi = max(address, vaddr), min(address + size, vaddr + length)
            if lo < hi:
                out[lo - address:hi - address] = self.events[at + lo - vaddr:at + hi - vaddr]
        return bytes(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('recording')
    ap.add_argument('address', type=lambda s: int(s, 16))
    ap.add_argument('bytes', type=lambda s: int(s, 0))
    ap.add_argument('--frame', type=int)
    ap.add_argument('--as', dest='form', default='f', choices=['f', 'x', 'hex'])
    a = ap.parse_args()
    data = Memory(a.recording, a.frame).read(a.address, a.bytes)
    if a.form == 'hex':
        print(data.hex())
        return
    for i in range(0, len(data) - 15, 16):
        words = struct.unpack_from('<4f' if a.form == 'f' else '<4I', data, i)
        print(f'{i:6} ', ' '.join(f'{w:14.6g}' if a.form == 'f' else f'{w:08x}' for w in words))


if __name__ == '__main__':
    main()
