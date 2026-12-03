"""Explain game addresses: containing function, disassembly around the address, strings the function references.

Addresses are ELF virtual addresses of the unwrapped eboot. From a crash report, `mlb26.exe+0xRVA` is ELF va
RVA - 0x10000 (the PE headers take the 64 KiB below the image at 0x400000); a raw rip 0xNNN is va NNN - 0x400000.

usage: explain.py [--elf work/elf/eboot.elf] [--context 12] [--full] <addr|exe+0xRVA> ...
"""
import argparse
import bisect
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sceelf import SceElf
from recon import functions_from_eh

PE_HEADER = 0x10000
IMAGE_BASE = 0x400000


def parse_addr(text):
    m = re.fullmatch(r"(?:mlb26\.exe)?\+?(0x[0-9a-fA-F]+)", text.replace("exe+", "+"))
    if text.startswith(("exe+", "mlb26.exe+")):
        return int(text.split("+")[1], 16) - PE_HEADER
    value = int(text, 16)
    return value - IMAGE_BASE if value >= IMAGE_BASE else value


def read_string(elf, va, limit=160):
    try:
        raw = elf.read_va(va, limit)
    except KeyError:
        return None
    s = raw.split(b"\0")[0]
    if len(s) >= 4 and all(32 <= c < 127 or c in (9, 10) for c in s):
        return s.decode("ascii").replace("\n", "\\n")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default="work/elf/eboot.elf")
    ap.add_argument("--context", type=int, default=12)
    ap.add_argument("--full", action="store_true", help="print the whole function")
    ap.add_argument("addrs", nargs="+")
    args = ap.parse_args()
    import capstone
    elf = SceElf(args.elf)
    funcs, _ = functions_from_eh(elf)
    funcs.sort()
    starts = [f[0] for f in funcs]
    text = next(p for p in elf.phdrs if p["type"] == 1 and p["vaddr"] == 0)
    code = elf.read_off(text["offset"], text["filesz"])
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    for a in args.addrs:
        va = parse_addr(a)
        i = bisect.bisect_right(starts, va) - 1
        if i < 0 or va >= funcs[i][0] + funcs[i][1]:
            print("== %s -> va %#x: not inside a known function" % (a, va))
            continue
        begin, size = funcs[i]
        print("== %s -> va %#x in function %#x (size %#x, +%#x)" % (a, va, begin, size, va - begin))
        insns = list(md.disasm_lite(code[begin:begin + size], begin))
        idx = next((k for k, x in enumerate(insns) if x[0] >= va), len(insns))
        lo, hi = (0, len(insns)) if args.full else (max(0, idx - args.context), min(len(insns), idx + 3))
        strings = []
        for k, (addr, sz, mnem, ops) in enumerate(insns):
            note = ""
            m = re.search(r"\[rip ([+-]) (0x[0-9a-f]+)\]", ops)
            if m:
                target = addr + sz + (int(m.group(2), 16) * (1 if m.group(1) == "+" else -1))
                s = read_string(elf, target)
                note = "  ; %#x" % target + (' "%s"' % s if s else "")
                if s:
                    strings.append((addr, target, s))
            elif mnem == "call" and ops.startswith("0x"):
                note = "  ; call %s" % ops
            if lo <= k < hi:
                mark = "=>" if addr == va or (k == idx and addr != va) else "  "
                print("%s %#09x  %-8s %s%s" % (mark, addr, mnem, ops, note))
        if strings:
            print("  strings referenced by the function:")
            for addr, target, s in strings:
                print("    %#x -> %#x \"%s\"" % (addr, target, s[:140]))


if __name__ == "__main__":
    main()
