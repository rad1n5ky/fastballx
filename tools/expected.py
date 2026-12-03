import argparse
import hashlib
import json
import sys
from pathlib import Path

FILES = [
    ("eboot.bin", "eboot.elf"),
    ("sce_module/libc.prx", "sce_module/libc.prx"),
    ("PS5/SCE_MODULE/LIBC.PRX", "PS5/SCE_MODULE/LIBC.PRX"),
    ("PS5/SCE_MODULE/LIBSCEJOBMANAGER.PRX", "PS5/SCE_MODULE/LIBSCEJOBMANAGER.PRX"),
    ("PS5/SCE_MODULE/LIBSCENPCPPWEBAPI.PRX", "PS5/SCE_MODULE/LIBSCENPCPPWEBAPI.PRX"),
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description="write or check tools/data/expected-<version>.json")
    ap.add_argument("--app", required=True, help="the dump's PPSA30630-app folder")
    ap.add_argument("--elf", required=True, help="folder with the unwrapped ELFs")
    ap.add_argument("--write", help="write the expectation file here")
    ap.add_argument("--check", help="check against this expectation file")
    args = ap.parse_args()
    app, elf = Path(args.app), Path(args.elf)
    param = json.loads((app / "sce_sys" / "param.json").read_text(encoding="utf-8"))
    current = {"titleId": param["titleId"], "contentVersion": param["contentVersion"], "files": {}}
    for src, out in FILES:
        entry = {"input": sha256(app / src), "input_size": (app / src).stat().st_size}
        if (elf / out).exists():
            entry["unwrapped"] = sha256(elf / out)
            entry["unwrapped_size"] = (elf / out).stat().st_size
        current["files"][src] = entry
    if args.write:
        Path(args.write).parent.mkdir(parents=True, exist_ok=True)
        Path(args.write).write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
        print("wrote", args.write)
    if args.check:
        want = json.loads(Path(args.check).read_text(encoding="utf-8"))
        bad = []
        for key in ("titleId", "contentVersion"):
            if want[key] != current[key]:
                bad.append("%s %s != %s" % (key, current[key], want[key]))
        for src, entry in want["files"].items():
            for field, value in entry.items():
                if current["files"].get(src, {}).get(field) != value:
                    bad.append("%s %s differs" % (src, field))
        if bad:
            print("MISMATCH:\n  " + "\n  ".join(bad))
            return 1
        print("match: %s %s" % (current["titleId"], current["contentVersion"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
