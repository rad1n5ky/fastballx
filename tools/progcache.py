"""Reads Kyty's persistent program cache (run-hybrid/_PipelineCache/<title>.programs.bin) and extracts one guest
shader: its original GPU code (from the source record's key) and every translated SPIR-V permutation of it.

Format: refs/kyty-int21/src/graphics/host_gpu/renderer/pipeline/programDiskCache.{h,cpp} (FileMagic KYPROGC1,
format 1). Output is derived from the game's shaders: write it under work/ only, never commit it.

usage: progcache.py [--cache PATH] list
       progcache.py [--cache PATH] extract HASH OUTDIR
"""
import argparse
import struct
import sys
from pathlib import Path

FILE_MAGIC = b"KYPROGC1"
RECORD_MAGIC = 0x4352504B
SOURCE, PERMUTATION = 1, 2
HEADER = 24


class Cursor:
    def __init__(self, data, pos=0):
        self.data, self.pos = data, pos

    def get(self, fmt):
        size = struct.calcsize(fmt)
        value = struct.unpack_from("<" + fmt, self.data, self.pos)[0]
        self.pos += size
        return value

    def take(self, size):
        value = self.data[self.pos:self.pos + size]
        if len(value) != size:
            raise ValueError("truncated")
        self.pos += size
        return value

    def sized(self):
        return self.take(self.get("I"))

    def sized_words(self):
        return self.take(self.get("I") * 4)


def parse_key(key):
    c = Cursor(key)
    layout = c.get("I")
    if layout != 1:
        return None
    k = {"stage": c.get("I"), "hash": c.get("Q"), "user_data_count": c.get("I"), "code_size": c.get("I")}
    k["static_state"] = c.sized_words()
    k["wave_size"] = c.get("I")
    k["user_data_base"] = c.get("I")
    k["plain_mip_stats_variant"] = c.get("B")
    k["code"] = c.sized_words()
    k["back_code"] = c.sized_words()
    return k


def records(path):
    data = Path(path).read_bytes()
    c = Cursor(data)
    if c.take(8) != FILE_MAGIC:
        raise SystemExit("not a Kyty program cache")
    c.get("I")  # format
    c.get("I")  # reserved
    c.take(c.get("Q"))  # identity
    c.get("Q")  # header checksum
    while c.pos + HEADER <= len(data):
        start = c.pos
        magic, kind, size, _checksum = struct.unpack_from("<IIQQ", data, start)
        if magic != RECORD_MAGIC or start + HEADER + size > len(data):
            break
        p = Cursor(data[start + HEADER:start + HEADER + size])
        digest = p.take(16)
        if kind == SOURCE:
            key = p.sized()
            skip = p.get("B")
            plan = p.sized()
            yield {"kind": SOURCE, "digest": digest, "key": parse_key(key), "skip": skip, "plan": plan}
        elif kind == PERMUTATION:
            cursor = p.get("I")
            spec = p.sized()
            info = p.sized()
            spirv = p.sized_words()
            plain = p.sized_words()
            yield {"kind": PERMUTATION, "digest": digest, "cursor": cursor, "spec": spec, "info": info,
                   "spirv": spirv, "spirv_plain": plain}
        c.pos = start + HEADER + size


def spirv_instructions(spirv):
    words = struct.unpack("<%dI" % (len(spirv) // 4), spirv)
    i, count = 5, 0
    while i < len(words) and words[i] >> 16:
        count += 1
        i += words[i] >> 16
    return count


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="run-hybrid/_PipelineCache/PPSA30630.programs.bin")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    # find-lines N [N ...]: programs whose SPIR-V has about N instructions (a GPU Trace's SPIR-V line
    # count is the instruction count plus a few header lines), to name a trace's shaders.
    fl = sub.add_parser("find-lines")
    fl.add_argument("lines", type=int, nargs="+")
    ex = sub.add_parser("extract")
    ex.add_argument("hash")
    ex.add_argument("outdir")
    args = ap.parse_args()

    recs = list(records(args.cache))
    sources = [r for r in recs if r["kind"] == SOURCE and r["key"]]
    if args.cmd == "list":
        perms = {}
        for r in recs:
            if r["kind"] == PERMUTATION:
                perms.setdefault(r["digest"], []).append(len(r["spirv"]) // 4)
        for s in sources:
            k = s["key"]
            words = perms.get(s["digest"], [])
            print(f"{k['hash']:016x} stage {k['stage']} code {len(k['code']) // 4} words, "
                  f"{len(words)} permutations, SPIR-V words {words}")
        return
    if args.cmd == "find-lines":
        names = {s["digest"]: s["key"] for s in sources}
        for r in recs:
            if r["kind"] != PERMUTATION or r["digest"] not in names:
                continue
            count = spirv_instructions(r["spirv"])
            for want in args.lines:
                if abs(count - want) <= 12:
                    k = names[r["digest"]]
                    print(f"{want} lines: {k['hash']:016x} stage {k['stage']} cursor {r['cursor']}, "
                          f"{count} instructions, {len(r['spirv']) // 4} words")
        return
    want = int(args.hash, 16)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    found = [s for s in sources if s["key"]["hash"] == want]
    if not found:
        raise SystemExit(f"{want:016x} not in the cache")
    for i, s in enumerate(found):
        k = s["key"]
        (out / f"{want:016x}_src{i}.code.bin").write_bytes(k["code"])
        if k["back_code"]:
            (out / f"{want:016x}_src{i}.back.bin").write_bytes(k["back_code"])
        (out / f"{want:016x}_src{i}.plan.bin").write_bytes(s["plan"])
        print(f"source {i}: stage {k['stage']} wave {k['wave_size']} user data {k['user_data_count']} "
              f"base {k['user_data_base']} code {len(k['code']) // 4} words, static state "
              f"{len(k['static_state']) // 4} words, skip {s['skip']}")
        n = 0
        for r in recs:
            if r["kind"] == PERMUTATION and r["digest"] == s["digest"]:
                (out / f"{want:016x}_src{i}_perm{n}.spv").write_bytes(r["spirv"])
                if r["spirv_plain"]:
                    (out / f"{want:016x}_src{i}_perm{n}.plain.spv").write_bytes(r["spirv_plain"])
                print(f"  permutation {n}: cursor {r['cursor']}, SPIR-V {len(r['spirv']) // 4} words, "
                      f"plain {len(r['spirv_plain']) // 4} words")
                n += 1


if __name__ == "__main__":
    main()
