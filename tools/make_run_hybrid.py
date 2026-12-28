"""Lay out C:\\fbx\\run-hybrid: mlb26.exe with Kyty's GPU stack (feasibility test).

run/ stays the working AnyPS5 layout and is only read. run-hybrid/ gets:
  mlb26.exe and its registries     its own relink (relink_hybrid.sh, --frame-red-zone), not touched here
  app0                             a real folder laid out by tools/make_run.py (copies + junctions into the dump)
  libs/*.prx                      hard links to build/core/libs/libs (fresh: arena donation, the
                                   APS5_GPU_ENGINE=kyty memory forwarding, libKytyGpuHost), minus:
  libs/libSceAgc.prx, libSceAgcDriver.prx, libSceVideoOut.prx
                                   forwarder DLLs: each NID resolves to kyty_gpu.dll; the three
                                   AnyPS5-internal imports of libSceSystemService to kyty_gpu_host.dll
  kyty_gpu.dll (+ .pdb)            work/kyty-gpu (exe directory, where forwarders resolve); also kept as
                                   work/kyty-gpu-history/kyty_gpu-<write time>.dll/.pdb (newest 16), so
                                   capture_report.py names the stacks of a capture taken with an older build
  kyty_gpu_host.dll                copy of libKytyGpuHost.prx under the name kyty_gpu.dll loads
  tools/thread_sampler.exe         work/tools (built from tools/thread_sampler.cpp), for the F12 capture
                                   and the run profile
  play-hybrid.cmd                  copy of tools/play-hybrid.cmd when missing (the player's launcher)
  play-record.cmd                  copy of tools/play-record.cmd (the full game, F10 records frames for replays)
  profile-hybrid.cmd               copy of tools/profile-hybrid.cmd (opt-in profiling launcher)
  profile-run.cmd                  copy of tools/profile-run.cmd (whole-run hitch profile, tools/run_report.py)
  profile-full.cmd                 copy of tools/profile-full.cmd (the same for the full game)
  renderdoc-hybrid.cmd             copy of tools/renderdoc-hybrid.cmd (the game under RenderDoc, F1 captures)
  renderdoc-full.cmd               copy of tools/renderdoc-full.cmd (the full game under RenderDoc)
  hybrid-env.cmd                   copy of tools/hybrid-env.cmd (both launchers' switches and tuning)
  kyty-preset.cmd                  generated from refs/kyty-int21/tools/u59-preset.json, Kyty's release
                                   settings ("if not defined" each, so the launchers' values win)

Never deletes a folder, never writes through a junction.
Usage: py -3 -I tools/make_run_hybrid.py
"""

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(r"C:\fbx")
RUN = ROOT / "run"
OUT = ROOT / "run-hybrid"
BUILT = ROOT / "build" / "core" / "libs" / "libs"
KYTY_GPU = ROOT / "work" / "kyty-gpu"
HISTORY = ROOT / "work" / "kyty-gpu-history"
NIDS = ROOT / "refs" / "kyty-int21" / "src" / "hybrid" / "kytyGpuNids.inc"
KYTY_PRESET = ROOT / "refs" / "kyty-int21" / "tools" / "u59-preset.json"
LLVM = pathlib.Path(os.environ.get("FBX_LLVM") or r"C:\Program Files\LLVM") / "bin"   # as in tools/dev-env.cmd
SHIMS = ("libSceAgc.prx", "libSceAgcDriver.prx", "libSceVideoOut.prx")
HOST_FORWARDS = {
    "libSceAgcDriver.prx": {
        "doCCHPPfxkI": "kyty_gpu_host.KytyGpuHostHdr_nid_no_patch",                      # AgcDriverHostHdr
        "KMphJjTcNgk": "kyty_gpu_host.KytyGpuHostNoteReportedToneMapPeak_nid_no_patch",  # AgcDriverNoteReportedToneMapPeak
        "SDL_ShowMessageBox": "kyty_gpu_host.KytyGpuHostShowMessageBox_nid_no_patch",
    },
}


def same_file(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def link(source, target):
    if target.exists() and same_file(source, target):
        return
    if target.is_dir():
        sys.exit(f"refusing: {target} is a directory")
    if target.exists():
        target.unlink()
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def copy(source, target):
    if target.is_dir():
        sys.exit(f"refusing: {target} is a directory")
    shutil.copy2(source, target)


def file_time(path):
    """The FILETIME (100 ns since 1601) of path's last write, as the F12 capture's info.txt records it."""
    return path.stat().st_mtime_ns // 100 + 116444736000000000


def archive_build(dll, pdb, keep=16):
    """Keep this kyty_gpu.dll and .pdb under their write time; prune the oldest files beyond keep builds."""
    if not dll.exists() or not pdb.exists():
        return
    HISTORY.mkdir(exist_ok=True)
    stem = f"kyty_gpu-{file_time(dll)}"
    for source, suffix in ((dll, ".dll"), (pdb, ".pdb")):
        target = HISTORY / (stem + suffix)
        if not target.exists():
            shutil.copy2(source, target)
    builds = sorted(p for p in HISTORY.glob("kyty_gpu-*.dll") if p.is_file())
    for old in builds[:-keep]:
        for path in (old, old.with_suffix(".pdb")):
            if path.is_file():
                path.unlink()


def junction(link_path, target):
    if os.path.lexists(link_path):
        if hasattr(os.path, "isjunction") and os.path.isjunction(link_path) and same_file(link_path, target):
            return
        sys.exit(f"refusing: {link_path} exists and is not a junction to {target}")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link_path), str(target)], check=True, stdout=subprocess.DEVNULL)


def shim_nids():
    """{library: its exports' NIDs}, from Kyty's table."""
    rows = [re.match(r'KYTY_GPU_NID\(\d+, "([^"]+)", "([^"]+)"', line) for line in NIDS.read_text(encoding="utf-8").splitlines()]
    return {name: [m.group(1) for m in rows if m and m.group(2) == name] for name in SHIMS}


def build_shim(library, nids, out, work=OUT / "_shims"):
    work.mkdir(exist_ok=True)
    empty = work / "empty.c"
    empty.write_text("int fastballx_kyty_shim;\n", encoding="ascii")
    obj = work / "empty.obj"
    subprocess.run([str(LLVM / "clang-cl.exe"), "/nologo", "/c", f"/Fo{obj}", str(empty)], check=True)
    lines = [f"LIBRARY {library}", "EXPORTS"]
    lines += [f'    "{nid}" = kyty_gpu.{nid}' for nid in nids]
    lines += [f'    "{name}" = {target}' for name, target in HOST_FORWARDS.get(library, {}).items()]
    definition = work / (library + ".def")
    definition.write_text("\n".join(lines) + "\n", encoding="ascii")
    if out.exists():
        out.unlink()
    subprocess.run([str(LLVM / "lld-link.exe"), "/NOLOGO", "/DLL", "/NOENTRY", "/MACHINE:X64", f"/DEF:{definition}",
                    f"/OUT:{out}", f"/IMPLIB:{work / (library + '.lib')}", str(obj)], check=True)
    return len(lines) - 2


def write_preset(out):
    """kyty-preset.cmd: one "if not defined" line per variable of Kyty's release preset."""
    preset = json.loads(KYTY_PRESET.read_text(encoding="utf-8"))
    if not isinstance(preset, dict):
        sys.exit(f"{KYTY_PRESET}: not a JSON object")
    lines = ["@rem Kyty's release settings, generated by tools/make_run_hybrid.py from",
             f"@rem {KYTY_PRESET}. Do not edit: set a variable before hybrid-env.cmd calls this to override it."]
    for key, value in preset.items():
        # Only plain names and values reach cmd (no quotes, %, ^, &, |, <, >).
        if not re.fullmatch(r"(KYTY|TRACY)_[A-Z0-9_]+", key) or not isinstance(value, str) \
                or not re.fullmatch(r"[A-Za-z0-9_.\-]*", value):
            sys.exit(f"{KYTY_PRESET}: refusing entry {key!r}: {value!r}")
        if value:
            lines.append(f'if not defined {key} set "{key}={value}"')
    out.write_text("\r\n".join(lines) + "\r\n", encoding="ascii")
    return len(lines) - 2


def main():
    for required in [KYTY_GPU / "kyty_gpu.dll", BUILT / "libKytyGpuHost.prx", NIDS, KYTY_PRESET]:
        if not required.exists():
            sys.exit(f"missing {required}")
    OUT.mkdir(exist_ok=True)
    libs = OUT / "libs"
    libs.mkdir(exist_ok=True)
    replaced = {name.lower() for name in SHIMS}
    linked = 0
    for item in BUILT.iterdir():
        if item.is_file() and item.name.lower() not in replaced:
            link(item, libs / item.name)
            linked += 1
    copy(BUILT / "libKytyGpuHost.prx", OUT / "kyty_gpu_host.dll")
    for name in ("kyty_gpu.dll", "kyty_gpu.pdb"):
        if (KYTY_GPU / name).exists():
            copy(KYTY_GPU / name, OUT / name)
    copy(ROOT / "tools" / "data" / "xbox-buttons.pack", OUT / "xbox-buttons.pack")   # KYTY_TEXTURE_PACK
    archive_build(OUT / "kyty_gpu.dll", OUT / "kyty_gpu.pdb")
    # The F12 performance capture runs it from <exe dir>/tools (Kyty common/perfCapture.h).
    sampler = ROOT / "work" / "tools" / "thread_sampler.exe"
    if sampler.exists():
        (OUT / "tools").mkdir(exist_ok=True)
        copy(sampler, OUT / "tools" / "thread_sampler.exe")
    if not (OUT / "play-hybrid.cmd").exists():
        copy(ROOT / "tools" / "play-hybrid.cmd", OUT / "play-hybrid.cmd")
    for name in ("play-full.cmd", "play-record.cmd", "play-rtts-diagnostic.cmd", "profile-full.cmd", "renderdoc-full.cmd"):
        copy(ROOT / "tools" / name, OUT / name)
    copy(ROOT / "tools" / "profile-hybrid.cmd", OUT / "profile-hybrid.cmd")
    copy(ROOT / "tools" / "profile-run.cmd", OUT / "profile-run.cmd")
    copy(ROOT / "tools" / "renderdoc-hybrid.cmd", OUT / "renderdoc-hybrid.cmd")
    copy(ROOT / "tools" / "hybrid-env.cmd", OUT / "hybrid-env.cmd")
    preset_count = write_preset(OUT / "kyty-preset.cmd")
    shims = {name: build_shim(name, nids, libs / name) for name, nids in shim_nids().items()}
    print(f"run-hybrid: {linked} libs linked, {preset_count} preset switches, shims "
          + ", ".join(f"{k} {v} exports" for k, v in shims.items()))


if __name__ == "__main__":
    main()
