import argparse
import json
import re
import struct
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sceelf import SceElf
from import_coverage import (DT_SCE_EXPORT_LIB, DT_SCE_IMPORT_LIB, DT_SCE_MODULE_INFO, DT_SCE_NEEDED_MODULE,
                             DT_STRSZ, DT_STRTAB, anyps5_status, cstr, module_imports)

DT_RELA, DT_RELASZ, DT_JMPREL, DT_PLTRELSZ = 7, 8, 0x17, 2
PT_GNU_EH_FRAME, PT_TLS, PT_PROCPARAM = 0x6474E550, 7, 0x61000001
RELOC_NAMES = {1: "R_X86_64_64", 6: "GLOB_DAT", 7: "JUMP_SLOT", 8: "RELATIVE", 16: "DTPMOD64", 17: "DTPOFF64",
               18: "TPOFF64"}
AMD_ONLY = {"extrq", "insertq", "movntss", "movntsd", "clzero", "monitorx", "mwaitx", "rdpru"}
WATCH = {"syscall", "int", "int3", "cpuid", "rdtsc", "rdtscp", "xgetbv", "rdrand", "rdseed", "rdpid", "ud2",
         "clflush", "clflushopt", "clwb", "pause", "xsave", "xsaveopt", "xrstor", "vzeroupper", "lzcnt", "tzcnt",
         "movbe", "pdep", "pext", "andn", "bextr", "bzhi", "shlx", "shrx", "sarx", "rorx", "mulx", "vpgatherdd",
         "vgatherdps", "vfmadd231ps", "vcvtph2ps", "vcvtps2ph", "crc32", "popcnt", "aesenc", "sha1rnds4",
         "sha256rnds2", "pclmulqdq"}
KEYWORDS = ["printf", "assert", "error", "warning", "wad", "bink", "havok", "wwise", "fmod", "scaleform", "psn",
            "http", "https://", "trophy", "savedata", "ampr", "playgo", "jobmanager", "agc", "fxbps5", "shader",
            "stadium", "uniform", "rtts", "franchise", "diamond", "dynasty", "online", "server", "patch", "debug",
            "mlbps3", "jenkins", "\\src\\", "/src/", ".cpp", "lua", "xml", "json", "dlss", "fsr"]


def read_enc(blob, pos, enc, base_pos, data_base):
    fmt = enc & 0x0F
    app = enc & 0x70
    if fmt == 0x0B:
        value = struct.unpack_from("<i", blob, pos)[0]; size = 4
    elif fmt == 0x03:
        value = struct.unpack_from("<I", blob, pos)[0]; size = 4
    elif fmt == 0x0C:
        value = struct.unpack_from("<q", blob, pos)[0]; size = 8
    elif fmt in (0x04, 0x00):
        value = struct.unpack_from("<Q", blob, pos)[0]; size = 8
    else:
        raise ValueError("pointer encoding %#x" % enc)
    if app == 0x10:
        value += base_pos
    elif app == 0x30:
        value += data_base
    return value, size


def uleb(blob, pos):
    result = shift = 0
    while True:
        b = blob[pos]; pos += 1
        result |= (b & 0x7F) << shift; shift += 7
        if not b & 0x80:
            return result, pos


def functions_from_eh(elf):
    hdr = next(p for p in elf.phdrs if p["type"] == PT_GNU_EH_FRAME)
    va = hdr["vaddr"]
    blob = elf.read_va(va, hdr["filesz"])
    version, ptr_enc, count_enc, table_enc = blob[0:4]
    eh_frame, n = read_enc(blob, 4, ptr_enc, va + 4, va)
    count, m = read_enc(blob, 4 + n, count_enc, va + 4 + n, va)
    pos = 4 + n + m
    fde_addrs = []
    for _ in range(count):
        loc, s1 = read_enc(blob, pos, table_enc, va + pos, va)
        fde, s2 = read_enc(blob, pos + s1, table_enc, va + pos + s1, va)
        fde_addrs.append((loc, fde))
        pos += s1 + s2
    cie_cache = {}
    funcs = []
    for loc, fde in fde_addrs:
        head = elf.read_va(fde, 8)
        length, cie_off = struct.unpack("<II", head)
        cie_va = fde + 4 - cie_off
        if cie_va not in cie_cache:
            craw = elf.read_va(cie_va, 4)
            clen = struct.unpack("<I", craw)[0]
            cie = elf.read_va(cie_va, clen + 4)
            p = 9
            end = cie.index(b"\0", p)
            aug = cie[p:end].decode()
            p = end + 1
            _, p = uleb(cie, p)
            while cie[p] & 0x80:
                p += 1
            p += 1
            _, p = uleb(cie, p)
            enc = 0
            if aug.startswith("z"):
                _, p = uleb(cie, p)
                for ch in aug[1:]:
                    if ch == "R":
                        enc = cie[p]; p += 1
                    elif ch == "P":
                        penc = cie[p]; p += 1
                        _, sz = read_enc(cie, p, penc, 0, 0); p += sz
                    elif ch == "L":
                        p += 1
            cie_cache[cie_va] = enc
        enc = cie_cache[cie_va]
        body = elf.read_va(fde + 8, 16)
        begin, sz = read_enc(body, 0, enc, fde + 8, 0)
        rng, _ = read_enc(body, sz, enc & 0x0F, 0, 0)
        funcs.append((begin, rng))
    return funcs, count


def scan_code(elf, funcs):
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    text = next(p for p in elf.phdrs if p["type"] == 1 and p["vaddr"] == 0)
    code = elf.read_off(text["offset"], text["filesz"])
    mnemonics = Counter()
    sites = defaultdict(list)
    fs_uses = 0
    total = 0
    decoded_bytes = 0
    for begin, size in funcs:
        if begin + size > len(code):
            continue
        chunk = code[begin:begin + size]
        last_end = begin
        for addr, isz, mnem, ops in md.disasm_lite(chunk, begin):
            total += 1
            last_end = addr + isz
            if mnem in WATCH or mnem in AMD_ONLY:
                mnemonics[mnem] += 1
                if (mnem in AMD_ONLY or mnem in ("syscall", "int", "cpuid", "xgetbv")) and len(sites[mnem]) < 200:
                    sites[mnem].append(addr)
            if "fs:" in ops:
                fs_uses += 1
            elif mnem.startswith("v"):
                mnemonics["(any VEX/AVX)"] += 1
                if "ymm" in ops:
                    mnemonics["(256-bit ymm)"] += 1
        decoded_bytes += last_end - begin
    return {"instructions": total, "decoded_bytes": decoded_bytes, "text_bytes": len(code),
            "counts": dict(mnemonics.most_common()), "fs_segment_uses": fs_uses,
            "sites": {k: ["%#x" % a for a in v] for k, v in sites.items()}}


def relocations(elf, tags):
    get = lambda t: [v for k, v in tags if k == t]
    out = Counter()
    for base_tag, size_tag in ((DT_RELA, DT_RELASZ), (DT_JMPREL, DT_PLTRELSZ)):
        if not get(base_tag):
            continue
        raw = elf.read_va(get(base_tag)[0], get(size_tag)[0])
        for i in range(0, len(raw), 24):
            _, info, _ = struct.unpack_from("<QQq", raw, i)
            out[RELOC_NAMES.get(info & 0xFFFFFFFF, "type%d" % (info & 0xFFFFFFFF))] += 1
    return dict(out.most_common())


def module_tables(elf, tags):
    get = lambda t: [v for k, v in tags if k == t]
    strtab = elf.read_va(get(DT_STRTAB)[0], get(DT_STRSZ)[0])
    def entries(tag):
        res = []
        for v in get(tag):
            res.append({"name": cstr(strtab, v & 0xFFFFFFFF), "id": (v >> 48) & 0xFFFF,
                        "version": "%d.%d" % ((v >> 40) & 0xFF, (v >> 32) & 0xFF)})
        return res
    return {"module": entries(DT_SCE_MODULE_INFO), "needed_modules": entries(DT_SCE_NEEDED_MODULE),
            "import_libraries": entries(DT_SCE_IMPORT_LIB), "export_libraries": entries(DT_SCE_EXPORT_LIB)}


def strings_report(elf, out_path):
    found = []
    for p in elf.phdrs:
        if p["type"] != 1 or p["vaddr"] == 0 or not p["filesz"]:
            continue
        blob = elf.read_off(p["offset"], p["filesz"])
        for m in re.finditer(rb"[\x20-\x7e]{6,}", blob):
            found.append((p["vaddr"] + m.start(), m.group().decode("ascii")))
    hits = Counter()
    for _, s in found:
        low = s.lower()
        for k in KEYWORDS:
            if k in low:
                hits[k] += 1
    with open(out_path, "w", encoding="utf-8") as f:
        for va, s in found:
            f.write("%#x\t%s\n" % (va, s))
    return {"count": len(found), "keyword_hits": dict(hits.most_common())}


def procparam(elf):
    p = next((p for p in elf.phdrs if p["type"] == PT_PROCPARAM), None)
    if not p:
        return None
    raw = elf.read_va(p["vaddr"], p["filesz"])
    words = [struct.unpack_from("<Q", raw, i)[0] for i in range(0, len(raw), 8)]
    size, magic, entries = struct.unpack_from("<I4sI", raw, 0)
    res = {"va": "%#x" % p["vaddr"], "size": size, "magic": magic.decode("ascii", "replace"),
           "qwords": ["%#x" % w for w in words], "pointed_strings": {}}
    for w in words[2:]:
        try:
            s = elf.read_va(w, 64).split(b"\0")[0]
            if 3 <= len(s) and all(32 <= c < 127 for c in s):
                res["pointed_strings"]["%#x" % w] = s.decode()
        except KeyError:
            pass
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anyps5", required=True)
    ap.add_argument("--nid-db", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("modules", nargs="+")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    names = {}
    for line in Path(args.nid_db).read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split(" ", 1)
        if len(parts) == 2:
            names[parts[0]] = parts[1]
    status = anyps5_status(Path(args.anyps5) / "core" / "libs" / "prx")
    flat = {}
    for lib, nids in status.items():
        for nid, v in nids.items():
            flat.setdefault(nid, v)
    report = {}
    for path in args.modules:
        t0 = time.time()
        elf = SceElf(path)
        tags = elf.dynamic()
        name = Path(path).name
        imports, exports = module_imports(path)
        imp = {}
        for lib, nids in sorted(imports.items()):
            rows = []
            for nid in sorted(nids):
                hit = status.get(lib, {}).get(nid) or flat.get(nid)
                rows.append({"nid": nid, "name": names.get(nid) or (hit[0] if hit else None),
                             "anyps5": hit[1] if hit else "missing"})
            imp[lib] = rows
        funcs, fde_count = functions_from_eh(elf)
        tls = next((p for p in elf.phdrs if p["type"] == PT_TLS), None)
        entry = {
            "e_type": "%#x" % elf.e_type, "entry": "%#x" % elf.e_entry,
            "program_headers": [{k: (("%#x" % v) if isinstance(v, int) and k != "index" else v)
                                 for k, v in p.items()} for p in elf.phdrs],
            "tls": {"filesz": tls["filesz"], "memsz": tls["memsz"], "align": tls["align"]} if tls else None,
            "procparam": procparam(elf),
            "modules": module_tables(elf, tags),
            "imports": imp,
            "relocations": relocations(elf, tags),
            "eh_frame_functions": fde_count,
            "code": scan_code(elf, funcs),
            "strings": strings_report(elf, out / (name + ".strings.txt")),
        }
        report[name] = entry
        print("%s: %d functions, %d instructions, %.1f s" % (name, fde_count, entry["code"]["instructions"],
                                                              time.time() - t0), flush=True)
    (out / "recon.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("wrote", out / "recon.json")


if __name__ == "__main__":
    main()
