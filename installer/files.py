"""File work that must not go wrong next to the player's dump.

An install holds junctions into the dump (290 GB of data that is never copied). Whatever deletes something in an
install therefore goes through remove_tree(), which takes a link away and never looks behind it.
"""
import os
import re
import subprocess
from pathlib import Path

NO_WINDOW = 0x08000000 if os.name == 'nt' else 0


def is_link(path):
    return os.path.isjunction(path) or os.path.islink(path)


def remove_link(path):
    """Takes a junction or symbolic link away; its target stays as it is."""
    if os.path.isjunction(path):
        os.rmdir(path)   # removes the link itself, whatever it points to
    else:
        try:
            os.unlink(path)
        except PermissionError:   # a symbolic link to a folder
            os.rmdir(path)


def remove_tree(path):
    """Deletes a folder or file. Links inside are removed as links: nothing behind one is ever touched."""
    path = Path(path)
    if is_link(path):
        remove_link(path)
        return
    if not path.is_dir():
        path.unlink(missing_ok=True)
        return
    with os.scandir(path) as entries:
        names = [e.name for e in entries]
    for name in names:
        remove_tree(path / name)
    path.rmdir()


def filesystem(path):
    """The name of the file system that holds path ('NTFS', 'exFAT', ...), '' when Windows does not say."""
    if os.name != 'nt':
        return ''
    import ctypes
    p = Path(path).resolve()
    while not p.exists() and p.parent != p:
        p = p.parent
    k = ctypes.windll.kernel32
    volume, name = ctypes.create_unicode_buffer(1024), ctypes.create_unicode_buffer(64)
    if not k.GetVolumePathNameW(str(p), volume, 1024):
        return ''
    if not k.GetVolumeInformationW(volume, None, 0, None, None, None, name, 64):
        return ''
    return name.value


def drive_type(root):
    """GetDriveType's answer for 'X:\\': 2 removable, 3 fixed, 4 network, 5 disc; 0 elsewhere than Windows."""
    if os.name != 'nt':
        return 0
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(str(root))


def running(exe):
    """Whether a program of that file name runs."""
    if os.name != 'nt':
        return False
    try:
        out = subprocess.run(['tasklist', '/FI', f'IMAGENAME eq {exe}', '/FO', 'CSV', '/NH'], capture_output=True,
                             text=True, errors='replace', timeout=20, creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return exe.lower() in out.lower()


def ini_read(path):
    """KEY=VALUE lines, '#' comments: the format of settings.ini and launcher.ini."""
    out = {}
    try:
        for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
            m = re.match(r'([A-Za-z0-9_]+)=(.*)$', line.strip())
            if m:
                out[m.group(1)] = m.group(2).strip()
    except OSError:
        pass
    return out


def ini_write(path, values):
    """Sets keys of such a file, None takes one out; every other line stays as it is."""
    path = Path(path)
    data = path.read_bytes().decode('utf-8-sig', 'replace') if path.exists() else ''
    lines = [line for line in data.splitlines() if line.partition('=')[0].strip() not in values]
    lines += [f'{key}={value}' for key, value in values.items() if value is not None]
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + '.part')
    part.write_bytes(''.join(line + '\r\n' for line in lines).encode('utf-8'))
    part.replace(path)
