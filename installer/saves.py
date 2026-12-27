"""Saves of the Switch game for the PS5 game, and backups.

The Show keeps one folder per save: CARR<16 hex digits> for a Road to the Show player, FRAN<...> for a Franchise (also
PLYA and SETT, the profile and its settings, which each version writes for itself and which are not carried over). The
game data inside, SAVE_000 and on, is the same on both consoles. What differs is the label beside it:

    Switch   SAVEINFO, 168 bytes: 128 of title (zero-padded text), 8 of date, 32 of metadata
    PS5      TITLE, the title's text with its final zero; META, the same 32 bytes of metadata

so converting a save is splitting its SAVEINFO. Confirmed in the game with both kinds of save.

Nothing is changed on the Switch side: sources are only read. A save the PS5 game already has is left alone unless the
player asks to replace it, and then the old one goes to backups/ first.
"""
import os
import re
import shutil
import struct
import tempfile
import time
import zipfile
from pathlib import Path

from . import detect, layout
from .events import Failure

SLOT = re.compile(r'(CARR|FRAN)[0-9A-Fa-f]{16}')
KINDS = {'CARR': 'Road to the Show', 'FRAN': 'Franchise'}
SAVEINFO_SIZE, TITLE_SIZE, META_AT = 168, 128, 136
SWITCH_TITLE = 0x0100AA7024094000            # MLB The Show 26 for Switch
# yuzu and its successors: <data>/nand/user/save/0000000000000000/<user>/<title>
YUZU_FAMILY = ('yuzu', 'suyu', 'sudachi', 'citron', 'eden', 'torzu')


# ---- reading ----------------------------------------------------------------------------------------------------------

def read_slot(folder, source):
    """A Switch save as the launcher shows it, or None when the folder is not a complete one."""
    folder = Path(folder)
    try:
        info = (folder / 'SAVEINFO').read_bytes()
        chunks = [p for p in folder.iterdir() if re.fullmatch(r'SAVE_[0-9]{3}', p.name) and p.is_file()]
        if len(info) != SAVEINFO_SIZE or b'\0' not in info[:TITLE_SIZE] or 'SAVE_000' not in {p.name for p in chunks}:
            return None
        stats = [p.stat() for p in chunks]
    except OSError:
        return None
    if any(s.st_size == 0 for s in stats):
        return None
    return {'id': folder.name.upper(), 'kind': KINDS[folder.name[:4].upper()], 'source': source, 'path': str(folder),
            'title': info[:info.index(b'\0')].decode('utf-8', 'replace').strip() or folder.name,
            'time': int(max(s.st_mtime for s in stats)), 'size': sum(s.st_size for s in stats)}


def slots_in(folder, source):
    try:
        names = sorted(e.name for e in os.scandir(folder) if SLOT.fullmatch(e.name) and e.is_dir())
    except OSError:
        return []
    return [s for s in (read_slot(Path(folder) / n, source) for n in names) if s]


def ryujinx(data):
    """The game's saves in a Ryujinx data folder, for every user. The save index (LibHac's imkvdb.arc) names the folder
    of each title's save: "IMKV", u32, u32 count, then per entry "IMEN", u32 key size, u32 value size, the key (title
    id at 0, save type at 0x20, 1 = a user's save) and the value (the folder's number at 0). "0" is the committed copy."""
    base = Path(data) / 'bis'
    try:
        index = (base / 'system' / 'save' / '8000000000000000' / '0' / 'imkvdb.arc').read_bytes()
    except OSError:
        return []
    out, at = [], 12
    while index[:4] == b'IMKV' and at + 12 <= len(index) and index[at:at + 4] == b'IMEN':
        key_size, value_size = struct.unpack_from('<II', index, at + 4)
        key = index[at + 12:at + 12 + key_size]
        value = index[at + 12 + key_size:at + 12 + key_size + value_size]
        at += 12 + key_size + value_size
        if len(key) < 0x21 or len(value) < 8:
            break
        if struct.unpack_from('<Q', key)[0] == SWITCH_TITLE and key[0x20] == 1:
            number = struct.unpack_from('<Q', value)[0]
            out += slots_in(base / 'user' / 'save' / f'{number:016x}' / '0', 'Ryujinx')
    return out


def yuzu(data, name):
    out = []
    for title in Path(data).glob(f'nand/user/save/0000000000000000/*/{SWITCH_TITLE:016X}'):
        out += slots_in(title, name)
    return out


def fastball(install):
    """The Switch port keeps the game's own files: profile/save/<user>/<save>."""
    out = []
    for user in Path(install).glob('profile/save/*'):
        out += slots_in(user, 'Fastball')
    return out


def usual_places():
    """The emulators' data folders, without a search."""
    out = []
    roaming = Path(os.environ.get('APPDATA') or Path.home() / 'AppData' / 'Roaming')
    try:
        folders = [Path(e.path) for e in os.scandir(roaming) if e.is_dir()]
    except OSError:
        folders = []
    for folder in folders:
        if 'ryujinx' in folder.name.lower():
            out += ryujinx(folder)
        for name in YUZU_FAMILY:
            if name in folder.name.lower():
                out += yuzu(folder, name) or yuzu(folder / name, name)
    return out


def from_folder(folder):
    """The saves in a folder the player picked: an emulator's data folder, a Fastball folder, or the saves' own."""
    folder = Path(folder)
    if SLOT.fullmatch(folder.name) and read_slot(folder, 'Folder'):
        return [read_slot(folder, 'Folder')]
    found = ryujinx(folder) or ryujinx(folder / 'portable') or fastball(folder) or fastball(folder / 'MLBTS') or \
        yuzu(folder, 'yuzu') or yuzu(folder / 'user', 'yuzu')
    if found:
        return found
    seen = {}
    steps = detect.walk(folder, 6, seen, time.monotonic() + 10)
    for place, names in steps:
        if any(SLOT.fullmatch(n.upper()) for n in names):
            found += slots_in(place, 'Folder')
    return found


def installed(game):
    """{id: folder} of the saves the PS5 game has."""
    try:
        return {e.name.upper(): Path(e.path) for e in os.scandir(Path(game) / layout.SAVES) if SLOT.fullmatch(e.name)}
    except OSError:
        return {}


def arrange(found, game):
    """The saves to show, newest copy of each first. state: new, here (the PS5 game has a save of that id), older (a
    newer copy of the same save was found elsewhere)."""
    have, out, seen = installed(game), [], set()
    paths = set()
    for slot in sorted(found, key=lambda s: -s['time']):
        key = os.path.normcase(slot['path'])
        if key in paths:
            continue
        paths.add(key)
        state = 'older' if slot['id'] in seen else 'here' if slot['id'] in have else 'new'
        seen.add(slot['id'])
        out.append({**slot, 'state': state})
    return out


# ---- writing ----------------------------------------------------------------------------------------------------------

def convert(source, folder):
    """A copy of the Switch save in source as a PS5 save in folder (new)."""
    source = Path(source)
    info = (source / 'SAVEINFO').read_bytes()
    if len(info) != SAVEINFO_SIZE or b'\0' not in info[:TITLE_SIZE]:
        raise Failure(f'The save {source.name} has a label this version of FastballX does not know.')
    chunks = sorted(p for p in source.iterdir() if re.fullmatch(r'SAVE_[0-9]{3}', p.name))
    if not chunks or chunks[0].name != 'SAVE_000':
        raise Failure(f'The save {source.name} is incomplete: SAVE_000 is missing.')
    folder.mkdir()
    (folder / 'TITLE').write_bytes(info[:info.index(b'\0') + 1])
    (folder / 'META').write_bytes(info[META_AT:])
    for chunk in chunks:
        shutil.copyfile(chunk, folder / chunk.name)
        if (folder / chunk.name).stat().st_size != chunk.stat().st_size:
            raise Failure(f'The save {source.name} changed while it was copied. Close the other game and try again.')


def transfer(sources, game, replace=False):
    """Converts the saves in sources (folders) into the PS5 game's. All are prepared first: when one fails, none is
    transferred. Returns [(id, replaced)]."""
    sources = [Path(s) for s in sources]
    ids = [s.name.upper() for s in sources]
    if not sources:
        raise Failure('No save was chosen.')
    if any(not SLOT.fullmatch(i) for i in ids):
        raise Failure('Only Road to the Show and Franchise saves can be transferred.')
    if len(set(ids)) != len(ids):
        raise Failure('Two of the chosen saves are copies of the same one. Choose one of them.')
    target = Path(game) / layout.SAVES
    have = installed(game)
    clash = [i for i in ids if i in have]
    if clash and not replace:
        raise Failure('The PS5 game already has ' + ', '.join(clash) + '. Nothing was transferred.')
    target.mkdir(parents=True, exist_ok=True)
    kept, done = None, []
    # Beside the saves' folder, not in it: the game never sees a save that is not whole
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='switch-import-') as tmp:
        for source, ident in zip(sources, ids):
            convert(source, Path(tmp) / ident)
        for ident in ids:
            if ident in have:
                kept = kept or new_folder(layout.BACKUPS, 'replaced')
                shutil.copytree(have[ident], kept / ident)
                have[ident].rename(Path(tmp) / f'old-{ident}')
            try:
                (Path(tmp) / ident).rename(target / ident)
            except OSError:
                if ident in have:
                    (Path(tmp) / f'old-{ident}').rename(have[ident])
                raise
            done.append((ident, ident in have))
    return done


def new_folder(parent, name):
    parent.mkdir(parents=True, exist_ok=True)
    folder = parent / time.strftime(f'{name}-%Y%m%d-%H%M%S')
    folder.mkdir(exist_ok=True)
    return folder


def backup(game, keep=20):
    """All of the PS5 game's saves in one zip in backups/; its path."""
    saves = Path(game) / layout.SAVES.parts[0]
    files = [p for p in saves.rglob('*') if p.is_file()] if saves.is_dir() else []
    if not files:
        raise Failure('There are no saves to back up yet.')
    layout.BACKUPS.mkdir(parents=True, exist_ok=True)
    path = layout.BACKUPS / time.strftime('saves-%Y%m%d-%H%M%S.zip')
    part = path.with_suffix('.part')
    with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, p.relative_to(saves.parent).as_posix())
    part.replace(path)
    for old in sorted(layout.BACKUPS.glob('saves-*.zip'))[:-keep]:
        old.unlink(missing_ok=True)
    return path
