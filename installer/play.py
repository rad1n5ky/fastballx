"""Starting the game: the measured switches (engine/data/environment.json, made from tools/hybrid-env.cmd by
tools/make_release.py), the render resolution, the logs; then waiting for its end, to tell the player when it went wrong.

A variable the player set themself (KYTY_..., ASTROHYBRID_..., APS5_...) wins over the file.
"""
import json
import os
import re
import struct
import subprocess
import time
from pathlib import Path

from . import files, layout, online, system
from .events import Failure, emit, log
from .steps import record

# The game's own render sizes. Its table has nine rows; every row gets the chosen size (patches-<version>.toml says why)
RESOLUTIONS = {'1080': (1920, 1080), '1440': (2560, 1440), '1800': (3200, 1800), '2160': (3840, 2160)}
DEFAULT_RESOLUTION = '1080'
PRIORITIES = {'normal': 0x20, 'abovenormal': 0x8000}


def section_offset(image, rva):
    """The file offset of an address of the converted executable (PE)."""
    pe = struct.unpack_from('<I', image, 0x3c)[0]
    if image[:2] != b'MZ' or image[pe:pe + 4] != b'PE\0\0':
        raise ValueError('not a Windows program')
    count, optional = struct.unpack_from('<H', image, pe + 6)[0], struct.unpack_from('<H', image, pe + 20)[0]
    for i in range(count):
        size, address, raw_size, raw = struct.unpack_from('<IIII', image, pe + 24 + optional + i * 40 + 8)
        if address <= rva < address + raw_size:
            return raw + rva - address
    raise ValueError('address outside the program')


def set_resolution(dest, choice):
    """Writes the chosen size into mlb26.exe where the relinker says it put the table (mlb26.patches.toml). Every value
    there must be a size this file knows before anything is written."""
    width, height = RESOLUTIONS.get(choice, RESOLUTIONS[DEFAULT_RESOLUTION])
    exe, table = Path(dest) / layout.EXE, Path(dest) / 'mlb26.patches.toml'
    text = table.read_text(encoding='utf-8')
    places = re.findall(r'name = "render_size_\d_(width|height)"\s.*?output_rva = (0x[0-9a-fA-F]+|\d+)', text, re.S)
    if len(places) != 18:
        raise ValueError(f'{len(places)} render size entries')
    with open(exe, 'r+b') as f:
        image = f.read(1 << 16)
        writes = []
        for kind, rva in places:
            at = section_offset(image, int(rva, 0))
            f.seek(at)
            now = struct.unpack('<I', f.read(4))[0]
            if now not in {size[kind == 'height'] for size in RESOLUTIONS.values()}:
                raise ValueError(f'{now} is no render {kind}')
            want = height if kind == 'height' else width
            if now != want:
                writes.append((at, want))
        for at, want in writes:
            f.seek(at)
            f.write(struct.pack('<I', want))
    log(f'render size {width}x{height}: {len(writes)} values changed')


def environment(dest):
    env = {k: v for k, v in json.loads(layout.ENVIRONMENT.read_text(encoding='utf-8')).items()}
    priority = PRIORITIES.get(env.pop('FASTBALLX_PRIORITY', 'normal'), PRIORITIES['normal'])
    env['ANYPS5_LOG_FILE'] = r'logs\anyps5.log'   # from the game's folder: a full path may hold letters getenv cannot give
    return {**env, **os.environ}, priority


REASONS = (   # what the logs say, what the player reads
    (rb'VK_ERROR_DEVICE_LOST|ErrorDeviceLost|device lost', 'The graphics driver stopped answering. Update it, and take any '
     'overclock of the graphics card away.'),
    (rb'VK_ERROR_OUT_OF_DEVICE_MEMORY|ErrorOutOfDeviceMemory', 'The graphics card ran out of memory. Choose a lower render '
     'resolution and close other games and browsers.'),
    (rb'VK_ERROR_OUT_OF_HOST_MEMORY|bad_alloc|ErrorOutOfHostMemory', 'Windows ran out of memory. Close other programs, and '
     'let Windows manage the size of the page file.'),
    (rb'VK_ERROR_INCOMPATIBLE_DRIVER|ErrorFeatureNotPresent|ErrorExtensionNotPresent', 'The graphics driver lacks something '
     'the game needs. Install the newest one.'),
)


def tail(path, size=1 << 18):
    try:
        with open(path, 'rb') as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - size))
            return f.read()
    except OSError:
        return b''


def reason(dest, code):
    if code in (0xc0000135, 0xc000007b):   # a DLL is not there, or Windows refuses it
        return ('Windows could not load one of the game\'s libraries. An antivirus may have removed it: allow this folder '
                'there, then use Tools > Repair.')
    text = b''.join(tail(Path(dest) / 'logs' / n) for n in ('stderr.log', 'stdout.log', 'anyps5.log'))
    return next((words for pattern, words in REASONS if re.search(pattern, text, re.I)), '')


def play(dest, resolution=DEFAULT_RESOLUTION):
    """Events: started (pid), then ended (code, seconds, ok, text)."""
    dest = Path(dest)
    data = record(dest)
    if not data:
        raise Failure('The game is not installed yet, or its last install did not finish.')
    if files.running(layout.EXE):
        raise Failure('The game is already running.')
    if not (dest / 'app0' / 'CROSS').is_dir() or not os.path.exists(os.path.realpath(dest / 'app0' / 'CROSS')):
        raise Failure(f'The game files are no longer in {data.get("game", "their folder")}. Connect that disk, or choose the '
                      'folder they are in now.')
    if data.get('amd_code') and not system.runs_amd_code():
        raise Failure('The game was built on a PC with an AMD processor, and this one has another. Use Tools > Repair to build '
                      'it for this PC.')
    try:
        set_resolution(dest, resolution)
    except (OSError, ValueError) as e:
        raise Failure(f'The render resolution could not be set ({e}). Repair the install.') from e
    env, priority = environment(dest)
    logs = dest / 'logs'
    logs.mkdir(exist_ok=True)
    for name in ('anyps5', 'stdout', 'stderr'):   # the run before this one stays readable
        try:
            os.replace(logs / f'{name}.log', logs / f'{name}.previous.log')
        except OSError:
            pass
    server = online.start(dest, layout.EXE)
    if server:
        env = {**env, **server.environment()}
    begun = time.monotonic()
    try:
        with open(logs / 'stdout.log', 'wb') as out, open(logs / 'stderr.log', 'wb') as err:
            try:
                game = subprocess.Popen([str(dest / layout.EXE)], cwd=str(dest), env=env, stdout=out, stderr=err,
                                        stdin=subprocess.DEVNULL, creationflags=files.NO_WINDOW | priority)
            except OSError as e:
                raise Failure(f'The game could not start: {e}') from e
            emit('started', pid=game.pid)
            code = game.wait() & 0xffffffff
    finally:
        if server:
            server.close()
    seconds = round(time.monotonic() - begun)
    ok = code == 0
    emit('ended', code=f'{code:#x}', seconds=seconds, ok=ok, text='' if ok else reason(dest, code))
    return ok
