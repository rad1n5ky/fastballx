"""Diamond Dynasty without a connection: what the local server (online.py) shows, fetched once from theshow.com.

    list       every card, from the site's public list; without it there is nothing to play with
    pictures   one picture a card, about half an hour the first time; then packed the way the game loads them
    items      the list of equipment and unlockables, and the pictures of the equipment
    check      the server once as the game will use it, with every picture put where the game looks

Everything goes to content/ beside game/, so an update or a new install leaves it alone. Running it again fetches only what
is missing, so it can be stopped at any time; it is also how new cards come in. The programs that fetch are the server's own
(Fastball's tools/packages). Of the player's copy of the game only names and pictures are read.

Somebody who has Diamond Dynasty in Fastball, the Switch port, has most of it already: take() copies it from there, with
the menu pictures that are newer than this version of the game.
"""
import io
import os
import re
import shutil
import sys
from pathlib import Path

from . import files, layout, online, steps
from .events import Failure, log, progress, warning

NEEDED = 3 << 30                # the pictures as they come, and packed
MOST = 400 * 1024               # the server hands out no menu picture above this as it is
MENU = ('COLLECT_', 'CONQUEST_', 'CPACK_', 'MINISEASONS_', 'MOM_', 'PACK_', 'VOUCHER_')
LIST = Path('PPSA30630') / 'cards' / 'items-mlb_card.json'
PACKED = Path('PPSA30630') / 'card-art' / 'packages'


def cards():
    """How many cards the downloaded list has; 0 without one."""
    try:
        return (layout.CONTENT / LIST).read_bytes().count(b'"uuid":')
    except OSError:
        return 0


def pictures():
    try:
        return sum(1 for e in os.scandir(layout.CONTENT / PACKED) if e.name.endswith('.zip'))
    except OSError:
        return 0


def state(dest):
    """For the launcher: whether this release can do it, what is there, and whether it is on."""
    return {'offered': online.folder() is not None, 'cards': cards(), 'pictures': pictures(), 'on': online.wanted(dest)}


# ---- from a Fastball install ------------------------------------------------------------------------------------------

def content_of(folder):
    """The downloads of a Fastball with Diamond Dynasty, from its folder or one just inside it, or None."""
    folder = Path(folder)
    near = [folder / 'packages' / 'content', folder / 'content', folder]
    return next((p for p in near if (p / LIST).is_file()), None)


def smaller(data):
    """The picture at a lower quality when it is too big to hand out, else as it is. None: it can't be read."""
    if len(data) <= MOST:
        return data
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as image:
            for part, quality in ((1, 85), (1, 75), (1, 60), (2, 80)):
                out = io.BytesIO()
                (image if part == 1 else image.resize((image.width // part, image.height // part))).save(out, 'WEBP',
                                                                                                         quality=quality)
                if out.tell() <= MOST:
                    return out.getvalue()
    except (ImportError, OSError, ValueError):
        pass
    return None


def put(data, target, when=None):
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + '.part')
    part.write_bytes(data)
    if when:
        os.utime(part, (when, when))
    os.replace(part, target)


def take(folder, dest):
    """Copies what a Fastball install has downloaded; newer files here stay. -> how many files."""
    source = content_of(folder)
    if not source:
        raise Failure('There are no Diamond Dynasty cards in that folder. Choose the folder of a Fastball that has Diamond '
                      'Dynasty set up, the one with mlb.exe in it.')
    if source.resolve() == layout.CONTENT.resolve():
        raise Failure('That is the folder FastballX keeps its own cards in. Choose the folder of Fastball.')
    todo = []
    for parent, _, names in os.walk(source):
        for name in names:
            path = Path(parent) / name
            target = layout.CONTENT / path.relative_to(source)
            if not name.endswith('.part') and not (target.exists() and target.stat().st_mtime >= path.stat().st_mtime - 2):
                todo.append((path, target))
    for i, (path, target) in enumerate(todo):
        if i % 50 == 0:
            progress(f'Copying the cards of Fastball: {i:,} of {len(todo):,}', 0.02 + 0.08 * i / len(todo))
        put(path.read_bytes(), target, path.stat().st_mtime)
    return len(todo) + menu_pictures(source, dest)


def menu_pictures(source, dest):
    """The newer pictures of the menus, out of that Fastball's game files."""
    theirs, ours = source.parents[1] / 'game' / 'romfs' / 'CROSS' / 'LIVE', Path(dest) / 'app0' / 'CROSS' / 'LIVE'
    if not theirs.is_dir() or not ours.is_dir():
        log(f'no newer menu pictures: {theirs} or {ours} is not there')
        return 0
    have, count = {name.upper() for name in os.listdir(ours)}, 0
    for path in sorted(theirs.iterdir()):
        name, target = path.name.upper(), layout.CONTENT / 'pictures' / f'{path.stem.upper()}.webp'
        if not name.startswith(MENU) or not name.endswith('.WEBP') or name in have or target.exists():
            continue
        data = smaller(path.read_bytes())
        if data:
            put(data, target)
            count += 1
    log(f'{count} newer menu pictures copied')
    return count


# ---- the setup --------------------------------------------------------------------------------------------------------

def counted(text, start, end):
    """Turns a program's lines "page 3/34", "pictures 120/3382" and "packed 250/3382" into progress between start and end."""
    def line(said):
        m = re.search(r'\b(?:page|pictures|packed) (\d+)/(\d+)', said)
        if m and int(m.group(2)):
            done, whole = int(m.group(1)), int(m.group(2))
            progress(f'{text}: {done:,} of {whole:,}', start + (end - start) * min(1.0, done / whole))
    return line


def setup(dest, fastball=None):
    """-> {'cards', 'pictures', 'failed'}: failed names what did not come; the game works without it."""
    dest = Path(dest)
    server = online.folder()
    if not server:
        raise Failure('This FastballX has no local server in it. Unpack the whole download again.')
    if not steps.record(dest):
        raise Failure('Install the game first.')
    if files.running(layout.EXE):
        raise Failure('The game is running. Close it first.')
    layout.CONTENT.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(layout.CONTENT).free < NEEDED:
        raise Failure(f'The cards and their pictures need {NEEDED >> 30} GB free on this disk.')
    environment, failed = {**os.environ, 'DD_CONTENT': str(layout.CONTENT)}, []

    def program(name, *arguments, **options):
        return steps.run([sys.executable, '-I', '-X', 'utf8', server / name, *arguments], server, options.pop('what'),
                         env=environment, **options)

    def fetch(what, text, name, *arguments, start, end):
        progress(text, start)
        try:
            program(name, *arguments, what=what, on_line=counted(text, start, end))
        except Failure as e:
            log(str(e))
            failed.append(what)

    if fastball:
        progress('Looking at the cards of Fastball', 0.01)
        take(fastball, dest)
    fetch('The card list', 'Card list from theshow.com', 'card_import26.py', start=0.1, end=0.12)
    if not cards():
        raise Failure('The card list could not be fetched from theshow.com. Check the connection and try again later.')
    fetch('The card pictures', 'Card pictures, half an hour the first time', 'card_art26.py', start=0.12, end=0.8)
    stats = dest / 'app0' / 'FRONTEND' / 'STATS'
    fetch('Packing the pictures', 'Packing the pictures', 'pack_card_art.py', stats, start=0.8, end=0.88)
    fetch('The equipment', 'Equipment from theshow.com', 'fetch_cosmetics.py', '--equipment', start=0.88, end=0.95)
    fetch('Matching the equipment', 'Matching the equipment', 'match_cosmetics.py', dest / 'app0', start=0.95, end=0.97)

    progress('Starting the server once', 0.97)
    before = files.ini_read(dest / 'settings.ini').get(online.SWITCH)
    files.ini_write(dest / 'settings.ini', {online.SWITCH: '1'})
    try:
        said = program('server.py', '--check', '--read-only', '--romfs', dest / 'app0', '--data', dest / online.DATA, '--log',
                       dest / 'logs' / 'packages-server.log', '--cache', dest / online.DOWNLOADS, what='The local server')
        if not re.search(r'Diamond Dynasty with \d+ cards', '\n'.join(said)):
            raise Failure('The local server started without Diamond Dynasty. game\\logs\\packages-server.log says why.')
    except Failure:
        files.ini_write(dest / 'settings.ini', {online.SWITCH: before})
        raise
    if failed:
        warning('Not everything came: ' + ', '.join(failed) + '. Look for new cards again later.')
    progress('Ready', 1.0)
    return {'cards': cards(), 'pictures': pictures(), 'failed': failed}
