"""Lay out run/ for the relinked game without ever writing into the dump.

run/
  mlb26.exe              written by the relinker (tools/relink.sh)
  libs/                  hard links to build/core/libs/libs/* (AnyPS5 system libraries + MinGW runtime DLLs)
  app0/                  a real folder:
    eboot.bin, CHANGELIST.TXT, FILELIST_PS5.BIN      copies (titles test /app0/eboot.bin)
    sce_sys/, BOOT/, PS5/SCE_SYS/                    copies (small; BOOT may get our own CONFIG_MAIN.TXT later)
    sce_module/                                      real, filled by the relinker with *.guest.prx
    PS5/                                             real; every other PS5/<dir> is a junction into the dump
    every other top-level folder (CROSS, FRONTEND, FLUX, PS4, ...)   junctions into the dump

The relinker writes converted modules into app0/<module dir>/, so app0 and every module folder must be real
folders. This script only creates what is missing and replaces regular files it owns (copies, hard links).
It never deletes a folder and never follows a junction to delete or write.
"""
import argparse
import filecmp
import os
import shutil
import sys
from pathlib import Path

try:
    import _winapi
except ImportError:
    _winapi = None

COPY_FILES = ["eboot.bin", "CHANGELIST.TXT", "FILELIST_PS5.BIN"]
COPY_DIRS = ["sce_sys", "BOOT", "PS5/SCE_SYS"]
REAL_DIRS = ["sce_module", "PS5"]
PS5_SKIP = {"SCE_SYS", "SCE_MODULE"}
NEVER = {"fakelib", "ampr_emu.index", "backport (4.xx to 11.xx)"}


def is_junction(p):
    return os.path.isjunction(p) if hasattr(os.path, "isjunction") else False


def ensure_real_dir(p):
    if is_junction(p) or p.is_symlink():
        sys.exit("refusing: %s is a link, it must be a real folder (remove the link by hand with rmdir)" % p)
    p.mkdir(parents=True, exist_ok=True)


def ensure_junction(link, target):
    if is_junction(link):
        if os.path.realpath(link) == os.path.realpath(target):
            return False
        sys.exit("refusing: %s is a junction to another place" % link)
    if link.exists():
        sys.exit("refusing: %s exists and is not a junction" % link)
    _winapi.CreateJunction(str(target), str(link))
    return True


def copy_file(src, dst):
    if dst.exists() and filecmp.cmp(src, dst, shallow=False):
        return False
    tmp = dst.with_name(dst.name + ".tmp")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)
    return True


def copy_tree(src, dst):
    count = 0
    for root, dirs, files in os.walk(src):
        rel = Path(root).relative_to(src)
        ensure_real_dir(dst / rel)
        for f in files:
            count += copy_file(Path(root) / f, dst / rel / f)
    return count


def link_libs(src, dst):
    ensure_real_dir(dst)
    count = 0
    for f in sorted(src.iterdir()):
        if not f.is_file():
            continue
        target = dst / f.name
        if target.exists():
            if os.path.samefile(f, target):
                continue
            target.unlink()
        try:
            os.link(f, target)
        except OSError:   # another disk, or a file system without hard links
            shutil.copy2(f, target)
        count += 1
    return count


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--app", required=True, help="the dump's PPSA30630-app folder")
    ap.add_argument("--run", required=True, help="run folder to create or update")
    ap.add_argument("--libs", required=True, help="build/core/libs/libs")
    args = ap.parse_args()
    if _winapi is None:
        sys.exit("Windows only")
    app, run, libs = Path(args.app).resolve(), Path(args.run).absolute(), Path(args.libs).resolve()
    if (os.path.realpath(run) + os.sep).startswith(os.path.realpath(app) + os.sep):
        sys.exit("refusing: run folder is inside the dump")
    app0 = run / "app0"
    ensure_real_dir(run)
    ensure_real_dir(app0)
    for d in REAL_DIRS:
        ensure_real_dir(app0 / d)
    copied = sum(copy_file(app / f, app0 / f) for f in COPY_FILES)
    for d in COPY_DIRS:
        copied += copy_tree(app / d, app0 / d)
    made = 0
    handled = set(REAL_DIRS) | {d.split("/")[0] for d in COPY_DIRS} | NEVER
    for d in sorted(app.iterdir()):
        if d.is_dir() and d.name not in handled:
            made += ensure_junction(app0 / d.name, d)
    for d in sorted((app / "PS5").iterdir()):
        if d.is_dir() and d.name not in PS5_SKIP and d.name not in NEVER:
            made += ensure_junction(app0 / "PS5" / d.name, d)
    linked = link_libs(libs, run / "libs")
    print("app0: %d files copied, %d junctions made; libs: %d linked" % (copied, made, linked))


if __name__ == "__main__":
    main()
