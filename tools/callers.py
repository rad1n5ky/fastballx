"""Keep only real return addresses: an address is kept when the instruction ending right before it is a call.
Prints, for each, the calling function, the call instruction and the strings the function references.

usage: callers.py [--elf work/elf/eboot.elf] exe+0xRVA ...   (exe+RVA = ELF va + 0x10000, as in crash reports)
"""
import argparse
import bisect
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sceelf import SceElf
from recon import functions_from_eh
from explain import parse_addr, read_string


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default="work/elf/eboot.elf")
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
        if not 0 < va < len(code):
            continue
        call = None
        for length in (5, 6, 2, 3, 7):
            insns = list(md.disasm_lite(code[va - length:va], va - length))
            if len(insns) == 1 and insns[0][2] == "call" and insns[0][0] + insns[0][1] == va:
                call = insns[0]
                break
        if call is None:
            continue
        i = bisect.bisect_right(starts, va) - 1
        begin = funcs[i][0] if i >= 0 else 0
        strings = []
        for addr, size, mnem, ops in md.disasm_lite(code[begin:begin + funcs[i][1]], begin):
            m = re.search(r"\[rip ([+-]) (0x[0-9a-f]+)\]", ops)
            if m:
                s = read_string(elf, addr + size + int(m.group(2), 16) * (1 if m.group(1) == "+" else -1))
                if s and s not in strings:
                    strings.append(s)
        print("%-14s fn %#09x  %s %s   %s" % (a, begin, call[2], call[3], " | ".join(x[:60] for x in strings[:4])))


if __name__ == "__main__":
    main()
