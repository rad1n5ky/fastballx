"""Refuse game data, keys, big binaries and personal paths, in commits and in releases.

    py -3 -I tools/check_content.py --staged     what the next commit adds (.githooks/pre-commit)
    py -3 -I tools/check_content.py --all        every tracked file
    py -3 -I tools/check_content.py --history    every version of every file ever committed
    py -3 -I tools/check_content.py FILE...

tools/make_release.py checks a release folder with the same rules (game_data). Standard library only.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 2 * 1024 * 1024
# What the game's files start with: Sony's signed containers (SELF, kernel SELF), and formats of its data
MAGICS = {b"\x4f\x15\x3d\x1d": "a PS5 executable (SELF)", b"\x54\x14\xf5\xee": "a PS5 executable (SELF)",
          b"DDS ": "a DDS texture", b"BIK": "a Bink movie", b"KB2": "a Bink movie", b"\x7fCNT": "a PS4/PS5 package",
          b"\x7fFIH": "a PS5 package", b"NSO0": "a Switch executable", b"PFS0": "a Switch package", b"NCA3": "a Switch package"}
FORBIDDEN_FOLDERS = ("PPSA30630/", "work/", "build/", "run/", "run-hybrid/", "refs/", "toolchain/", "game/")
FORBIDDEN_NAMES = re.compile(r"(\.(bin|elf|prx|sprx|self|zar|tex|mod|fxbps5|xvag|at9|bk2|wad|dds|rdc|pkg|nsp|xci|nca|nso|keys)|"
                             r"savedata\.param|SAVE_\d{3}|SAVEINFO|param\.json)$", re.I)
# (a private key's header alone is in every TLS library, which looks for it: a key is the header with base64 after it)
KEYS = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:[\s\"',]|\\[nr])*(?:Proc-Type[^\n]*\n[^\n]*\n\s*)?[A-Za-z0-9+/]{40}|gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{40}|"
                  rb"^\s*(header_key|master_key_\w+|titlekek_\w+)\s*=\s*[0-9a-fA-F]{32}", re.M)
# A user folder written out. <name> and %USERPROFILE% are how the documentation says it.
HOME = re.compile(rb"[A-Za-z]:[\\/]{1,2}Users[\\/]{1,2}(?!Public\b|<|%|\.\.\.|\$)[A-Za-z0-9]", re.I)


def game_data(data):
    """Why these bytes look like a part of the game, or None."""
    for magic, what in MAGICS.items():
        if data.startswith(magic):
            return f"starts like {what}"
    # An ELF of Sony's own types: ET_SCE_EXEC 0xFE00 to ET_SCE_DYNAMIC 0xFE18
    if data[:4] == b"\x7fELF" and data[17:18] == b"\xfe":
        return "is a PS5 ELF"
    return None


def problems(path, data):
    out = []
    if path.startswith(FORBIDDEN_FOLDERS):
        out.append("in a folder that is never committed")
    if FORBIDDEN_NAMES.search(path):
        out.append("a file type of the game or of an analysis")
    if len(data) > MAX_BYTES:
        out.append(f"larger than {MAX_BYTES >> 20} MB")
    if what := game_data(data):
        out.append(what)
    if KEYS.search(data):
        out.append("holds a key or token")
    if m := HOME.search(data):
        out.append("holds somebody's user folder: " + data[m.start():m.start() + 40].split(b"\n")[0].decode("utf-8", "replace"))
    return out


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True).stdout


def blobs(pairs):
    """(path, bytes) of (path, object) pairs, through one git process."""
    pairs = list(pairs)
    if not pairs:
        return
    data = subprocess.run(["git", "-C", str(ROOT), "cat-file", "--batch"], input="\n".join(o for _, o in pairs).encode() + b"\n",
                          check=True, capture_output=True).stdout
    at = 0
    for path, _ in pairs:
        end = data.index(b"\n", at)
        size = int(data[at:end].split()[2])
        yield path, data[end + 1:end + 1 + size]
        at = end + 2 + size


def listed(output):
    """git's "mode object stage<TAB>path" lines."""
    for line in filter(None, output.split(b"\0")):
        info, path = line.split(b"\t", 1)
        yield path.decode(), info.split()[1].decode()


def staged():
    names = {n.decode() for n in git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split(b"\0") if n}
    return blobs((p, o) for p, o in listed(git("ls-files", "-s", "-z")) if p in names)


def history():
    seen = {}
    for line in git("rev-list", "--objects", "--all").decode().splitlines():
        o, _, path = line.partition(" ")
        if path:
            seen.setdefault(o, path)
    kinds = subprocess.run(["git", "-C", str(ROOT), "cat-file", "--batch-check=%(objectname) %(objecttype)"],
                           input="\n".join(seen).encode() + b"\n", check=True, capture_output=True).stdout.decode()
    return blobs((seen[o], o) for o, kind in (line.split() for line in kinds.splitlines()) if kind == "blob")


def main():
    args = sys.argv[1:]
    if args == ["--staged"]:
        items = staged()
    elif args == ["--all"]:
        items = blobs(listed(git("ls-files", "-s", "-z")))
    elif args == ["--history"]:
        items = history()
    elif args and not args[0].startswith("-"):
        items = ((a, Path(a).read_bytes()) for a in args)
    else:
        sys.exit(__doc__)
    count, bad = 0, {}
    for path, data in items:
        count += 1
        for problem in problems(path, data):
            bad.setdefault((path, problem), 0)
            bad[path, problem] += 1
    for (path, problem), times in bad.items():
        print(f"{path}: {problem}" + (f" ({times} versions)" if times > 1 else ""), file=sys.stderr)
    print(f"check_content: {count} files, {len(bad)} problem(s)", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
