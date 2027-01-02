"""Where everything is in the folder the player unpacked (docs/release.md, "Release layout").

    FastballX.exe           the launcher
    engine/python/          runs this package
    engine/installer/       this package
    engine/tools/           relinker.exe, unwrap_self.py (AnyPS5), make_run.py
    engine/runtime/         kyty_gpu.dll, kyty_gpu_host.dll, xbox-buttons.pack
    engine/runtime/libs/    AnyPS5's system libraries and the three forwarders to kyty_gpu.dll
    engine/server/          the local server of Diamond Dynasty: packages/ and equipment/ of Fastball (tools/setup_server.sh)
    engine/data/            expected-<version>.json, patches-<version>.toml, environment.json
    VERSION                 the release, one line
    game/                   the install (created): mlb26.exe, app0/, libs/, _sd/ (saves), settings.ini, logs/
    content/                Diamond Dynasty's cards and pictures, when the player set it up (diamond.py)
    logs/                   the setup's logs (created)
    backups/, reports/      save backups and problem reports (created when asked for)
    launcher.ini            the launcher's own memory (created)
"""
from pathlib import Path

GAME_VERSION = '01.018.000'
TITLE_ID = 'PPSA30630'

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parent
TOOLS = ENGINE / 'tools'
RUNTIME = ENGINE / 'runtime'
LIBS = RUNTIME / 'libs'
SERVER = ENGINE / 'server' / 'packages'
DATA = ENGINE / 'data'
EXPECTED = DATA / f'expected-{GAME_VERSION}.json'
PATCHES = DATA / f'patches-{GAME_VERSION}.toml'
ENVIRONMENT = DATA / 'environment.json'

GAME = ROOT / 'game'
CONTENT = ROOT / 'content'
LOGS = ROOT / 'logs'
BACKUPS = ROOT / 'backups'
REPORTS = ROOT / 'reports'
UPDATE = ROOT / '.update'

EXE = 'mlb26.exe'
RECORD = 'fastballx-install.json'   # in the install folder, written when an install is complete
SAVES = Path('_sd') / 'savedata'    # below the install folder

# What a release holds at its top level: an update replaces these and nothing else (update.py).
RELEASE_ENTRIES = ('FastballX.exe', 'engine', 'licenses', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'README.txt', 'VERSION')


def release():
    try:
        return (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
    except OSError:
        return '0.0.0-dev'


def missing():
    """What the setup needs of the release and does not find: an incomplete unpack, or a virus scanner."""
    need = [TOOLS / 'relinker.exe', TOOLS / 'unwrap_self.py', TOOLS / 'make_run.py', RUNTIME / 'kyty_gpu.dll',
            RUNTIME / 'kyty_gpu_host.dll', RUNTIME / 'xbox-buttons.pack', LIBS / 'libwinpthread-1.dll', LIBS / 'libkernel.prx',
            LIBS / 'libSceAgc.prx', LIBS / 'libSceAgcDriver.prx', LIBS / 'libSceVideoOut.prx', EXPECTED, PATCHES, ENVIRONMENT]
    return [str(p.relative_to(ROOT)) for p in need if not p.is_file()]
