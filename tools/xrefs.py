"""Direct calls and jumps to game functions: every `call rel32` / `jmp rel32` in the eboot's code whose target is one
of the given addresses, with the calling function and the instructions before the call (argument setup).

Addresses are ELF virtual addresses of the unwrapped eboot (as in patches/*.toml), not exe+RVA.

usage: xrefs.py [--elf work/elf/eboot.elf] [--before 6] 0xADDR ...
"""
import argparse
import bisect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sceelf import SceElf
from recon import functions_from_eh


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default="work/elf/eboot.elf")
    ap.add_argument("--before", type=int, default=6, help="instructions shown before each call")
    ap.add_argument("addrs", nargs="+")
    args = ap.parse_args()
    import capstone
    targets = {int(a, 16) for a in args.addrs}
    elf = SceElf(args.elf)
    funcs, _ = functions_from_eh(elf)
    funcs.sort()
    starts = [f[0] for f in funcs]
    text = next(p for p in elf.phdrs if p["type"] == 1 and p["vaddr"] == 0)
    code = elf.read_off(text["offset"], text["filesz"])
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)

    hits = []
    for opcode in (0xE8, 0xE9):
        pos = code.find(bytes([opcode]))
        while pos != -1:
            if pos + 5 <= len(code):
                target = pos + 5 + int.from_bytes(code[pos + 1:pos + 5], "little", signed=True)
                if target in targets:
                    hits.append(pos)
            pos = code.find(bytes([opcode]), pos + 1)

    for site in sorted(hits):
        index = bisect.bisect_right(starts, site) - 1
        if index < 0:
            continue
        start, size = funcs[index][0], funcs[index][1]
        if not start <= site < start + size:
            continue
        # Decode the function from its start so the call is an instruction boundary, not bytes inside another one.
        insns = list(md.disasm(code[start:start + size], start))
        at = next((i for i, insn in enumerate(insns) if insn.address == site), None)
        if at is None:
            continue
        print(f"== {site:#x} in function {start:#x} (+{site - start:#x})")
        for insn in insns[max(0, at - args.before):at + 1]:
            print(f"   {insn.address:#x}  {insn.mnemonic:8} {insn.op_str}")


if __name__ == "__main__":
    main()
