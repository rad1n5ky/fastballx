import argparse
import base64
import hashlib
import json
import re
import struct
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sceelf import SceElf

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+-"
SUFFIX = bytes.fromhex("518d64a635ded8c1e6b039b1c3e55230")
DT_STRTAB, DT_SYMTAB, DT_STRSZ = 5, 6, 10
DT_SCE_SYMTABSZ = 0x6100003F
DT_SCE_MODULE_INFO = 0x61000043
DT_SCE_NEEDED_MODULE = 0x61000045
DT_SCE_IMPORT_LIB = 0x61000049
DT_SCE_EXPORT_LIB = 0x61000047


def nid_of(name):
    digest = hashlib.sha1(name.encode() + SUFFIX).digest()
    return base64.b64encode(digest[:8][::-1], altchars=b"+-").decode().rstrip("=")


def decode_id(text):
    value = 0
    for ch in text:
        value = value * 64 + ALPHABET.index(ch)
    return value


def cstr(blob, off):
    end = blob.index(b"\0", off)
    return blob[off:end].decode("ascii", "replace")


def module_imports(path):
    elf = SceElf(path)
    tags = elf.dynamic()
    get = lambda t: [v for k, v in tags if k == t]
    strtab = elf.read_va(get(DT_STRTAB)[0], get(DT_STRSZ)[0])
    symsz = get(DT_SCE_SYMTABSZ)[0]
    symtab = elf.read_va(get(DT_SYMTAB)[0], symsz)
    libs = {}
    for v in get(DT_SCE_IMPORT_LIB):
        libs[(v >> 48) & 0xFFFF] = cstr(strtab, v & 0xFFFFFFFF)
    exported = {}
    for v in get(DT_SCE_EXPORT_LIB):
        exported[(v >> 48) & 0xFFFF] = cstr(strtab, v & 0xFFFFFFFF)
    imports = defaultdict(set)
    for i in range(0, symsz, 0x18):
        st_name, st_info, st_other, st_shndx, st_value, st_size = struct.unpack_from("<IBBHQQ", symtab, i)
        if st_name == 0 or st_shndx != 0:
            continue
        name = cstr(strtab, st_name)
        parts = name.split("#")
        if len(parts) != 3:
            continue
        lib_id = decode_id(parts[1])
        imports[libs.get(lib_id, "?lib%d" % lib_id)].add(parts[0])
    return imports, set(exported.values())


DEF = re.compile(r"\bAPS5_VABI\s+(\w+)\s*\(")
ALIAS = re.compile(r'APS5_EXPORT\(\s*"([A-Za-z0-9+\-]{11})"\s*,\s*(\w+)\s*\)')


def body_after(text, pos):
    start = text.find("{", pos)
    semi = text.find(";", pos)
    if start < 0 or (0 <= semi < start):
        return None
    depth = 0
    for i in range(start, len(text)):
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:i]
    return None


def classify(body):
    stripped = body.strip()
    if stripped.startswith("NotImplemented"):
        return "stub"
    if "NotImplemented" in body:
        return "partial"
    return "implemented"


def anyps5_status(prx_root):
    status = {}
    for lib_dir in sorted(Path(prx_root).iterdir()):
        if not lib_dir.is_dir():
            continue
        by_name = {}
        aliases = []
        for src in lib_dir.rglob("*"):
            if src.suffix not in (".cpp", ".cc", ".hpp", ".h", ".inl"):
                continue
            text = src.read_text(encoding="utf-8", errors="replace")
            for m in DEF.finditer(text):
                body = body_after(text, m.end())
                if body is None:
                    continue
                name = re.sub(r"_nid_disambig[0-9]+$", "", m.group(1))
                name = name[:-len("_nid_postfix")] if name.endswith("_nid_postfix") else name
                by_name[m.group(1)] = (name, classify(body))
            aliases += ALIAS.findall(text)
        nids = {}
        for raw, (name, state) in by_name.items():
            nids[nid_of(name)] = (name, state)
        for nid, func in aliases:
            if func in by_name:
                nids[nid] = (by_name[func][0], by_name[func][1])
        status[lib_dir.name] = nids
    return status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anyps5", required=True)
    ap.add_argument("--json")
    ap.add_argument("modules", nargs="+")
    args = ap.parse_args()
    bundled = set()
    wanted = defaultdict(set)
    for path in args.modules:
        imports, exports = module_imports(path)
        bundled |= exports
        for lib, nids in imports.items():
            wanted[lib] |= nids
        print("%s: %d libraries, %d imports, exports %s" % (
            Path(path).name, len(imports), sum(len(v) for v in imports.values()), sorted(exports)))
    status = anyps5_status(Path(args.anyps5) / "core" / "libs" / "prx")
    flat = {}
    for lib, nids in status.items():
        for nid, v in nids.items():
            flat.setdefault(nid, (lib,) + v)
    rows = []
    totals = defaultdict(int)
    report = {}
    for lib in sorted(wanted):
        if lib in bundled:
            continue
        counts = defaultdict(int)
        detail = []
        for nid in sorted(wanted[lib]):
            hit = status.get(lib, {}).get(nid) or (flat.get(nid)[1:] if nid in flat else None)
            state = hit[1] if hit else "missing"
            counts[state] += 1
            totals[state] += 1
            detail.append({"nid": nid, "name": hit[0] if hit else None, "state": state})
        report[lib] = detail
        rows.append((lib, len(wanted[lib]), counts["implemented"], counts["partial"], counts["stub"], counts["missing"]))
    print()
    print("%-34s %6s %6s %6s %6s %6s" % ("library", "used", "impl", "part", "stub", "miss"))
    for r in sorted(rows, key=lambda r: -(r[4] + r[5])):
        print("%-34s %6d %6d %6d %6d %6d" % r)
    print("%-34s %6d %6d %6d %6d %6d" % ("TOTAL", sum(totals.values()), totals["implemented"], totals["partial"],
                                         totals["stub"], totals["missing"]))
    print("bundled by the game itself (not counted):", sorted(bundled))
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
