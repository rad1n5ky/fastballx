"""Building the game from the player's own copy: five steps, a minute or so, under 1 GB.

    check    this PC and the game folder; the files the game is built from, by hash
    unwrap   the decrypted executable and its modules, out of their containers (AnyPS5's unwrap_self.py)
    files    game/app0: small folders copied, the big data folders linked (junctions) to the player's copy, which is
             only ever read; game/libs (tools/make_run.py)
    build    game/mlb26.exe: AnyPS5's relinker, with the patches of patches-<version>.toml
    finish   Kyty's GPU library; NVIDIA's DLSS and AMD's FSR, downloaded (upscalers.py; the game runs without them);
             the record of the install

The record (fastballx-install.json) is removed first and written last: an install without one is not finished. Running
the steps again repairs or updates an install; saves and settings are never touched.

Copies of the same game version differ by a few bytes from one console to the next. So an executable this file does not
know is built too: the relinker compares the original bytes at every place it patches and stops at the first that differs.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import files, layout, system, upscalers
from .detect import identify
from .events import Failure, log, progress

# (in the player's copy, among the unwrapped files): tools/expected.py's list
BUILT_FROM = (('eboot.bin', 'eboot.elf'), ('sce_module/libc.prx', 'sce_module/libc.prx'),
              ('PS5/SCE_MODULE/LIBC.PRX', 'PS5/SCE_MODULE/LIBC.PRX'),
              ('PS5/SCE_MODULE/LIBSCEJOBMANAGER.PRX', 'PS5/SCE_MODULE/LIBSCEJOBMANAGER.PRX'),
              ('PS5/SCE_MODULE/LIBSCENPCPPWEBAPI.PRX', 'PS5/SCE_MODULE/LIBSCENPCPPWEBAPI.PRX'))
# beside mlb26.exe, where the forwarders in libs/ and KYTY_TEXTURE_PACK look
RUNTIME_FILES = ('kyty_gpu.dll', 'kyty_gpu_host.dll', 'xbox-buttons.pack')
NO_WINDOW = files.NO_WINDOW


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def record(dest):
    """The finished install's record, or None."""
    try:
        data = json.loads((Path(dest) / layout.RECORD).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) and (Path(dest) / layout.EXE).is_file() else None
    except (OSError, ValueError):
        return None


def run(command, cwd, what, env=None, on_line=None):
    """A tool of the release; its output goes to the log, and line by line to on_line. Raises Failure with the tool's last
    words."""
    log('+ ' + ' '.join(str(c) for c in command))
    try:
        with subprocess.Popen([str(c) for c in command], cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace', env=env,
                              creationflags=NO_WINDOW) as p:
            lines = []
            for line in p.stdout:
                line = line.rstrip()
                if line:
                    lines.append(line)
                    log('  ' + line)
                    if on_line:
                        on_line(line)
        code = p.returncode
    except OSError as e:
        raise Failure(f'{what} could not start: {e}. A virus scanner may have removed a file of FastballX; unpack the '
                      'download again.') from e
    if code != 0:
        words = next((x for x in reversed(lines) if 'error' in x.lower() or 'FAIL' in x), lines[-1] if lines else '')
        raise Failure(f'{what} stopped (code {code}). {words}'.strip())
    return lines


def drop_other_links(app0, app):
    """Links of app0 that lead to another copy of the game (the player moved it or picked another) go; make_run.py
    then makes them again. Only links are removed."""
    for parent, original in ((app0, app), (app0 / 'PS5', app / 'PS5')):
        if not parent.is_dir() or files.is_link(parent):
            continue
        for entry in list(os.scandir(parent)):
            if files.is_link(entry.path) and os.path.normcase(os.path.realpath(entry.path)) != \
                    os.path.normcase(os.path.realpath(original / entry.name)):
                log(f'link to another place removed: {entry.path}')
                files.remove_link(entry.path)


def install(app, dest):
    app, dest = Path(app), Path(dest)
    started = time.monotonic()

    # ---- check
    progress('Checking this PC', 0.0)
    gone = layout.missing()
    if gone:
        raise Failure('FastballX is incomplete: ' + ', '.join(gone[:3]) + ' missing. Unpack the whole download again; if the '
                      'file disappears once more, a virus scanner removes it.')
    for c in system.checks(dest):
        log(f'{c["id"]}: {c["state"]}: {c["text"]}')
        if c['state'] == 'bad':
            raise Failure(c['text'])
    if files.running(layout.EXE):
        raise Failure('The game is running. Close it first.')
    game = identify(app)
    if not game:
        raise Failure('There is no PS5 game in that folder. Choose the folder that holds eboot.bin.')
    if not game['ok']:
        raise Failure(game['problem'])
    if app.resolve() == dest.resolve() or dest.resolve() in app.resolve().parents or app.resolve() in dest.resolve().parents:
        raise Failure('FastballX and the game folder must be separate: move FastballX out of the game\'s folder.')
    if files.drive_type(app.resolve().anchor) == 4 or str(app).startswith('\\\\'):
        raise Failure('The game is on a network drive. Copy it to a disk of this PC: the game reads its data all the time.')
    progress('Checking the game files', 0.03)
    expected = json.loads(layout.EXPECTED.read_text(encoding='utf-8'))['files']
    hashes = {}
    for i, (name, _) in enumerate(BUILT_FROM):
        if not (app / name).is_file():
            raise Failure(f'{name} is missing from the game folder.')
        hashes[name] = sha256(app / name)
        log(f'{name}: {"as expected" if hashes[name] == expected[name]["input"] else "differs from the copy known here"}')
        progress('Checking the game files', 0.03 + 0.05 * (i + 1) / len(BUILT_FROM))

    # ---- unwrap
    # FASTBALLX_ANY_PROCESSOR=1 builds the Intel form on an AMD processor too, to test it
    amd_code = system.runs_amd_code() and os.environ.get('FASTBALLX_ANY_PROCESSOR') != '1'
    dest.mkdir(parents=True, exist_ok=True)
    (dest / layout.RECORD).unlink(missing_ok=True)
    work = dest / 'build-temp'
    files.remove_tree(work)
    try:
        for i, (name, out) in enumerate(BUILT_FROM):
            progress('Unpacking the program', 0.08 + 0.12 * i / len(BUILT_FROM))
            try:
                run([sys.executable, '-I', '-X', 'utf8', layout.TOOLS / 'unwrap_self.py', app / name, work / out], work.parent,
                    'Unpacking ' + name)
            except Failure as e:
                raise Failure(f'{name} could not be read: this copy of the game is encrypted or damaged. FastballX needs a '
                              'decrypted copy.') from e

        # ---- files
        progress('Linking the game data', 0.2)
        drop_other_links(dest / 'app0', app)
        run([sys.executable, '-I', '-X', 'utf8', layout.TOOLS / 'make_run.py', '--app', app, '--run', dest, '--libs', layout.LIBS],
            dest, 'Linking the game data')

        # ---- build
        progress('Building the game for Windows', 0.4)
        convert = [] if amd_code else ['--to-intel']
        log(f'AMD-only instructions: {"kept" if amd_code else "converted for this processor"}')
        run([layout.TOOLS / 'relinker.exe', '--windows', '--registry', '--windows-diagnostics', '--frame-red-zone', *convert,
             '--patches', layout.PATCHES, '--sce-module-path', work, work / 'eboot.elf', dest / layout.EXE], dest, 'Building the game')
        if not (dest / layout.EXE).is_file():
            raise Failure('The game was built but is gone again: a virus scanner may have removed mlb26.exe. Allow the '
                          'FastballX folder in it and try again.')
    finally:
        files.remove_tree(work)

    # ---- finish
    progress('Finishing', 0.6)
    for name in RUNTIME_FILES:
        shutil.copy2(layout.RUNTIME / name, dest / name)
    cards = system.graphics_cards()
    upscalers.install(dest, [c['name'] for c in cards] if cards else None, 0.6, 0.99)
    (dest / 'logs').mkdir(exist_ok=True)
    data = {'release': layout.release(), 'version': layout.GAME_VERSION, 'game': str(app), 'eboot': hashes['eboot.bin'],
            'amd_code': amd_code, 'installed': int(time.time()), 'seconds': round(time.monotonic() - started, 1)}
    part = dest / (layout.RECORD + '.new')
    part.write_text(json.dumps(data, indent=1), encoding='utf-8')
    part.replace(dest / layout.RECORD)
    progress('Ready', 1.0)
    return data


# What an install makes and remove() takes away; saves (_sd, _trophy), settings.ini and logs stay
MADE = ('app0', 'libs', 'temp0', 'download0', 'data', 'devlog', '_PipelineCache', '_shims', 'tools', 'build-temp', layout.RECORD,
        'anyps5-recipe.json', 'anyps5-report.json', 'windows-diagnostics-imports.txt', *RUNTIME_FILES, *upscalers.NAMES)


def remove(dest):
    """Takes the built game away. The player's copy, saves and settings stay."""
    dest = Path(dest)
    if files.running(layout.EXE):
        raise Failure('The game is running. Close it first.')
    if not dest.is_dir():
        return
    (dest / layout.RECORD).unlink(missing_ok=True)
    for name in MADE:
        files.remove_tree(dest / name)
    for path in dest.glob('mlb26.*'):
        files.remove_tree(path)


def clear_cache(dest):
    """The shader cache: rebuilt at the next start."""
    if files.running(layout.EXE):
        raise Failure('The game is running. Close it first.')
    files.remove_tree(Path(dest) / '_PipelineCache')
