"""Tests of the launcher's setup (installer/) with made-up files: py -3 -I tools/test_installer.py

No game file, no network, a few KB in the temp folder. What needs the real game (building it, starting it) is in
docs/release.md, "Before publishing".
"""
import io
import json
import os
import struct
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from installer import detect, files, layout, play, report, saves, steps, system, update  # noqa: E402
from installer.events import Failure  # noqa: E402

A, B = 'CARR0000000011111111', 'FRAN0000000022222222'


def switch_save(folder, title='A Player, July 27, 2028', data=b'x' * 100, when=1_700_000_000):
    folder.mkdir(parents=True)
    (folder / 'SAVEINFO').write_bytes(title.encode().ljust(128, b'\0') + bytes(range(8)) + bytes(range(100, 132)))
    (folder / 'SAVE_000').write_bytes(data)
    os.utime(folder / 'SAVE_000', (when, when))
    return folder


def ryujinx_index(entries):
    out = struct.pack('<4sII', b'IMKV', 0, len(entries))
    for title, kind, number in entries:
        key = struct.pack('<Q24sB31x', title, b'', kind)
        out += struct.pack('<4sII', b'IMEN', len(key), 64) + key + struct.pack('<Q56x', number)
    return out


def game_folder(folder, version=layout.GAME_VERSION, title=layout.TITLE_ID):
    for name in (*detect.DATA_FOLDERS, 'PS5/SCE_SYS', 'PS5/DATA'):
        (folder / name).mkdir(parents=True, exist_ok=True)
    (folder / 'CROSS' / 'big.dat').write_text('precious')
    (folder / 'eboot.bin').write_bytes(b'eboot')
    (folder / 'sce_sys' / 'param.json').write_text(json.dumps({'titleId': title, 'contentVersion': version}))
    return folder


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.game = self.tmp / 'game'
        self.game.mkdir()
        for name in ('BACKUPS', 'REPORTS', 'LOGS', 'UPDATE'):
            patch = mock.patch.object(layout, name, self.tmp / name.lower())
            patch.start()
            self.addCleanup(patch.stop)


class Saves(Base):
    def test_convert(self):
        source = switch_save(self.tmp / 'sw' / A, data=b'game data')
        self.assertEqual(saves.transfer([source], self.game), [(A, False)])
        out = self.game / layout.SAVES / A
        self.assertEqual((out / 'TITLE').read_bytes(), b'A Player, July 27, 2028\0')
        self.assertEqual((out / 'META').read_bytes(), bytes(range(100, 132)))
        self.assertEqual((out / 'SAVE_000').read_bytes(), b'game data')
        self.assertEqual(sorted(p.name for p in (self.game / '_sd').iterdir()), ['savedata'])   # no temporary folder left
        self.assertEqual((source / 'SAVE_000').read_bytes(), b'game data')

    def test_existing_save_is_kept_or_backed_up(self):
        source = switch_save(self.tmp / 'sw' / A, data=b'new')
        mine = self.game / layout.SAVES / A
        mine.mkdir(parents=True)
        (mine / 'SAVE_000').write_bytes(b'mine')
        with self.assertRaises(Failure):
            saves.transfer([source], self.game)
        self.assertEqual((mine / 'SAVE_000').read_bytes(), b'mine')
        self.assertEqual(saves.transfer([source], self.game, replace=True), [(A, True)])
        self.assertEqual((mine / 'SAVE_000').read_bytes(), b'new')
        self.assertEqual(next(layout.BACKUPS.glob(f'replaced-*/{A}/SAVE_000')).read_bytes(), b'mine')

    def test_one_bad_save_stops_all(self):
        good, bad = switch_save(self.tmp / 'sw' / A), switch_save(self.tmp / 'sw' / B)
        (bad / 'SAVEINFO').write_bytes(b'short')
        with self.assertRaises(Failure):
            saves.transfer([good, bad], self.game)
        self.assertEqual(saves.installed(self.game), {})

    def test_two_copies_of_one_save(self):
        one, two = switch_save(self.tmp / '1' / A), switch_save(self.tmp / '2' / A)
        with self.assertRaises(Failure):
            saves.transfer([one, two], self.game)

    def test_ryujinx_reads_only_this_game(self):
        data = self.tmp / 'Ryujinx'
        index = data / 'bis/system/save/8000000000000000/0'
        index.mkdir(parents=True)
        (index / 'imkvdb.arc').write_bytes(ryujinx_index([(0x0100000000010000, 1, 1), (saves.SWITCH_TITLE, 1, 0x2a),
                                                          (saves.SWITCH_TITLE, 5, 3)]))
        switch_save(data / 'bis/user/save/0000000000000001/0' / B)
        switch_save(data / 'bis/user/save/000000000000002a/0' / A)
        switch_save(data / 'bis/user/save/0000000000000003/0' / B)
        self.assertEqual([s['id'] for s in saves.ryujinx(data)], [A])
        (index / 'imkvdb.arc').write_bytes(b'IMKV' + b'\xff' * 20)   # a damaged index finds nothing
        self.assertEqual(saves.ryujinx(data), [])

    def test_other_sources(self):
        switch_save(self.tmp / 'fb/profile/save' / ('0' * 32) / A)
        self.assertEqual([s['source'] for s in saves.from_folder(self.tmp / 'fb')], ['Fastball'])
        switch_save(self.tmp / 'yz/nand/user/save/0000000000000000' / ('1' * 32) / '0100AA7024094000' / B)
        self.assertEqual([s['id'] for s in saves.from_folder(self.tmp / 'yz')], [B])
        switch_save(self.tmp / 'plain/copy' / A)
        self.assertEqual([s['id'] for s in saves.from_folder(self.tmp / 'plain')], [A])

    def test_arrange(self):
        old = saves.read_slot(switch_save(self.tmp / '1' / A, when=1_600_000_000), 'x')
        new = saves.read_slot(switch_save(self.tmp / '2' / A, when=1_700_000_000), 'y')
        other = saves.read_slot(switch_save(self.tmp / '3' / B, when=1_500_000_000), 'z')
        (self.game / layout.SAVES / B).mkdir(parents=True)
        shown = saves.arrange([old, new, other, new], self.game)
        self.assertEqual([(s['source'], s['state']) for s in shown], [('y', 'new'), ('x', 'older'), ('z', 'here')])

    def test_backup(self):
        with self.assertRaises(Failure):
            saves.backup(self.game)
        saves.transfer([switch_save(self.tmp / 'sw' / A)], self.game)
        with zipfile.ZipFile(saves.backup(self.game)) as z:
            self.assertIn(f'_sd/savedata/{A}/SAVE_000', z.namelist())


class Finding(Base):
    def test_identify(self):
        self.assertTrue(detect.identify(game_folder(self.tmp / 'a'))['ok'])
        self.assertIn('01.017', detect.identify(game_folder(self.tmp / 'b', version='01.017.000'))['problem'])
        self.assertIn('another game', detect.identify(game_folder(self.tmp / 'c', title='PPSA00001'))['problem'])
        self.assertIsNone(detect.identify(self.tmp))

    def test_picked_folder_near_the_game(self):
        app = game_folder(self.tmp / 'dump' / 'PPSA30630-app')
        for picked in (app, app / 'CROSS', app.parent, app.parent.parent, app / 'eboot.bin'):
            self.assertEqual(detect.resolve(picked)['path'], str(app), picked)

    def test_search(self):
        app = game_folder(self.tmp / 'x' / 'y')
        (self.tmp / 'x' / 'half' / 'sce_sys').mkdir(parents=True)   # an eboot and little else is no game
        (self.tmp / 'x' / 'half' / 'eboot.bin').write_bytes(b'')
        (self.tmp / 'fast' / 'profile').mkdir(parents=True)
        (self.tmp / 'fast' / 'mlb.exe').write_bytes(b'')
        games, others = [], []
        with mock.patch.object(detect, 'places', lambda: [(self.tmp, 3), (self.tmp / 'x', 3)]):
            self.assertTrue(detect.search(games.append, lambda kind, folder: others.append((kind, folder))))
        self.assertEqual([g['path'] for g in games], [str(app)])
        self.assertEqual(others, [('Fastball', self.tmp / 'fast')])


@unittest.skipUnless(os.name == 'nt', 'Windows links')
class Links(Base):
    def setUp(self):
        super().setUp()
        import _winapi
        self.app = game_folder(self.tmp / 'dump')
        (self.game / 'app0' / 'PS5').mkdir(parents=True)
        self.junction = lambda target, link: _winapi.CreateJunction(str(target), str(link))
        self.junction(self.app / 'CROSS', self.game / 'app0' / 'CROSS')
        self.junction(self.app / 'PS5' / 'DATA', self.game / 'app0' / 'PS5' / 'DATA')

    def test_remove_never_follows_a_link(self):
        (self.game / 'mlb26.exe').write_bytes(b'')
        (self.game / '_sd').mkdir()
        with mock.patch.object(files, 'running', lambda exe: False):
            steps.remove(self.game)
        self.assertEqual((self.app / 'CROSS' / 'big.dat').read_text(), 'precious')
        self.assertTrue((self.app / 'PS5' / 'DATA').is_dir())
        self.assertEqual([p.name for p in self.game.iterdir()], ['_sd'])

    def test_a_moved_game_is_linked_again(self):
        other = game_folder(self.tmp / 'moved')
        steps.drop_other_links(self.game / 'app0', self.app)
        self.assertTrue(files.is_link(self.game / 'app0' / 'CROSS'))
        steps.drop_other_links(self.game / 'app0', other)
        self.assertFalse(os.path.lexists(self.game / 'app0' / 'CROSS'))
        self.assertFalse(os.path.lexists(self.game / 'app0' / 'PS5' / 'DATA'))
        self.assertEqual((self.app / 'CROSS' / 'big.dat').read_text(), 'precious')


class Resolution(Base):
    def program(self, width=1920, height=1080):
        """A tiny PE with one section (address 0x1000, file offset 0x400) and the table at its start."""
        image = bytearray(0x600)
        image[:2] = b'MZ'
        struct.pack_into('<I', image, 0x3c, 0x80)
        image[0x80:0x84] = b'PE\0\0'
        struct.pack_into('<H', image, 0x86, 1)
        struct.pack_into('<IIII', image, 0x80 + 24 + 8, 0x200, 0x1000, 0x200, 0x400)
        image[0x400:0x448] = struct.pack('<II', width, height) * 9
        (self.game / layout.EXE).write_bytes(image)
        text = 'format = 1\n'
        for i in range(9):
            for j, kind in enumerate(('width', 'height')):
                text += f'\n[[patch]]\nname = "render_size_{i}_{kind}"\ntarget = "eboot.elf"\nva = 0x1\noutput_rva = ' \
                        f'{0x1000 + i * 8 + j * 4:#x}\ntype = "u32"\n'
        (self.game / 'mlb26.patches.toml').write_text(text)

    def table(self):
        return struct.unpack_from('<18I', (self.game / layout.EXE).read_bytes(), 0x400)

    def test_set(self):
        self.program()
        play.set_resolution(self.game, '1440')
        self.assertEqual(self.table(), (2560, 1440) * 9)
        play.set_resolution(self.game, '1080')
        self.assertEqual(self.table(), (1920, 1080) * 9)

    def test_unknown_values_are_left_alone(self):
        self.program(width=1234)
        before = (self.game / layout.EXE).read_bytes()
        with self.assertRaises(ValueError):
            play.set_resolution(self.game, '1440')
        self.assertEqual((self.game / layout.EXE).read_bytes(), before)


class Update(Base):
    def release(self, name, version, extra=()):
        root = self.tmp / name
        for path in ('engine/python/pythonw.exe', 'engine/installer/a.py', 'FastballX.exe', 'licenses/x', *extra):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(version)
        (root / 'VERSION').write_text(version)
        return root

    def test_versions(self):
        self.assertTrue(update.newer('0.10.0', '0.9.1+abc'))
        self.assertFalse(update.newer('0.9.1', '0.9.1+abc'))
        self.assertFalse(update.newer(None, '1'))
        order = ['0.1.1', '0.1.2', '0.1.3-nightly.20261231', '0.1.3-nightly.20261231.2', '0.1.3-nightly.20270101', '0.1.3', '0.1.4']
        for older, later in zip(order, order[1:]):
            self.assertTrue(update.newer(later, older + '+abc1234'), (older, later))
            self.assertFalse(update.newer(older, later), (older, later))

    def test_who_is_offered_what(self):
        night, before = '0.1.3-nightly.20261231', '0.1.3-nightly.20261230'
        self.assertTrue(update.offered(night, '0.1.2', True))
        self.assertTrue(update.offered(night, before, True))
        self.assertFalse(update.offered('0.1.2', night, True))   # nothing newer: stays
        self.assertTrue(update.offered('0.1.3', night, True))    # the finished version follows its nightlies
        self.assertTrue(update.offered('0.1.3', night, False))
        self.assertFalse(update.back('0.1.3', night, False))
        self.assertTrue(update.back('0.1.2', night + '+abc', False))   # turned off: back to the newest release
        self.assertTrue(update.offered('0.1.2', night, False))
        self.assertFalse(update.offered('0.1.2', '0.1.2', False))
        self.assertFalse(update.offered('0.1.1', '0.1.2', False))      # never back between releases
        self.assertFalse(update.offered('', night, False))

    def test_the_channels(self):
        def release(version, **more):
            return {'html_url': 'page/' + version, 'assets': [
                {'name': f'FastballX-{version}-source.zip', 'digest': 'sha256:00', 'browser_download_url': 'no'},
                {'name': f'FastballX-{version}-windows.zip', 'digest': 'sha256:AB', 'browser_download_url': 'zip/' + version, 'size': 7}], **more}
        night = release('0.1.3-nightly.20261231', prerelease=True)
        listed = [release('0.1.4-nightly.20270102', draft=True), {'assets': []}, release('0.1.3-nightly.20261230', prerelease=True), night,
                  release('0.1.2'), release('0.1.1')]
        asked = []

        def answer(request, **_):
            asked.append(request.full_url)
            return io.BytesIO(json.dumps(release('0.1.2') if request.full_url.endswith('/latest') else listed).encode())
        with mock.patch.object(update.urllib.request, 'urlopen', answer):
            self.assertEqual(update.latest()['version'], '0.1.2')
            info = update.latest(nightly=True)
            self.assertEqual((info['version'], info['url'], info['sha256']), ('0.1.3-nightly.20261231', 'zip/0.1.3-nightly.20261231', 'ab'))
            listed.insert(0, release('0.1.3'))
            self.assertEqual(update.latest(nightly=True)['version'], '0.1.3')
        self.assertTrue(asked[0].endswith('/releases/latest') and '/releases?' in asked[1])

    def test_a_nightly_folder_is_recognised(self):
        folder = self.release('night', '0.1.3-nightly.20261231+abc1234')
        self.assertTrue(update.ready(folder, '0.1.3-nightly.20261231'))
        self.assertFalse(update.ready(folder, '0.1.3-nightly.20261230'))
        self.assertFalse(update.ready(folder, '0.1.3'))

    def test_apply_keeps_the_players_files(self):
        old = self.release('old', '1.0', extra=('engine/gone/x', 'game/_sd/save', 'launcher.ini'))
        new = self.release('new', '1.1', extra=('engine/fresh/x',))
        update.apply(new, old, log=lambda text: None)
        self.assertEqual((old / 'VERSION').read_text(), '1.1')
        self.assertEqual((old / 'engine/python/pythonw.exe').read_text(), '1.1')
        self.assertTrue((old / 'engine/fresh/x').is_file())
        self.assertFalse((old / 'engine/gone').exists())
        self.assertEqual((old / 'game/_sd/save').read_text(), '1.0')
        self.assertEqual((old / 'launcher.ini').read_text(), '1.0')

    def test_a_failed_update_puts_everything_back(self):
        old, new = self.release('old', '1.0'), self.release('new', '1.1')
        with mock.patch.object(update.shutil, 'copytree', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                update.apply(new, old, log=lambda text: None)
        for path in ('VERSION', 'FastballX.exe', 'engine/python/pythonw.exe', 'engine/installer/a.py', 'licenses/x'):
            self.assertEqual((old / path).read_text(), '1.0', path)

    def test_zip_stays_inside(self):
        bad = self.tmp / 'bad.zip'
        for name in ('FastballX/../../evil', '/evil', 'C:/evil'):
            with zipfile.ZipFile(bad, 'w') as z:
                z.writestr(name, 'x')
            with self.assertRaises(Failure), redirect_stdout(io.StringIO()):
                update.unpack(bad, self.tmp / 'into')
        self.assertFalse((self.tmp / 'evil').exists())


class Report(Base):
    def test_no_names(self):
        (self.game / 'logs').mkdir()
        home = str(Path.home())
        (self.game / 'logs' / 'anyps5.log').write_text(f'a {home}\\x\nb {home.replace(chr(92), "/")}/y\nc {Path.home().name}\n')
        with mock.patch.object(system, 'checks', lambda dest: []), mock.patch.object(system, 'graphics_cards', lambda: []):
            path = report.make(self.game)
        with zipfile.ZipFile(path) as z:
            text = z.read('game/anyps5.log').decode()
        self.assertNotIn(Path.home().name.lower(), text.lower())
        self.assertEqual(text.split()[1], '<home>\\x')


if __name__ == '__main__':
    unittest.main()
