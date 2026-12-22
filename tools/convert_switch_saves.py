"""Import Switch MLB 26 RTTS and Franchise slots into the FastballX hybrid on Windows.

With both games closed, run from the FastballX checkout:
    py -3 -I tools/convert_switch_saves.py ../mlbts-native/work/profile/save

The source may also be one user's directory under save. Existing slots are never replaced.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import tempfile


SLOT = re.compile(r"(?:CARR|FRAN)[0-9A-Fa-f]{16}")
DEFAULT_DEST = Path(__file__).resolve().parents[1] / "run-hybrid" / "_sd" / "savedata"


def find_slots(root):
    direct = [d for d in root.iterdir() if d.is_dir() and SLOT.fullmatch(d.name)]
    if direct:
        return sorted(direct)
    users = [d for d in root.iterdir() if d.is_dir() and re.fullmatch(r"[0-9A-Fa-f]{32}", d.name)]
    if len(users) != 1:
        raise ValueError("Specify a single Switch user directory containing CARR or FRAN slots.")
    return sorted(d for d in users[0].iterdir() if d.is_dir() and SLOT.fullmatch(d.name))


def stage(source, folder):
    info = (source / "SAVEINFO").read_bytes()
    if len(info) != 168 or b"\0" not in info[:128]:
        raise ValueError(f"Unsupported SAVEINFO in {source.name}")
    # The Switch stores a padded title, eight bytes of date information and 32 bytes of metadata.
    title = info[:info.index(b"\0") + 1]
    chunks = sorted(p for p in source.iterdir() if re.fullmatch(r"SAVE_[0-9]{3}", p.name))
    if not chunks or chunks[0].name != "SAVE_000":
        raise ValueError(f"Missing SAVE_000 in {source.name}")
    folder.mkdir()
    (folder / "TITLE").write_bytes(title)
    (folder / "META").write_bytes(info[136:])
    for chunk in chunks:
        shutil.copyfile(chunk, folder / chunk.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path)
    parser.add_argument("--destination", type=Path, default=DEFAULT_DEST,
                        help="Existing hybrid _sd/savedata folder")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("Requires Windows non-overwriting directory rename semantics.")
    try:
        root = args.source.resolve(strict=True)
        dest = args.destination.resolve(strict=True)
        if not dest.is_dir() or dest.is_relative_to(root) or root.is_relative_to(dest):
            raise ValueError("Use separate source and existing destination directories.")
        slots = find_slots(root)
        if not slots:
            raise ValueError("No RTTS or Franchise slots found.")
        for slot in slots:
            if os.path.lexists(dest / slot.name):
                raise FileExistsError(f"Existing slot {slot.name} would conflict. No slots imported.")
        # Prepare every slot outside the game's directory listing before publishing any.
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix="switch-import-") as tmp:
            for slot in slots:
                stage(slot, Path(tmp) / slot.name)
            for slot in slots:
                target = dest / slot.name
                (Path(tmp) / slot.name).rename(target)
                print(f"Imported {target}")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Import stopped. {exc}\n")


if __name__ == "__main__":
    main()
