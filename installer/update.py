"""Updating FastballX in its own folder, from its GitHub releases. After Fastball's installer/update.py.

latest() asks GitHub for the newest release (one small request, nothing about the player in it). A player who turned on
nightly builds gets the newest of the releases and the pre-releases: a nightly is a pre-release on GitHub, which its
"latest release" leaves out, named 0.1.3-nightly.20261231 on the way to 0.1.3 and older than it. download() fetches
FastballX-<version>-windows.zip, checks it against the SHA-256 GitHub lists for it and unpacks it into .update/.
start_apply() starts that release's own Python on apply(), and the launcher quits: apply() waits for its end, moves the
new release's files over the old ones (which go to .update/old-<time>/ and come back if anything fails) and starts the new
launcher, which rebuilds the game when the release asks for it. The game, saves, settings and backups are not touched:
only what a release holds (layout.RELEASE_ENTRIES) is moved.

    python -m installer.update --apply NEW --root ROOT [--wait PID]
"""
import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import files, layout
from .events import Failure, progress

REPO = 'sam110411/fastballx'
API = f'https://api.github.com/repos/{REPO}/releases'
VERSION = r'\d+(?:\.\d+)*(?:-nightly(?:\.\d+)+)?'
ASSET = re.compile(rf'^FastballX-({VERSION})-windows\.zip$')
HEADERS = {'User-Agent': 'FastballX', 'Accept': 'application/vnd.github+json'}
DETACHED = 0x00000008


def version_key(v):
    """Something to compare: '0.1.10+abc' -> ((0, 1, 10), (1,)), '0.1.10-nightly.20261231' -> ((0, 1, 10), (0, 20261231));
    None when there is no number."""
    m = re.match(rf'v?({VERSION})', (v or '').strip())
    if not m:
        return None
    number, _, build = m.group(1).partition('-nightly.')
    return tuple(int(x) for x in number.split('.')), (0, *(int(x) for x in build.split('.'))) if build else (1,)


def newer(a, b):
    ka, kb = version_key(a), version_key(b)
    return ka is not None and kb is not None and ka > kb


def is_nightly(v):
    key = version_key(v)
    return key is not None and key[1][0] == 0


def back(version, current, nightly):
    """Whether version is the way back from a nightly to the releases: the player turned nightly builds off."""
    return not nightly and is_nightly(current) and not is_nightly(version) and version_key(version) is not None and \
        not newer(version, current)


def offered(version, current, nightly):
    return newer(version, current) or back(version, current, nightly)


def described(release):
    """What latest() returns for one of GitHub's releases, or None when it holds no build of this program."""
    for asset in release.get('assets') or []:
        m, digest = ASSET.match(asset.get('name') or ''), asset.get('digest') or ''
        if m and asset.get('browser_download_url') and digest.startswith('sha256:'):
            return {'version': m.group(1), 'url': asset['browser_download_url'], 'size': int(asset.get('size') or 0),
                    'sha256': digest[7:].lower(), 'page': release.get('html_url') or f'https://github.com/{REPO}/releases'}
    return None


def latest(nightly=False, timeout=10):
    """{version, url, size, sha256, page} of the newest release, with nightly of the pre-releases too, or None."""
    url = f'{API}?per_page=30' if nightly else f'{API}/latest'
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=timeout,
                                    context=ssl.create_default_context()) as r:
            answer = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:   # no release yet
            return None
        raise Failure(f'GitHub answered with an error ({e.code}). Try again later.') from e
    except (OSError, ValueError) as e:
        raise Failure('GitHub could not be reached. Check the internet connection.') from e
    found = [described(release) for release in (answer if nightly else [answer]) if not release.get('draft')]
    found = [info for info in found if info and (nightly or not is_nightly(info['version']))]
    return max(found, key=lambda info: version_key(info['version']), default=None)


def ready(folder, version):
    try:
        return (folder / 'FastballX.exe').is_file() and (folder / 'engine' / 'python' / 'pythonw.exe').is_file() and \
            version_key((folder / 'VERSION').read_text(encoding='utf-8')) == version_key(version)
    except OSError:
        return False


def unpack(path, into):
    """The one folder in the zip, extracted; nothing may land outside into."""
    files.remove_tree(into)
    with zipfile.ZipFile(path) as z:
        items = z.infolist()
        tops = {i.filename.split('/', 1)[0] for i in items}
        for i in items:
            if i.filename.startswith('/') or '..' in i.filename.split('/') or ':' in i.filename or '\\' in i.filename:
                raise Failure('The download holds an unexpected path and was not used.')
        if len(tops) != 1:
            raise Failure('The download is not a FastballX release.')
        for n, i in enumerate(items):
            z.extract(i, into)
            if n % 32 == 0:
                progress('Unpacking the new version', 0.8 + 0.2 * n / len(items))
    return into / tops.pop()


def download(info):
    folder = layout.UPDATE / f'FastballX-{info["version"]}'
    if ready(folder, info['version']):
        return folder
    layout.UPDATE.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(layout.UPDATE).free < info['size'] * 5:
        raise Failure('There is not enough free space on this disk for the update.')
    part = layout.UPDATE / 'download.part'
    h, done = hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(urllib.request.Request(info['url'], headers={'User-Agent': HEADERS['User-Agent']}),
                                    timeout=60, context=ssl.create_default_context()) as r, open(part, 'wb') as f:
            total = int(r.headers.get('Content-Length') or info['size'] or 0)
            while block := r.read(1 << 20):
                f.write(block)
                h.update(block)
                done += len(block)
                progress(f'Downloading version {info["version"]}: {done >> 20} of {total >> 20} MB',
                         0.8 * done / total if total else -1)
        if h.hexdigest() != info['sha256']:
            raise Failure('The download is damaged: its checksum is not the one GitHub lists. Try again.')
        source = unpack(part, layout.UPDATE / 'unpacking')
        if not ready(source, info['version']):
            raise Failure('The download is not that version of FastballX.')
        files.remove_tree(folder)
        source.replace(folder)
    except OSError as e:
        raise Failure(f'The update could not be downloaded: {e}') from e
    finally:
        part.unlink(missing_ok=True)
        files.remove_tree(layout.UPDATE / 'unpacking')
    return folder


# ---- the swap ---------------------------------------------------------------------------------------------------------

def start_apply(new, wait):
    """The caller's launcher (process wait) must quit right after: until then its files cannot be replaced."""
    subprocess.Popen([str(Path(new) / 'engine' / 'python' / 'pythonw.exe'), '-I', '-m', 'installer.update', '--apply', str(new),
                      '--root', str(layout.ROOT), '--wait', str(wait)], cwd=str(new),
                     creationflags=DETACHED | files.NO_WINDOW, close_fds=True)


def wait_for(pid, timeout_ms=60000):
    if os.name != 'nt' or not pid:
        return
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    handle = k.OpenProcess(0x00100000, False, int(pid))   # SYNCHRONIZE
    if handle:
        k.WaitForSingleObject(ctypes.c_void_p(handle), timeout_ms)
        k.CloseHandle(ctypes.c_void_p(handle))


def retry(fn, tries=40):
    """fn again for up to 10 s while Windows refuses it: a virus scanner or Explorer may hold a file for a moment."""
    for i in range(tries):
        try:
            return fn()
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.25)


def entries(folder):
    """The release's parts below folder, engine/ by its own parts (this process runs from the new engine/python)."""
    out = [n for n in layout.RELEASE_ENTRIES if n != 'engine' and (folder / n).exists()]
    if (folder / 'engine').is_dir():
        out += [f'engine/{e.name}' for e in os.scandir(folder / 'engine')]
    return out


def apply(new, root, log=print):
    new, root = Path(new).resolve(), Path(root).resolve()
    trash = root / '.update' / time.strftime('old-%Y%m%d-%H%M%S')
    (trash / 'engine').mkdir(parents=True, exist_ok=True)
    (root / 'engine').mkdir(exist_ok=True)
    done = []   # (name, whether an old one was moved away), noted before the new one is put in its place
    try:
        # What the new release has, and parts of the old engine it no longer has (those only go away)
        for name in sorted(set(entries(new)) | {n for n in entries(root) if n.startswith('engine/')}):
            source, target = new / name, root / name
            had = target.exists()
            if had:
                retry(lambda: target.replace(trash / name))
            done.append((name, had))
            if name == 'engine/python':   # this process runs from it: a copy, not a move
                shutil.copytree(source, target)
            elif source.exists():
                retry(lambda: source.replace(target))
            log(f'update: {name}')
    except BaseException:
        log('update: failed, putting the old files back\n' + traceback.format_exc())
        for name, had in reversed(done):
            if (root / name).exists():
                files.remove_tree(root / name)
            if had:
                retry(lambda: (trash / name).replace(root / name))
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m installer.update')
    ap.add_argument('--apply', type=Path, required=True, help='the unpacked new release')
    ap.add_argument('--root', type=Path, required=True, help='the FastballX folder to update')
    ap.add_argument('--wait', type=int, help='the launcher process to wait for')
    a = ap.parse_args(argv)
    (a.root / 'logs').mkdir(parents=True, exist_ok=True)
    with open(a.root / 'logs' / time.strftime('update-%Y%m%d-%H%M%S.log'), 'w', encoding='utf-8') as f:
        def log(text):
            f.write(text + '\n')
            f.flush()
        wait_for(a.wait)
        ok = True
        try:
            apply(a.apply, a.root, log)
        except BaseException as e:   # noqa: BLE001 (told to the player; the old version is back in place)
            ok = False
            if os.name == 'nt':
                ctypes.windll.user32.MessageBoxW(None, f'The update could not be installed: {e}\n\nThe previous version is '
                                                 f'still in place. Details: {f.name}', 'FastballX', 0x10)
        subprocess.Popen([str(a.root / 'FastballX.exe')] + (['--updated'] if ok else []), cwd=str(a.root), close_fds=True)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
