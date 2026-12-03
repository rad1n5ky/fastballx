"""Name the AnyPS5 library frames of a cdb stack dump.

cdb only sees a library's export names (PS5 NIDs), so a frame reads `libSceAgcDriver!lpmerfPZ1Dw+0xb5f`. This script
turns the export plus offset into an RVA through the library's export table, then names the nearest symbol of the
library's COFF symbol table (demangled), and rewrites the dump with `[function+0xoff]` after each such frame.

usage: symbolize_cdb.py [--libs build/core/libs/libs] [--toolchain toolchain/mingw64/bin] stacks.txt [> named.txt]
"""
import argparse
import bisect
import re
import subprocess
import sys
from pathlib import Path

FRAME = re.compile(r"\b(lib[A-Za-z0-9_]+)!([A-Za-z0-9+\-_]+)\+0x([0-9a-f]+)")


class Library:
    def __init__(self, path, bindir):
        dump = subprocess.run([str(bindir / "objdump.exe"), "-p", str(path)], capture_output=True, text=True,
                              check=True).stdout
        self.base = int(re.search(r"ImageBase\s+([0-9a-f]+)", dump).group(1), 16)
        # objdump -p prints the Export Address Table ("[index] +base[ordinal] RVA Export RVA") and then the name table
        # ("[index] +base[ordinal] hint name"). The name table's number is the hint, not an address: the address is the
        # address table's entry at the same index.
        addresses, names, section = {}, {}, None
        for line in dump.splitlines():
            if line.startswith("Export Address Table --"):
                section = "addresses"
                continue
            if line.startswith("[Ordinal/Name Pointer] Table"):
                section = "names"
                continue
            m = re.match(r"\s*\[\s*(\d+)\]\s+\+base\[\s*\d+\]\s+([0-9a-f]+)\s+(\S+)", line)
            if m and section == "addresses" and m.group(3) == "Export":
                addresses[int(m.group(1))] = int(m.group(2), 16)
            elif m and section == "names":
                names[m.group(3)] = int(m.group(1))
        self.exports = {name: addresses[index] for name, index in names.items() if index in addresses}
        names = subprocess.run([str(bindir / "nm.exe"), "-C", "--defined-only", str(path)], capture_output=True,
                               text=True, check=True).stdout
        symbols = []
        for line in names.splitlines():
            parts = line.split(" ", 2)
            if len(parts) == 3 and parts[1] in "tT":
                symbols.append((int(parts[0], 16) - self.base, parts[2]))
        symbols.sort()
        self.starts = [s[0] for s in symbols]
        self.names = [s[1] for s in symbols]

    def name(self, export, offset):
        if export not in self.exports:
            return None
        rva = self.exports[export] + offset
        i = bisect.bisect_right(self.starts, rva) - 1
        if i < 0:
            return None
        return "%s+%#x" % (self.names[i], rva - self.starts[i])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--libs", default="build/core/libs/libs")
    ap.add_argument("--toolchain", default="toolchain/mingw64/bin")
    ap.add_argument("dump")
    args = ap.parse_args()
    libs, bindir = Path(args.libs), Path(args.toolchain)
    cache = {}
    for line in open(args.dump, encoding="utf-8", errors="replace"):
        line = line.rstrip("\n")
        m = FRAME.search(line)
        if m:
            module = m.group(1).replace("_", "-") if m.group(1).startswith("libwinpthread") else m.group(1)
            if module not in cache:
                path = libs / (module + ".prx")
                cache[module] = Library(path, bindir) if path.exists() else None
            lib = cache[module]
            named = lib.name(m.group(2), int(m.group(3), 16)) if lib else None
            if named:
                line += "   [" + named[:160] + "]"
        print(line)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
