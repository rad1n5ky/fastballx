"""Transfer Switch MLB The Show 26 saves (Road to the Show, Franchise) into a development run folder.

Players do this in the launcher (Saves). From a checkout, with both games closed:

    py -3 -I tools/convert_switch_saves.py                      saves of the emulators on this PC, listed
    py -3 -I tools/convert_switch_saves.py FOLDER               the newest copy of each save in FOLDER, transferred: an
                                                                emulator's data folder, a Fastball install (its folder
                                                                with profile/), or a folder of CARR.../FRAN... saves

A save the PS5 game already has is never replaced here. The conversion is installer/saves.py.
"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from installer import saves  # noqa: E402
from installer.events import Failure  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, nargs="?")
    parser.add_argument("--run", type=Path, default=ROOT / "run-hybrid", help="the run folder that holds _sd/")
    args = parser.parse_args()
    slots = saves.arrange(saves.from_folder(args.source) if args.source else saves.usual_places(), args.run)
    for s in slots:
        day = time.strftime("%Y-%m-%d %H:%M", time.localtime(s["time"]))
        print(f"{s['state']:5}  {s['id']}  {day}  {s['kind']}: {s['title']}  ({s['source']}: {s['path']})")
    if not slots:
        parser.exit(1, "No Road to the Show or Franchise save found.\n")
    if args.source:
        new = [s["path"] for s in slots if s["state"] == "new"]
        if not new:
            parser.exit(1, "Nothing to transfer: the PS5 game has these saves already.\n")
        try:
            for ident, _ in saves.transfer(new, args.run):
                print(f"Transferred {ident}")
        except (OSError, Failure) as exc:
            parser.exit(1, f"Transfer stopped. {exc}\n")


if __name__ == "__main__":
    main()
