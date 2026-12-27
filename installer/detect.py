"""Finding what the player already has: the PS5 game's folder, and Switch copies of the game with saves (saves.py).

search() walks the likely places first (next to FastballX, the user's folders) and then every disk, a few levels deep,
and stops after a time limit. It reads folder listings and one small file (sce_sys/param.json), nothing else.
"""
import json
import os
import time
from collections import deque
from pathlib import Path

from . import files, layout

EBOOT, PARAM = 'eboot.bin', Path('sce_sys') / 'param.json'
# Folders of the dump the game loads its data from. Without one of them the dump is incomplete.
DATA_FOLDERS = ('BOOT', 'CROSS', 'FLUX', 'FRONTEND', 'PS5', 'sce_module', 'sce_sys')
SKIP = {'$recycle.bin', 'system volume information', 'windows', 'windows.old', 'programdata', 'appdata', 'node_modules',
        'perflogs', 'recovery', '$windows.~bt', '$windows.~ws', 'winsxs', '__pycache__', 'site-packages', 'msys64'}
SECONDS = 25.0


def identify(folder):
    """What the folder holds: {path, title, version, ok, problem}, or None when it is not a PS5 game's folder.
    problem: why it cannot be used, for the player."""
    folder = Path(folder)
    try:
        param = json.loads((folder / PARAM).read_text(encoding='utf-8-sig', errors='replace'))
        title, version = str(param.get('titleId') or ''), str(param.get('contentVersion') or '')
    except (OSError, ValueError, AttributeError):
        return None
    if not title:
        return None
    out = {'path': str(folder), 'title': title, 'version': version, 'ok': False, 'problem': ''}
    if title != layout.TITLE_ID:
        out['problem'] = f'This is another game or another edition ({title}). FastballX needs MLB The Show 26 for PS5, ' \
                         f'{layout.TITLE_ID}.'
    elif version != layout.GAME_VERSION:
        out['problem'] = f'This is version {version}. FastballX needs version {layout.GAME_VERSION}, the game with that ' \
                         'update installed in the same folder.'
    elif not (folder / EBOOT).is_file():
        out['problem'] = 'eboot.bin is missing from this folder.'
    else:
        gone = [d for d in DATA_FOLDERS if not (folder / d).is_dir()]
        if gone:
            out['problem'] = f'This copy of the game is incomplete: {", ".join(gone)} missing.'
        else:
            out['ok'] = True
    return out


def resolve(folder):
    """The game for a folder the player picked: the folder itself, one around it or one just inside it."""
    folder = Path(folder)
    if folder.is_file():
        folder = folder.parent
    near = [folder, *list(folder.parents)[:3]]
    try:
        inside = [Path(e.path) for e in os.scandir(folder) if e.is_dir()]
        near += inside
        near += [Path(e.path) for d in inside[:200] for e in os.scandir(d) if e.is_dir()]
    except OSError:
        pass
    found = [g for g in map(identify, near) if g]
    return next((g for g in found if g['ok']), found[0] if found else None)


def places():
    """(folder, depth) to search, the most likely first."""
    home = Path.home()
    out = [(layout.ROOT, 3), (layout.ROOT.parent, 3)]
    out += [(home / n, 4) for n in ('Downloads', 'Desktop', 'Documents', 'Games', 'OneDrive/Desktop', 'OneDrive/Documents')]
    if os.name == 'nt':
        roots = [Path(f'{c}:\\') for c in 'CDEFGHIJKLMNOPQRSTUVWXYZ']
        out += [(r, 4) for r in roots if files.drive_type(r) in (2, 3)]
    return out


def walk(start, depth, seen, deadline):
    """The folders below start, nearest first: (path, names inside). Links are not followed."""
    todo = deque([(str(start), 0)])
    while todo and time.monotonic() < deadline:
        folder, level = todo.popleft()
        key = os.path.normcase(folder).rstrip('\\/')
        if seen.get(key, 99) <= level:
            continue
        seen[key] = level
        try:
            with os.scandir(folder) as entries:
                items = [(e.name, e.is_dir(follow_symlinks=False) and not e.is_junction()) for e in entries]
        except OSError:
            continue
        names = {n.lower() for n, _ in items}
        go_in = yield Path(folder), names
        if go_in is False or level >= depth:
            continue
        todo.extend((os.path.join(folder, n), level + 1) for n, is_dir in items if is_dir and n.lower() not in SKIP and
                    not n.startswith('.'))


def is_fastball(names):
    """A Fastball install (the Switch port): mlb.exe with its profile, under its record's current or old name."""
    return 'profile' in names and ('mlb.exe' in names or 'fastball-install.json' in names or 'mlbts-install.json' in names)


def is_ryujinx(names):
    return 'bis' in names and ('config.json' in names or 'system' in names)


def search(on_game, on_switch, seconds=SECONDS):
    """Calls on_game(identify's answer) and on_switch(kind, folder) as things are found; True when it saw every place."""
    deadline, seen, games = time.monotonic() + seconds, {}, set()
    for start, depth in places():
        if not start.is_dir():
            continue
        steps = walk(start, depth, seen, deadline)
        go_in = None
        while True:
            try:
                folder, names = steps.send(go_in)
            except StopIteration:
                break
            go_in = None
            if folder == layout.GAME:
                go_in = False
            elif EBOOT in names and all(d.lower() in names for d in DATA_FOLDERS):   # whole games only
                go_in = False
                game, key = identify(folder), os.path.normcase(str(folder))
                if game and game['title'] == layout.TITLE_ID and key not in games:
                    games.add(key)
                    on_game(game)
            elif is_fastball(names):
                on_switch('Fastball', folder)
                go_in = False
            elif is_ryujinx(names):
                on_switch('Ryujinx', folder)
                go_in = False
    return time.monotonic() < deadline
