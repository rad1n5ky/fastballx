"""The local online server, for a game that is to be signed in on this PC (engine patch 0013).

Off unless the player turned Diamond Dynasty on (MLB_DIAMOND_DYNASTY=1 in settings.ini, the launcher's page). The server is
Fastball's (tools/packages, with tools/equipment beside it: the list of Road to the Show's equipment), in engine/server;
FASTBALLX_SERVER names another folder, for its developers, and turns the server on by itself. The server listens on 127.0.0.1 only. It reads the game's files
through app0 and keeps its own in <install>/profile, which Tools > Remove the built game leaves alone. Rosters and
pictures of cards go to download0, where the game looks for what it has downloaded. The player's game copy is not
written to: the server runs with --read-only, and one without that option doesn't start.

The server's settings are lines of settings.ini, with the names of Fastball's mlb.cfg: MLB_DIAMOND_DYNASTY, MLB_DD_...
and MLB_NICKNAME, the player's name.

The game trusts a list of certificates inside its program. The list in the built mlb26.exe is replaced with the one
certificate the server made on this PC, so the game's own check of the server runs unchanged.
"""
import hashlib
import os
import subprocess
import sys
import threading
from pathlib import Path

from . import files, layout
from .events import log

SERVER_VARIABLE = 'FASTBALLX_SERVER'
SWITCH = 'MLB_DIAMOND_DYNASTY'
# The certificate list of 01.018.000: PEM text, a NUL after it (show26-pc, server/prepare_guest.py)
TRUST_LENGTH = 6863
TRUST_SHA256 = 'cd354ba3887ee7e779ccbdb4db8d39ea68767ff4bbcdc91ab8d08ea2903d464a'
PEM_HEAD, PEM_TAIL = b'-----BEGIN CERTIFICATE-----', b'-----END CERTIFICATE-----'
HOSTS = ('config.mlb.mlbtheshow.net', 'production.mlb.mlbtheshow.net', 'production.mlb26.mlbtheshow.net',
         's3.amazonaws.com', 'theshow-shared.s3.us-east-2.amazonaws.com')
GAME_PORT = 10000        # where the game looks for the service
READY_SECONDS = 30       # a first start makes the certificate's key
DATA = Path('profile') / 'offline-packages'
DOWNLOADS = 'download0'  # the engine's folder for what the game downloads (/download0): rosters, pictures of cards


def folder():
    """The server's folder, or None when this release has none."""
    value = os.environ.get(SERVER_VARIABLE)
    if value:
        return Path(value)
    return layout.SERVER if (layout.SERVER / 'server.py').is_file() else None


def wanted(dest):
    """Whether the player turned Diamond Dynasty on."""
    return files.ini_read(Path(dest) / 'settings.ini').get(SWITCH) == '1'


def is_list(region):
    """Whether these TRUST_LENGTH bytes are the game's list, or one certificate written over it before."""
    if hashlib.sha256(region).hexdigest() == TRUST_SHA256:
        return True
    text = region.rstrip(b'\0')
    return (len(text) < len(region) and text.startswith(PEM_HEAD) and text.rstrip().endswith(PEM_TAIL)
            and text.count(PEM_HEAD) == 1 and b'PRIVATE KEY' not in text)


def find_list(image):
    """The offset of the certificate list. The game's own list is looked for first; then one written by trust()."""
    for own in (False, True):
        at = image.find(PEM_HEAD)
        while at >= 0:
            region = image[at:at + TRUST_LENGTH]
            if len(region) == TRUST_LENGTH and image[at + TRUST_LENGTH:at + TRUST_LENGTH + 1] == b'\0':
                if (is_list(region) if own else hashlib.sha256(region).hexdigest() == TRUST_SHA256):
                    return at
            at = image.find(PEM_HEAD, at + 1)
    raise ValueError("the game's certificate list is not where it is expected")


def trust(exe, certificate):
    """Writes the server's certificate in place of the list in the built program. -> whether the file changed."""
    pem = Path(certificate).read_bytes().replace(b'\r\n', b'\n').strip() + b'\n'
    if len(pem) > TRUST_LENGTH or pem.count(PEM_HEAD) != 1 or b'PRIVATE KEY' in pem:
        raise ValueError('the server gave no single certificate')
    image = Path(exe).read_bytes()
    at = find_list(image)
    new = pem.ljust(TRUST_LENGTH, b'\0')
    if image[at:at + TRUST_LENGTH] == new:
        return False
    with open(exe, 'r+b') as f:
        f.seek(at)
        f.write(new)
    return True


class Server:
    """The running server. It ends when its standard input closes, so also when this process dies."""

    def __init__(self, server, dest):
        dest = Path(dest)
        if not (Path(server) / 'server.py').is_file():
            raise ValueError(f'no server.py in {server}')
        self.process = subprocess.Popen(
            [sys.executable, '-I', str(Path(server) / 'server.py'), '--child', '--read-only'], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=files.NO_WINDOW,
            env={**os.environ, 'DD_CONTENT': os.environ.get('DD_CONTENT') or str(layout.CONTENT)}
            if Path(server) == layout.SERVER else None)
        try:
            said = [f'romfs {dest / "app0"}', f'data {dest / DATA}', f'log {dest / "logs" / "packages-server.log"}',
                    f'cache {dest / DOWNLOADS}', 'start']
            self.process.stdin.write(''.join(line + '\n' for line in said).encode('utf-8'))
            self.process.stdin.flush()
            words = self._answer().split(' ', 2)
            if len(words) != 3 or words[0] != 'ready':
                raise ValueError(' '.join(words) or 'the server did not answer')
            self.port, self.certificate = int(words[1]), Path(words[2])
            self.name = files.ini_read(dest / 'settings.ini').get('MLB_NICKNAME')
        except (OSError, ValueError):
            self.close()
            raise

    def _answer(self):
        got = []
        reader = threading.Thread(target=lambda: got.append(self.process.stdout.readline()), daemon=True)
        reader.start()
        reader.join(READY_SECONDS)
        return got[0].decode('utf-8', 'replace').strip() if got else ''

    def environment(self):
        """The switches of engine patch 0013. The certificate's path is relative to the game's folder, its working
        directory: a full path may hold letters getenv cannot give. The engine takes a name of 3 to 16 letters, digits,
        - and _ and has its own for any other."""
        return {
            **({'APS5_LOCAL_NP_NAME': self.name} if self.name else {}),
            'APS5_NET_LOOPBACK_ONLY': '1', 'APS5_LOCAL_NP': '1', 'APS5_NET_LOOPBACK_HOSTS': ','.join(HOSTS),
            'APS5_NET_LOOPBACK_TCP_PORT_MAP': f'{GAME_PORT}:{self.port}',
            'APS5_NET_LOOPBACK_HTTPS_PORT': str(self.port), 'APS5_NET_LOOPBACK_CA': str(DATA / 'cert.pem'),
        }

    def close(self):
        try:
            self.process.stdin.close()
            self.process.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()
        self.process.stdout.close()


def start(dest, exe_name):
    """The server with the game trusting it, or None: when it is not asked for, or when something fails (the game then
    runs signed out, and the log says why)."""
    server_folder = folder()
    if not server_folder or not (os.environ.get(SERVER_VARIABLE) or wanted(dest)):
        return None
    server = None
    try:
        server = Server(server_folder, dest)
        trust(Path(dest) / exe_name, server.certificate)
    except (OSError, ValueError) as e:
        if server:
            server.close()
        log(f'the local server is off: {e}')
        return None
    log(f'the local server listens on 127.0.0.1:{server.port}')
    return server
