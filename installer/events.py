"""One JSON object per line on stdout, which the launcher reads, and readable lines in a log file.

Every event has "type". The commands' own events are described where they are made; common to all:

    progress   text, fraction (0..1 of the whole command, or -1 when it is not known)
    warning    text
    error      text: the command failed, for the player to read; always followed by the end of the program
    done       the command's result, last event of a command that worked
"""
import json
import sys
import threading
import time


class Failure(Exception):
    """Something the player can act on: its text is shown as it is, without a traceback."""


_lock = threading.Lock()
_log = None
_start = time.monotonic()


def open_log(folder, name, keep=10):
    """A log file for this command; the oldest ones of the same name go."""
    global _log
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for old in sorted(folder.glob(f'{name}-*.log'))[:-keep]:
            old.unlink(missing_ok=True)
        _log = open(folder / time.strftime(f'{name}-%Y%m%d-%H%M%S.log'), 'w', encoding='utf-8', buffering=1)
    except OSError:
        _log = None


def log(text):
    if _log:
        with _lock:
            _log.write(f'[{time.monotonic() - _start:8.2f}] {text}\n')


def emit(kind, **fields):
    line = json.dumps({'type': kind, **fields})
    with _lock:
        try:
            sys.stdout.write(line + '\n')
            sys.stdout.flush()
        except OSError:   # the launcher is gone; what runs (a game, an install) goes on
            pass
    log(line)


def progress(text, fraction=-1.0):
    emit('progress', text=text, fraction=round(float(fraction), 4))


def warning(text):
    emit('warning', text=text)
