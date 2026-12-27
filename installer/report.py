"""A zip a player can attach to a bug report: what the PC is, how the game was built, the end of the logs.

Only those: no saves, no game files, no shader cache. The Windows user's name and folder are taken out of every file.
Nothing is sent anywhere.
"""
import json
import os
import re
import time
import zipfile
from pathlib import Path

from . import layout, system
from .steps import record

TAIL = 4 << 20   # bytes of each log


def cleaner():
    """A function that takes the user's folder and name out of a text."""
    home = str(Path.home())
    swaps = []
    for form in {home, home.replace('\\', '/'), home.replace('\\', '\\\\')}:
        swaps.append((re.compile(re.escape(form), re.I), '<home>'))
    names = {os.environ.get('USERNAME', ''), Path.home().name, os.environ.get('COMPUTERNAME', '')}
    for name in sorted(names, key=len, reverse=True):
        if len(name) >= 3:
            swaps.append((re.compile(r'(?<![A-Za-z0-9])' + re.escape(name) + r'(?![A-Za-z0-9])', re.I), '<name>'))

    def clean(text):
        for pattern, to in swaps:
            text = pattern.sub(to, text)
        return text
    return clean


def make(dest):
    dest, clean = Path(dest), cleaner()
    layout.REPORTS.mkdir(parents=True, exist_ok=True)
    path = layout.REPORTS / time.strftime('FastballX-report-%Y%m%d-%H%M%S.zip')
    facts = {'release': layout.release(), 'checks': system.checks(dest), 'cards': system.graphics_cards(),
             'install': record(dest)}
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('system.json', clean(json.dumps(facts, indent=1)))
        logs = [dest / 'settings.ini', layout.ROOT / 'launcher.ini', *sorted((dest / 'logs').glob('*.log')),
                *sorted(layout.LOGS.glob('*.log'))[-6:]]
        for file in logs:
            try:
                with open(file, 'rb') as f:
                    f.seek(max(0, os.fstat(f.fileno()).st_size - TAIL))
                    text = f.read().decode('utf-8', 'replace')
            except OSError:
                continue
            z.writestr(f'{"setup" if file.parent == layout.LOGS else "game"}/{file.name}', clean(text))
    for old in sorted(layout.REPORTS.glob('FastballX-report-*.zip'))[:-5]:
        old.unlink(missing_ok=True)
    return path
