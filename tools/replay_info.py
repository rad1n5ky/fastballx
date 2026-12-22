"""Lists what a frame recording holds (docs/frame-replay.md): py -3 -I tools/replay_info.py <recording folder>"""
import collections
import pathlib
import struct
import sys

KINDS = {1: "delta", 2: "submit", 3: "frame end", 4: "cpu flip", 5: "shader"}


def main():
    data = (pathlib.Path(sys.argv[1]) / "events.bin").read_bytes()
    at, frame, line = 16, 0, collections.Counter()
    pages_by_block = collections.Counter()
    while at + 40 <= len(data):
        kind, queue, a, b, c, size = struct.unpack_from("<IIQQQQ", data, at)
        at += 40
        line[KINDS.get(kind, f"kind {kind}?")] += 1
        if kind == 2 and queue:
            line["compute submit"] += 1
        if kind == 2:
            line["dwords"] += b
        if kind == 1:
            line["not idle"] += queue == 0
            end = min(at + size, len(data) - 16)
            run = at
            while run < end:
                address, length, flags = struct.unpack_from("<QII", data, run)
                line["runs"] += 1
                line["run bytes"] += length
                line["bytes by Kyty"] += length if flags & 1 else 0
                pages_by_block[address >> 28] += length
                run += 16 + ((length + 7) & ~7)
        at += size
        if kind == 3:
            print(f"frame {frame}: " + ", ".join(f"{name} {count}" for name, count in sorted(line.items())))
            frame, line = frame + 1, collections.Counter()
    print(f"after the last frame end: {dict(line)}")
    print("changed MiB by 256 MiB block of address: " +
          ", ".join(f"{block << 28:#x} {size / (1 << 20):.1f}" for block, size in pages_by_block.most_common(12)))


if __name__ == "__main__":
    main()
