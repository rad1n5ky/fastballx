"""Assembles the players' download from this checkout's builds: docs/release.md.

    py -3 -I tools/make_release.py [--out work/release] [--no-zip] [--source] [--nightly]

--nightly names it as a build on the way to the next version, 0.1.3-nightly.20261231: VERSION's number, or the one after
it when that is released (has a tag). The updater puts it before 0.1.3 and offers it to who turned nightly builds on.

Writes work/release/FastballX/ and FastballX-<version>-windows.zip beside it; --source also writes
FastballX-<version>-source.zip, the sources of the GPL parts as they were built (publish both). Needs, built beforehand:

    build/                 AnyPS5: tools/build_engine.sh (relinker.exe and the system libraries)
    work/kyty-gpu/         Kyty: tools/build_kyty.cmd (kyty_gpu.dll)
    work/launcher/         tools/build_launcher.cmd (FastballX.exe)
    toolchain/mingw64/     strip.exe, for AnyPS5's files

The bundled Python is python.org's embeddable package, pinned by its SHA-256 and cached in work/release-dl. The folder is
refused when a file looks like a part of the game, equals a file of the game copy in PPSA30630/, names a user folder of
this PC, or is a program outside the list below. The setup and the launcher then have to run from it.
"""
import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_content  # noqa: E402
import make_run_hybrid  # noqa: E402

sys.path.insert(0, str(ROOT))
from installer import files  # noqa: E402

GAME_VERSION = "01.018.000"
PYTHON_VERSION = "3.14.9"
PYTHON = (f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip",
          "3c01d7cfc666f746a6f064f60fb2156ab0ec464d3d738ab796371a46a9bb24a2")
# Makes the pictures of Diamond Dynasty's cards into what the game loads. PyPI's wheel for the Python above
PILLOW = ("https://files.pythonhosted.org/packages/50/e2/7ad17747517e4c813dca78257d6bb593466f8231baf1384bc98d92745edb/"
          "pillow-13.0.0-cp314-cp314-win_amd64.whl",
          "f7cbb7a64e7ec664775195e4f81923bc8a93d9451b963f844e59118f63147a7a")
DOWNLOADS = ROOT / "work" / "release-dl"
WORK = ROOT / "work" / "release-work"
BUILT = ROOT / "build" / "core" / "libs" / "libs"
ANYPS5, KYTY = ROOT / "engine" / "anyps5", ROOT / "refs" / "kyty-int21"
SERVER = ROOT / "refs" / "fastball-server"   # tools/setup_server.sh
STRIP = ROOT / "toolchain" / "mingw64" / "bin" / "strip.exe"
NO_WINDOW = files.NO_WINDOW
KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
KERNEL32.LoadLibraryExW.restype = ctypes.c_void_p
KERNEL32.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint]
KERNEL32.FreeLibrary.argtypes = [ctypes.c_void_p]
# Not for players: F12 would record a 20 s performance capture for tools that are not in the release
DEVELOPERS_ONLY = ("KYTY_CAPTURE_KEY", "KYTY_CAPTURE_GPU_OPS")
# The programs a release may hold; everything else must be a text file
PROGRAMS = re.compile(r"FastballX\.exe|engine/python/(PIL/)?[^/]+\.(exe|dll|pyd|cat|zip)|engine/tools/relinker\.exe|"
                      r"engine/runtime/kyty_gpu(_host)?\.dll|engine/runtime/libs/[^/]+\.(prx|dll)")
README = """FastballX {version}: MLB The Show 26 for PS5, native on Windows

Unpack this whole folder to a disk of your PC (not Program Files) and start FastballX.exe. It finds your copy of the
game, builds it for Windows in about a minute and starts it. Everything stays in this folder.

You need:
- your own decrypted copy of MLB The Show 26 for PS5 (PPSA30630) with update 01.018.000, in one folder on a disk of
  this PC. It is only read, never copied or changed, and must stay there: the game loads its data from it.
- Windows 10 or 11 (64-bit), a processor with AVX2, a graphics card with Vulkan 1.3 (8 GB recommended), 16 GB of
  memory, about 1.5 GB free on an NTFS disk.

Saves of the Switch version (Ryujinx, yuzu and its successors, Fastball) can be converted: FastballX offers it after
the install, and later under Saves. The Switch saves themselves are not changed.

Diamond Dynasty can be played offline: the launcher's page of that name fetches the cards from theshow.com, once.

In the game: F1, or both sticks pressed (L3 + R3), opens the settings menu. F2: performance overlay. F11: fullscreen.

Before you delete this folder, use Tools > Remove the built game.

This download contains no part of the game, and FastballX uploads nothing. The game it builds is for your own use: do
not share the "game" folder. Fan project, not affiliated with Sony Interactive Entertainment, San Diego Studio or MLB.

Licence: GPL-2.0 (LICENSE, THIRD_PARTY_NOTICES.md). Source and help: https://github.com/sam110411/fastballx
"""


def run(command, **options):
    return subprocess.run([str(c) for c in command], check=True, creationflags=NO_WINDOW, **options)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True,
                          creationflags=NO_WINDOW).stdout


def download(package):
    url, want = package
    path = DOWNLOADS / url.rsplit("/", 1)[1]
    if not path.is_file() or sha256(path) != want:
        DOWNLOADS.mkdir(parents=True, exist_ok=True)
        print("download", url)
        with urllib.request.urlopen(url, timeout=120) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != want:
            sys.exit(f"{url}: not the pinned file")
        path.write_bytes(data)
    return path


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def loadable(path):
    """Whether Windows accepts the file as a program or library. It only maps it (LOAD_LIBRARY_AS_IMAGE_RESOURCE): nothing
    in it runs."""
    handle = KERNEL32.LoadLibraryExW(str(path), None, 0x20)
    if handle:
        KERNEL32.FreeLibrary(handle)
    return bool(handle)


def strip(job):
    """Copies a library without its debug sections. Not one with a section behind them (.nidimp, which AnyPS5's
    nid_patcher appends): strip leaves a hole in its addresses, and Windows refuses it (error 193). That one stays whole."""
    source, target = job
    run([STRIP, "--strip-unneeded", "-o", target, source])
    if not loadable(target):
        copy(source, target)


def environment():
    """The variables tools/hybrid-env.cmd sets, by running it: the player's game gets what the developers' has."""
    with tempfile.TemporaryDirectory() as tmp:
        copy(ROOT / "tools" / "hybrid-env.cmd", Path(tmp) / "hybrid-env.cmd")
        make_run_hybrid.write_preset(Path(tmp) / "kyty-preset.cmd")
        base = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP")}
        out = run(["cmd", "/d", "/c", "call hybrid-env.cmd >nul && set"], cwd=tmp, env=base, capture_output=True, text=True).stdout
    env = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    env = {k: v for k, v in env.items() if re.match(r"(KYTY|APS5|ASTROHYBRID|FASTBALLX)_", k) and k not in DEVELOPERS_ONLY}
    env["APS5_PLAYGO_UNLISTED_CHUNKS"] = "0,1"   # the whole game, as tools/play-full.cmd
    env["ASTROHYBRID_WINDOW_TITLE"] = "MLB The Show 26 - FastballX"   # instead of Kyty's line for developers
    if env.get("APS5_GPU_ENGINE") != "kyty" or len(env) < 80:
        sys.exit(f"tools/hybrid-env.cmd gave only {len(env)} variables")
    return dict(sorted(env.items()))


def build(out, version):
    engine = out / "engine"
    with zipfile.ZipFile(download(PYTHON)) as z:
        z.extractall(engine / "python")
    with zipfile.ZipFile(download(PILLOW)) as z:
        z.extractall(engine / "python", [n for n in z.namelist() if n.startswith("PIL/") and not n.endswith(".pyi")])
        copyright_notice = next(n for n in z.namelist() if n.endswith("licenses/LICENSE"))
        (out / "licenses").mkdir(parents=True)
        (out / "licenses" / "Pillow.txt").write_bytes(z.read(copyright_notice))
    # The embeddable Python sees only what this file lists: itself and engine/, where the installer package is
    pth = next((engine / "python").glob("python3*._pth"))
    pth.write_text(f"{pth.stem}.zip\n.\n..\n", encoding="utf-8")
    for p in (ROOT / "installer").glob("*.py"):
        copy(p, engine / "installer" / p.name)
    server(engine / "server", out / "licenses")
    copy(ROOT / "tools" / "make_run.py", engine / "tools" / "make_run.py")
    copy(ANYPS5 / "tools" / "unwrap_self.py", engine / "tools" / "unwrap_self.py")
    copy(ROOT / "tools" / "data" / f"expected-{GAME_VERSION}.json", engine / "data" / f"expected-{GAME_VERSION}.json")
    copy(ROOT / "patches" / f"{GAME_VERSION}.toml", engine / "data" / f"patches-{GAME_VERSION}.toml")
    (engine / "data" / "environment.json").write_text(json.dumps(environment(), indent=1), encoding="utf-8")

    # AnyPS5's libraries without their debug sections (380 MB to about a third), and the forwarders to Kyty
    runtime, libs = engine / "runtime", engine / "runtime" / "libs"
    libs.mkdir(parents=True)
    shims = {n.lower() for n in make_run_hybrid.SHIMS}
    jobs = [(p, libs / p.name) for p in BUILT.iterdir() if p.is_file() and p.name.lower() not in shims]
    jobs += [(BUILT / "libKytyGpuHost.prx", runtime / "kyty_gpu_host.dll"),
             (ROOT / "build" / "core" / "relinker" / "relinker.exe", engine / "tools" / "relinker.exe")]
    with ThreadPoolExecutor(max(2, (os.cpu_count() or 4) // 2)) as pool:
        list(pool.map(strip, jobs))
    copy(ROOT / "work" / "kyty-gpu" / "kyty_gpu.dll", runtime / "kyty_gpu.dll")
    copy(ROOT / "tools" / "data" / "xbox-buttons.pack", runtime / "xbox-buttons.pack")
    WORK.mkdir(parents=True, exist_ok=True)
    for name, nids in make_run_hybrid.shim_nids().items():
        make_run_hybrid.build_shim(name, nids, libs / name, WORK)

    copy(ROOT / "work" / "launcher" / "FastballX.exe", out / "FastballX.exe")
    licences(out / "licenses")
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        copy(ROOT / name, out / name)
    (out / "README.txt").write_text(README.format(version=version.split("+")[0]), encoding="utf-8")
    (out / "VERSION").write_text(version + "\n", encoding="utf-8")


def server(target, notices):
    """Diamond Dynasty's local server, from the pinned Fastball (engine/SERVER_BASE): its programs, and the list of Road to
    the Show's equipment. Not its tests, nor what is only for the Switch version."""
    pin = re.search(r"^server_commit=(\S+)", (ROOT / "engine" / "SERVER_BASE").read_text(encoding="utf-8"), re.M).group(1)
    if git(SERVER, "rev-parse", "HEAD").strip() != pin or git(SERVER, "status", "--porcelain").strip():
        sys.exit("refs/fastball-server is not the commit of engine/SERVER_BASE: tools/setup_server.sh")
    for p in sorted((SERVER / "tools" / "packages").iterdir()):
        if p.suffix == ".py" and p.name != "get_pillow.py":
            copy(p, target / "packages" / p.name)
        elif p.name.startswith("LICENSE-"):
            copy(p, notices / f"Server-{p.name.removeprefix('LICENSE-')}")
    for name in ("items.py", "rarities.json", "sds_items.json"):
        copy(SERVER / "tools" / "equipment" / name, target / "equipment" / name)


def licences(out):
    """The licence of every part that is compiled into the release's programs."""
    copy(ANYPS5 / "LICENSE", out / "AnyPS5.txt")
    copy(KYTY / "LICENSE", out / "Kyty.txt")
    copy(KYTY / "LICENSES" / "Kyty-MIT.txt", out / "Kyty-original-MIT.txt")
    copy(ROOT / "refs" / "pcportastrobot" / "NOTICE", out / "AstroHybrid-NOTICE.txt")
    pattern = re.compile(r"(licen[sc]e|copying|copyright|notice)([-._].*)?$", re.I)
    for tree, name in ((ANYPS5, "AnyPS5"), (KYTY, "Kyty")):
        for part in sorted((tree / "3rdparty").iterdir()):
            for p in sorted(part.iterdir()) if part.is_dir() else ():
                if p.is_file() and pattern.match(p.name) and p.suffix != ".cfg":
                    copy(p, out / name / f"{part.name}-{p.stem if p.suffix.lower() == '.txt' else p.name}.txt")


# ---- checks ---------------------------------------------------------------------------------------------------------

def check(out):
    """Nothing of the game, nothing about this PC, no unexpected program."""
    game = set()
    app = ROOT / "PPSA30630" / "PPSA30630-app"
    for p in [ROOT / "PPSA30630" / "PPSA30630-app" / "eboot.bin", *app.glob("sce_module/*"), *app.glob("PS5/SCE_MODULE/*"),
              *(ROOT / "work" / "elf").rglob("*"), *(ROOT / "run-hybrid" / "app0" / "sce_module").glob("*"),
              ROOT / "run-hybrid" / "mlb26.exe"]:
        if p.is_file():
            game.add((p.stat().st_size, sha256(p)))
    sizes = {size for size, _ in game}
    me = [w for w in {os.environ.get("USERNAME", ""), Path.home().name} if len(w) >= 4]
    names = [re.compile(re.escape(w.encode(e)), re.I) for w in me for e in ("utf-8", "utf-16-le")]

    def look(p):
        rel, data, bad = p.relative_to(out).as_posix(), p.read_bytes(), []
        if what := check_content.game_data(data):
            bad.append(what)
        if len(data) in sizes and (len(data), hashlib.sha256(data).hexdigest()) in game:
            bad.append("is a file of the game")
        if data[:2] == b"MZ" and not PROGRAMS.fullmatch(rel):
            bad.append("a program outside the allowed list")
        if data[:2] != b"MZ" and rel.endswith((".prx", ".dll", ".exe")):
            bad.append("not a Windows program")
        if data[:2] == b"MZ" and not loadable(p):
            bad.append("Windows refuses to load it")
        if any(n.search(data) for n in names) or (not rel.startswith("licenses/") and check_content.HOME.search(data)):
            bad.append("names a user of this PC or a user folder")
        if check_content.KEYS.search(data) and not rel.startswith("engine/python/"):
            bad.append("holds a key")
        return [f"{rel}: {b}" for b in bad]
    paths = [p for p in out.rglob("*") if p.is_file()]
    with ThreadPoolExecutor(8) as pool:
        bad = [b for found in pool.map(look, paths) for b in found]
    if bad:
        sys.exit("refused:\n  " + "\n  ".join(bad[:40]))
    print(f"content check: {len(paths)} files, clean")


def smoke(out):
    """The folder's own Python answers, its setup refuses a folder without a game, the launcher draws every screen, and
    Diamond Dynasty's server loads."""
    python = out / "engine" / "python" / "python.exe"
    system = os.environ["SYSTEMROOT"]
    env = {**{k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "KYTY", "APS5"))},
           "PATH": rf"{system}\System32;{system}"}

    def ask(*args):
        r = subprocess.run([str(python), "-I", "-X", "utf8", "-m", "installer", *args], cwd=out / "engine", env=env,
                           capture_output=True, text=True, encoding="utf-8", timeout=60, creationflags=NO_WINDOW)
        try:
            return json.loads(r.stdout.splitlines()[-1])
        except (IndexError, ValueError):
            sys.exit(f"installer {args}: {r.stdout}\n{r.stderr}")
    state = ask("state")
    if state["type"] != "done" or state["missing"] or state["installed"]:
        sys.exit(f"installer state: {state}")
    with tempfile.TemporaryDirectory() as tmp:
        if ask("look", tmp)["type"] != "error" or ask("install", "--game", tmp)["type"] != "error":
            sys.exit("the setup accepted an empty folder")
        r = subprocess.run([str(out / "FastballX.exe"), "--tour", tmp], env=env, timeout=60)
        if r.returncode != 0 or len(list(Path(tmp).glob("*.bmp"))) != 10:
            sys.exit(f"FastballX.exe --tour: {r.returncode}")
    r = subprocess.run([str(python), "-I", "-m", "installer.update", "--help"], cwd=out / "engine", env=env, capture_output=True,
                       timeout=60, creationflags=NO_WINDOW)
    if r.returncode != 0:
        sys.exit(f"the updater does not start: {r.stderr}")
    r = subprocess.run([str(python), "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                        "import server, services, dd, ddbridge, card_art_runtime, pack_card_art",
                        str(out / "engine" / "server" / "packages")], env=env, capture_output=True, text=True, timeout=60,
                       creationflags=NO_WINDOW)
    if r.returncode != 0:
        sys.exit(f"Diamond Dynasty's server does not load: {r.stderr}")
    for made in (out / "logs", out / "game"):
        files.remove_tree(made)
    for cache in out.rglob("__pycache__"):
        files.remove_tree(cache)
    print("smoke test: setup, updater and launcher run, the server loads")


def pack(folder, path, top):
    part = path.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=7) as z:
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                z.write(p, f"{top}/{p.relative_to(folder).as_posix()}")
    part.replace(path)
    print(f"{path}: {path.stat().st_size / 1e6:.0f} MB, SHA-256 {sha256(path)}")


def pack_source(path, version):
    """GPL-2.0, section 3: AnyPS5 and Kyty with our changes in them, and this repository. Their third-party submodules are
    unchanged; SUBMODULES.txt names each one's address and commit."""
    part = path.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for tree, name in ((ROOT, "FastballX"), (ANYPS5, "AnyPS5"), (KYTY, "KytyPS5")):
            listed = git(tree, "ls-files", "-z", *([] if tree == ROOT else ["-co", "--exclude-standard"])).split("\0")
            for rel in filter(None, listed):
                p = tree / rel
                if p.is_file():
                    if what := check_content.game_data(p.open("rb").read(64)):
                        sys.exit(f"{name}/{rel}: {what}")
                    z.write(p, f"FastballX-{version}-source/{name}/{rel}")
            if tree != ROOT:
                modules = "\n".join(git(tree, "config", "-f", ".gitmodules", "--list").splitlines())
                commits = "".join(line for line in git(tree, "ls-tree", "-r", "HEAD").splitlines(True) if " commit " in line)
                z.writestr(f"FastballX-{version}-source/{name}-SUBMODULES.txt", commits + "\n" + modules + "\n")
    part.replace(path)
    print(f"{path}: {path.stat().st_size / 1e6:.0f} MB, SHA-256 {sha256(path)}")


def nightly(number, tags, today):
    """'0.1.2', released -> '0.1.3-nightly.20261231'; the second one of a day ends in .2."""
    if f"v{number}" in tags:
        *front, last = number.split(".")
        number = ".".join([*front, str(int(last) + 1)])
    name, n = f"{number}-nightly.{today}", 1
    while f"v{name}" + (f".{n}" if n > 1 else "") in tags:
        n += 1
    return name + (f".{n}" if n > 1 else "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "work" / "release")
    ap.add_argument("--no-zip", action="store_true", help="only the folder")
    ap.add_argument("--source", action="store_true", help="the source zip too")
    ap.add_argument("--nightly", action="store_true", help="a pre-release on the way to the next version")
    a = ap.parse_args()
    number = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if a.nightly:
        git(ROOT, "fetch", "--tags", "--quiet", "origin")
        number = nightly(number, set(git(ROOT, "tag").split()), time.strftime("%Y%m%d"))
    dirty = git(ROOT, "status", "--porcelain").strip()
    version = f"{number}+{git(ROOT, 'rev-parse', '--short', 'HEAD').strip()}" + ("-dirty" if dirty else "")
    if dirty:
        print("uncommitted changes: a test build, not for publishing")
    a.out.mkdir(parents=True, exist_ok=True)
    out = a.out / "FastballX"
    if (out / "game" / "_sd").exists():
        sys.exit(f"{out} holds an install with saves: move it away first")
    files.remove_tree(out)
    build(out, version)
    print(f"{out}: {sum(p.stat().st_size for p in out.rglob('*') if p.is_file()) / 1e6:.0f} MB, version {version}")
    check(out)
    smoke(out)
    if not a.no_zip:
        pack(out, a.out / f"FastballX-{number}-windows.zip", "FastballX")
    if a.source:
        pack_source(a.out / f"FastballX-{number}-source.zip", number)


if __name__ == "__main__":
    main()
