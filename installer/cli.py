"""The launcher's commands, usable from a terminal too: engine\\python\\python.exe -m installer <command> --help

    state                      the install, this PC's checks                       -> done {installed, record, checks, ...}
    find                       searches the disks                                  -> game {...}*, saves {slots}*, done
    look FOLDER                the game in a folder the player picked              -> done {game}
    install --game FOLDER      builds the game (steps.py); again to repair it      -> progress*, done {record}
    play [--resolution N]      starts the game and waits for its end               -> started, ended
    saves [--from FOLDER]      Switch saves in the usual places, or in FOLDER      -> done {slots}
    transfer SAVE... [--replace]   converts Switch saves into the PS5 game's       -> done {transferred, replaced}
    backup                     the PS5 game's saves in one zip                     -> done {path}
    report                     logs and facts for a bug report, in one zip         -> done {path}
    shortcut                   a desktop shortcut to FastballX.exe                 -> done
    diamond-dynasty [--from FOLDER]    fetches the cards and turns it on       -> progress*, done {cards, pictures, failed}
    clear-cache, remove        the shader cache; the built game (saves stay)       -> done
    check-update, update --wait PID   GitHub's newest release                      -> done {version, newer, back, ...}
        --nightly              with both: or the newest nightly build, if that is newer
"""
import argparse
import os
import subprocess
import sys
import traceback
from pathlib import Path

from . import detect, diamond, events, files, layout, play, report, saves, steps, system, update
from .events import Failure, emit


def cmd_state(a):
    data = steps.record(a.dest)
    game = detect.identify(data['game']) if data else None
    emit('done', release=layout.release(), installed=bool(data), record=data or {}, game=game or {},
         outdated=bool(data) and data.get('release') != layout.release(),
         saves=len(saves.installed(a.dest)), checks=system.checks(a.dest), missing=layout.missing(),
         diamond=diamond.state(a.dest),
         running=files.running(layout.EXE))


def cmd_find(a):
    found = []

    def switch(kind, folder):
        found.extend(saves.fastball(folder) if kind == 'Fastball' else saves.ryujinx(folder))
        emit('saves', slots=saves.arrange(found, a.dest))
    found.extend(saves.usual_places())
    emit('saves', slots=saves.arrange(found, a.dest))
    everything = detect.search(lambda game: emit('game', **{'game': game}), switch)
    emit('done', complete=everything)


def cmd_look(a):
    game = detect.resolve(a.folder)
    if not game:
        raise Failure('There is no PS5 game in that folder. Choose the folder that holds eboot.bin and sce_sys.')
    emit('done', game=game)


def cmd_install(a):
    emit('done', record=steps.install(a.game, a.dest))


def cmd_play(a):
    play.play(a.dest, a.resolution)


def cmd_saves(a):
    found = saves.from_folder(a.source) if a.source else saves.usual_places()
    if a.source and not found:
        raise Failure('No Road to the Show or Franchise save of MLB The Show 26 for Switch was found in that folder.')
    emit('done', slots=saves.arrange(found, a.dest))


def cmd_transfer(a):
    if files.running(layout.EXE) or files.running('mlb.exe') or files.running('Ryujinx.exe'):
        raise Failure('Close the game and the emulator first, so that no save changes while it is copied.')
    done = saves.transfer(a.save, a.dest, a.replace)
    emit('done', transferred=len(done), replaced=sum(r for _, r in done))


def cmd_backup(a):
    if files.running(layout.EXE):
        raise Failure('The game is running. Close it first.')
    emit('done', path=str(saves.backup(a.dest)))


def cmd_report(a):
    emit('done', path=str(report.make(a.dest)))


def cmd_shortcut(a):
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) "
              "'FastballX.lnk')); $s.TargetPath = $env:FBX_TARGET; $s.WorkingDirectory = $env:FBX_FOLDER; "
              "$s.Description = 'MLB The Show 26'; $s.Save()")
    env = {**os.environ, 'FBX_TARGET': str(layout.ROOT / 'FastballX.exe'), 'FBX_FOLDER': str(layout.ROOT)}
    r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script], env=env, capture_output=True,
                       text=True, errors='replace', timeout=60, creationflags=files.NO_WINDOW)
    if r.returncode != 0:
        events.log(r.stderr)
        raise Failure('Windows did not create the shortcut.')
    emit('done')


def cmd_diamond_dynasty(a):
    emit('done', **diamond.setup(a.dest, a.source))


def cmd_clear_cache(a):
    steps.clear_cache(a.dest)
    emit('done')


def cmd_remove(a):
    steps.remove(a.dest)
    emit('done')


def cmd_check_update(a):
    info = update.latest(a.nightly) or {}
    version = info.get('version', '')
    emit('done', version=version, size=info.get('size', 0), page=info.get('page', ''),
         newer=update.offered(version, layout.release(), a.nightly), back=update.back(version, layout.release(), a.nightly))


def cmd_update(a):
    info = update.latest(a.nightly)
    if not info or not update.offered(info['version'], layout.release(), a.nightly):
        raise Failure('This is already the newest version.')
    if files.running(layout.EXE):
        raise Failure('The game is running. Close it first.')
    folder = update.download(info)
    update.start_apply(folder, a.wait)
    emit('done', version=info['version'])


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m installer', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dest', type=Path, default=layout.GAME, help='the install folder (default: game)')
    sub = ap.add_subparsers(dest='command', required=True)
    commands = {}

    def command(name, fn):
        commands[name] = fn
        return sub.add_parser(name)
    command('state', cmd_state)
    command('find', cmd_find)
    command('look', cmd_look).add_argument('folder', type=Path)
    command('install', cmd_install).add_argument('--game', type=Path, required=True)
    command('play', cmd_play).add_argument('--resolution', choices=list(play.RESOLUTIONS), default=play.DEFAULT_RESOLUTION)
    command('saves', cmd_saves).add_argument('--from', dest='source', type=Path)
    p = command('transfer', cmd_transfer)
    p.add_argument('save', nargs='+', type=Path)
    p.add_argument('--replace', action='store_true')
    command('backup', cmd_backup)
    command('report', cmd_report)
    command('shortcut', cmd_shortcut)
    command('diamond-dynasty', cmd_diamond_dynasty).add_argument('--from', dest='source', type=Path)
    command('clear-cache', cmd_clear_cache)
    command('remove', cmd_remove)
    command('check-update', cmd_check_update).add_argument('--nightly', action='store_true')
    p = command('update', cmd_update)
    p.add_argument('--nightly', action='store_true')
    p.add_argument('--wait', type=int, default=0)
    a = ap.parse_args(argv)
    if a.command not in ('state', 'saves', 'look'):
        events.open_log(layout.LOGS, a.command)
    try:
        commands[a.command](a)
        return 0
    except Failure as e:
        emit('error', text=str(e))
    except KeyboardInterrupt:
        emit('error', text='Stopped.')
    except Exception as e:   # noqa: BLE001 (a bug or a disk error: the log has the whole story)
        events.log(traceback.format_exc())
        emit('error', text=f'{type(e).__name__}: {e}. The details are in the logs folder.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
