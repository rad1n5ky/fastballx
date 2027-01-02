"""installer/diamond.py with made-up programs in place of the server's: py -3 -I tools/test_diamond.py

No game file and no network. The server itself is tested where it is made (Fastball, tools/packages/tests).
"""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from installer import diamond, files, layout, online, steps  # noqa: E402
from installer.events import Failure  # noqa: E402

# Each program notes how it was called. A file <name>.fails beside it makes it fail.
PROGRAM = '''import json, os, sys
from pathlib import Path
me, content = Path(__file__), Path(os.environ['DD_CONTENT'])
with open(me.with_name('calls.txt'), 'a') as f:
    f.write(json.dumps([me.name, *sys.argv[1:]]) + '\\n')
if me.with_suffix('.fails').exists():
    sys.exit('error: no answer')
'''
LIST = '''cards = content / 'PPSA30630' / 'cards'
cards.mkdir(parents=True, exist_ok=True)
print('import: page 1/2')
print('import: page 2/2')
(cards / 'items-mlb_card.json').write_text(json.dumps([{'uuid': str(i)} for i in range(4423)]))
'''
PACK = '''packed = content / 'PPSA30630' / 'card-art' / 'packages'
packed.mkdir(parents=True, exist_ok=True)
for i in range(3):
    (packed / f'{i}.zip').write_bytes(b'')
print('packed 3/3')
'''
SERVER = '''print('the server works: 5 equipment items for the packs, ' + me.with_name('says.txt').read_text())
'''


class Diamond(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.dest, self.server, self.content = self.tmp / 'game', self.tmp / 'server', self.tmp / 'content'
        for folder in (self.dest / 'app0' / 'CROSS' / 'LIVE', self.dest / 'logs', self.server):
            folder.mkdir(parents=True)
        (self.dest / layout.EXE).write_bytes(b'')
        (self.dest / layout.RECORD).write_text('{"release": "0"}')
        for name, more in (('card_import26', LIST), ('card_art26', "print('import: pictures 2/3 100 bytes')\n"),
                           ('pack_card_art', PACK), ('fetch_cosmetics', "print('  equipment: page 1 of 7')\n"),
                           ('match_cosmetics', ''), ('server', SERVER)):
            (self.server / f'{name}.py').write_text(PROGRAM + more)
        self.says('Diamond Dynasty with 4423 cards, settings none')
        for patch in (mock.patch.object(layout, 'SERVER', self.server), mock.patch.object(layout, 'CONTENT', self.content),
                      mock.patch.object(files, 'running', lambda exe: False), mock.patch.object(diamond, 'NEEDED', 0),
                      mock.patch.dict(os.environ)):
            patch.start()
            self.addCleanup(patch.stop)
        for name in (online.SERVER_VARIABLE, 'DD_CONTENT'):
            os.environ.pop(name, None)

    def says(self, text):
        (self.server / 'says.txt').write_text(text)

    def fails(self, name):
        (self.server / f'{name}.fails').write_text('')

    def setup(self, fastball=None):
        """-> (result, the events)"""
        with redirect_stdout(io.StringIO()) as out:
            result = diamond.setup(self.dest, fastball)
        return result, [json.loads(line) for line in out.getvalue().splitlines()]

    def calls(self):
        return [json.loads(line) for line in (self.server / 'calls.txt').read_text().splitlines()]

    def test_everything(self):
        (self.dest / 'settings.ini').write_text('fps_limit=120\n')
        result, events = self.setup()
        self.assertEqual(result, {'cards': 4423, 'pictures': 3, 'failed': []})
        self.assertEqual([call[0] for call in self.calls()], ['card_import26.py', 'card_art26.py', 'pack_card_art.py',
                                                              'fetch_cosmetics.py', 'match_cosmetics.py', 'server.py'])
        self.assertEqual(files.ini_read(self.dest / 'settings.ini'), {'fps_limit': '120', online.SWITCH: '1'})
        self.assertEqual(diamond.state(self.dest), {'offered': True, 'cards': 4423, 'pictures': 3, 'on': True})
        check = self.calls()[-1]
        self.assertIn('--read-only', check)
        self.assertEqual(check[check.index('--romfs') + 1], str(self.dest / 'app0'))
        steps_seen = [e['fraction'] for e in events if e['type'] == 'progress']
        self.assertEqual(steps_seen, sorted(steps_seen))
        self.assertIn('Card pictures, half an hour the first time: 2 of 3', [e.get('text') for e in events])

    def test_pictures_that_do_not_come(self):
        self.fails('card_art26')
        result, events = self.setup()
        self.assertEqual(result['failed'], ['The card pictures'])
        self.assertTrue(online.wanted(self.dest))
        self.assertTrue(any(e['type'] == 'warning' and 'The card pictures' in e['text'] for e in events))

    def test_no_card_list(self):
        self.fails('card_import26')
        with self.assertRaisesRegex(Failure, 'card list'):
            self.setup()
        self.assertFalse(online.wanted(self.dest))
        (self.server / 'card_import26.fails').unlink()
        self.setup()
        self.fails('card_import26')                 # an older list is enough
        self.assertEqual(self.setup()[0]['failed'], ['The card list'])

    def test_a_server_without_it(self):
        self.says('no Diamond Dynasty (see the log)')
        with self.assertRaisesRegex(Failure, 'packages-server.log'):
            self.setup()
        self.assertFalse(online.wanted(self.dest))

    def test_needs_an_install_and_a_server(self):
        with mock.patch.object(layout, 'SERVER', self.tmp / 'none'):
            self.assertFalse(diamond.state(self.dest)['offered'])
            with self.assertRaisesRegex(Failure, 'no local server'):
                self.setup()
        (self.dest / layout.RECORD).unlink()
        with self.assertRaisesRegex(Failure, 'Install the game first'):
            self.setup()

    def fastball(self):
        folder = self.tmp / 'Fastball'
        live, content = folder / 'game' / 'romfs' / 'CROSS' / 'LIVE', folder / 'packages' / 'content'
        live.mkdir(parents=True)
        for name in ('PACK_NEW.WEBP', 'PACK_OLD.WEBP', 'BATSKIN_NEW.WEBP'):
            (live / name).write_bytes(b'theirs')
        (self.dest / 'app0' / 'CROSS' / 'LIVE' / 'PACK_OLD.WEBP').write_bytes(b'ours')
        (content / diamond.LIST).parent.mkdir(parents=True)
        (content / diamond.LIST).write_text(json.dumps([{'uuid': str(i)} for i in range(4000)]))
        (content / 'cosmetics').mkdir()
        (content / 'cosmetics' / 'equipment.json').write_text('[]')
        return folder

    def test_from_fastball(self):
        folder = self.fastball()
        self.fails('card_import26')                 # no connection at all: what Fastball has is enough
        result, _ = self.setup(folder / 'packages')
        self.assertEqual(diamond.cards(), 4000)
        self.assertEqual((self.content / 'cosmetics' / 'equipment.json').read_text(), '[]')
        self.assertEqual([p.name for p in (self.content / 'pictures').iterdir()], ['PACK_NEW.webp'])
        self.assertEqual(result['failed'], ['The card list'])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(diamond.take(folder, self.dest), 0)      # the second time there is nothing left to copy
            (self.content / 'cosmetics' / 'equipment.json').write_text('[1]')
            diamond.take(folder, self.dest)
        self.assertEqual((self.content / 'cosmetics' / 'equipment.json').read_text(), '[1]')
        with self.assertRaisesRegex(Failure, 'no Diamond Dynasty cards'):
            diamond.take(self.tmp / 'server', self.dest)
        with self.assertRaisesRegex(Failure, 'keeps its own'):
            diamond.take(self.content, self.dest)

    def test_settings_keep_the_other_lines(self):
        path = self.dest / 'settings.ini'
        path.write_text('# note\nfps_limit=120\nMLB_DD_MAX_STUBS=1\n')
        files.ini_write(path, {'MLB_DD_MAX_STUBS': None, 'MLB_NICKNAME': 'Slugger'})
        self.assertEqual(path.read_text().splitlines(), ['# note', 'fps_limit=120', 'MLB_NICKNAME=Slugger'])

    def test_the_server_starts_only_when_asked_for(self):
        with mock.patch.object(online, 'Server', side_effect=ValueError('asked')) as server:
            online.start(self.dest, layout.EXE)
            server.assert_not_called()
            files.ini_write(self.dest / 'settings.ini', {online.SWITCH: '1'})
            online.start(self.dest, layout.EXE)
            self.assertEqual(server.call_args.args[0], self.server)
            files.ini_write(self.dest / 'settings.ini', {online.SWITCH: '0'})
            os.environ[online.SERVER_VARIABLE] = str(self.tmp)
            online.start(self.dest, layout.EXE)
            self.assertEqual(server.call_args.args[0], self.tmp)

    def test_removing_the_game_keeps_the_cards(self):
        self.setup()
        steps.remove(self.dest)
        self.assertEqual(diamond.cards(), 4423)


if __name__ == '__main__':
    unittest.main()
