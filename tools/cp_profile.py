"""Summarize KYTY_CP_SAMPLER stack files: inclusive and self samples per function.

Usage: py -3 -I tools/cp_profile.py <dll> <cp-sample files...> [--top N] [--focus NAME]

<dll> is the kyty_gpu.dll the samples were taken with (its .pdb next to it). Frames of that module
are named with llvm-symbolizer (--relative-address); other modules stay as module+offset.
Inclusive: samples whose stack contains the function (counted once per stack). Self: samples whose
leaf is the function. --focus NAME: also list the self time under every function whose name contains
NAME (what the function's samples were doing at the leaf), and its direct callees. --raw-leaves keeps the
module+offset of up to 4 frames below the first kyty frame in those leaves (a system call versus a lock wait).
--inline: inlined functions count as frames of their own and the hottest leaf source lines are listed
(--lines N); needs a DLL with line tables (the census variant, tools/build_kyty_variant.cmd census).
Note: a thread inside a long system call is sampled once per call (it is suspended on return), so a timer
(CpGaps) is the better measure of time in VirtualProtect or vkQueueSubmit.
"""

import argparse
import collections
import os
import pathlib
import subprocess
import sys

LLVM = pathlib.Path(os.environ.get("FBX_LLVM") or r"C:\Program Files\LLVM") / "bin" / "llvm-symbolizer.exe"


def read_samples(files):
    stacks = collections.Counter()
    total = 0
    for name in files:
        for line in pathlib.Path(name).read_text(encoding="utf-8", errors="replace").splitlines():
            if not line or line.startswith("#"):
                continue
            count, _, stack = line.partition(" ")
            frames = tuple(stack.split(";"))
            stacks[frames] += int(count)
            total += int(count)
    return stacks, total


def short_name(function):
    # Drop the argument list: "ns::Class::Method(args)" -> "ns::Class::Method".
    if function.endswith(")") and "(" in function:
        depth = 0
        for i in range(len(function) - 1, -1, -1):
            depth += {")": 1, "(": -1}.get(function[i], 0)
            if depth == 0:
                return function[:i]
    return function


def symbolize(dll, offsets, inline=False):
    """offset -> list of (function, file:line), innermost first (one entry without inline)."""
    names = {}
    if not offsets:
        return names
    ordered = sorted(offsets)
    text = "\n".join(hex(o) for o in ordered) + "\n"
    # One block per address: "<function>\n<file:line:col>\n" per (inlined) frame, then a blank line
    # (no --functions=short: on PDBs it drops the function line).
    flag = "--inlining" if inline else "--no-inlines"
    out = subprocess.run([str(LLVM), "--relative-address", flag, f"--obj={dll}"], input=text,
                         capture_output=True, text=True, check=True).stdout
    blocks = [b for b in out.replace("\r\n", "\n").split("\n\n") if b.strip()]
    if len(blocks) != len(ordered):
        sys.exit(f"llvm-symbolizer returned {len(blocks)} blocks for {len(ordered)} addresses")
    for offset, block in zip(ordered, blocks):
        lines = block.strip().splitlines()
        frames = []
        for i in range(0, len(lines) - 1, 2):
            function = short_name(lines[i])
            location = lines[i + 1].rsplit("\\", 1)[-1].rsplit(":", 1)[0]  # file:line
            frames.append((function if function != "??" else f"kyty_gpu+{offset:#x}", location))
        names[offset] = frames or [(f"kyty_gpu+{offset:#x}", "?")]
    return names


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dll")
    parser.add_argument("files", nargs="+")
    parser.add_argument("--top", type=int, default=40)
    parser.add_argument("--focus", action="append", default=[])
    # Keep module+offset for the frames below the first kyty frame in --focus leaves, e.g. to tell
    # a VirtualProtect system call (ntdll+NtProtectVirtualMemory) from a lock wait.
    parser.add_argument("--raw-leaves", action="store_true")
    # --inline: inlined functions are frames of their own (needs line tables: the census build), and
    # the leaf source lines are listed (--lines N).
    parser.add_argument("--inline", action="store_true")
    parser.add_argument("--lines", type=int, default=40)
    args = parser.parse_args()

    stacks, total = read_samples(args.files)
    offsets = set()
    for frames in stacks:
        for frame in frames:
            module, _, offset = frame.partition("+")
            if module.lower() == "kyty_gpu.dll" and offset:
                offsets.add(int(offset, 16))
    names = symbolize(args.dll, offsets, args.inline)

    def names_of(frame):
        module, _, offset = frame.partition("+")
        if module.lower() == "kyty_gpu.dll" and offset:
            return [function for function, _ in names[int(offset, 16)]]
        return [module]

    def leaf_line(frame):
        module, _, offset = frame.partition("+")
        if module.lower() == "kyty_gpu.dll" and offset:
            function, location = names[int(offset, 16)][0]
            return f"{location}  {function}"
        return module

    inclusive = collections.Counter()
    self_time = collections.Counter()
    leaf_lines = collections.Counter()
    named = []
    for frames, count in stacks.items():
        chain = [name for f in frames for name in names_of(f)]
        leaf_lines[leaf_line(frames[0])] += count
        if args.raw_leaves:
            first_kyty = next((i for i, f in enumerate(frames) if f.lower().startswith("kyty_gpu.dll")),
                              len(frames))
            leaf = ";".join(frames[:min(first_kyty, 4)]) if first_kyty else chain[0]
            if first_kyty and first_kyty < len(frames):
                # Name the kyty functions that made the call (first four).
                leaf += " <- " + " <- ".join(chain[first_kyty:first_kyty + 4])
            named.append(([leaf] + chain[1:], count))
        else:
            named.append((chain, count))
        self_time[chain[0]] += count
        for function in set(chain):
            inclusive[function] += count

    print(f"{total} samples in {len(args.files)} files")
    print(f"\n== inclusive (top {args.top})")
    for function, count in inclusive.most_common(args.top):
        print(f"{count:7d} {100.0 * count / total:6.2f}%  {function}")
    print(f"\n== self (top {args.top})")
    for function, count in self_time.most_common(args.top):
        print(f"{count:7d} {100.0 * count / total:6.2f}%  {function}")
    if args.inline:
        print(f"\n== leaf lines (top {args.lines})")
        for line, count in leaf_lines.most_common(args.lines):
            print(f"{count:7d} {100.0 * count / total:6.2f}%  {line}")

    for focus in args.focus:
        leaves = collections.Counter()
        callees = collections.Counter()
        hits = 0
        for chain, count in named:
            index = next((i for i, f in enumerate(chain) if focus in f), None)
            if index is None:
                continue
            hits += count
            leaves[chain[0]] += count
            callees[chain[index - 1] if index > 0 else "(self)"] += count
        print(f"\n== focus '{focus}': {hits} samples ({100.0 * hits / max(total, 1):.2f}%)")
        print("-- direct callees")
        for function, count in callees.most_common(20):
            print(f"{count:7d} {100.0 * count / max(hits, 1):6.2f}%  {function}")
        print("-- leaves")
        for function, count in leaves.most_common(20):
            print(f"{count:7d} {100.0 * count / max(hits, 1):6.2f}%  {function}")


if __name__ == "__main__":
    sys.exit(main())
