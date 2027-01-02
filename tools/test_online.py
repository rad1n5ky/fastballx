"""installer/online.py: the certificate in the program, and the server's start and end.

    py -3 -I tools/test_online.py                       the certificate only
    FASTBALLX_TEST_SERVER=<server folder> FASTBALLX_TEST_STATS=<FRONTEND/STATS> ... also starts the server
"""
import hashlib
import os
import shutil
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from installer import online  # noqa: E402


def one(text):
    return online.PEM_HEAD + b'\n' + text + b'\n' + online.PEM_TAIL + b'\n'


# a made-up list of two certificates, the length of the game's
LIST = (one(b'A' * 3000) + one(b'B' * 3000)).ljust(online.TRUST_LENGTH, b'\n')


class Online(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.exe = self.dir / 'mlb26.exe'
        self.image = b'MZ' + one(b'C') + bytes(100) + LIST + bytes(100)
        self.exe.write_bytes(self.image)
        patch = mock.patch.object(online, 'TRUST_SHA256', hashlib.sha256(LIST).hexdigest())
        patch.start()
        self.addCleanup(patch.stop)

    def certificate(self, text):
        path = self.dir / 'cert.pem'
        path.write_bytes(one(text))
        return path

    def test_the_list_is_replaced_and_replaced_again(self):
        at = self.image.index(LIST)
        for text, changed in ((b'mine', True), (b'mine', False), (b'newer', True)):
            self.assertEqual(online.trust(self.exe, self.certificate(text)), changed)
            now = self.exe.read_bytes()
            self.assertEqual(now[at:at + online.TRUST_LENGTH], one(text).ljust(online.TRUST_LENGTH, b'\0'))
            self.assertEqual(now[:at] + now[at + online.TRUST_LENGTH:], self.image[:at] + self.image[at + len(LIST):])

    def test_an_unknown_program_stays_as_it_is(self):
        other = self.image.replace(b'AAAA', b'AAAZ', 1)
        self.exe.write_bytes(other)
        with self.assertRaises(ValueError):
            online.trust(self.exe, self.certificate(b'mine'))
        self.assertEqual(self.exe.read_bytes(), other)

    def test_off_without_the_variable(self):
        with mock.patch.dict(os.environ, {online.SERVER_VARIABLE: ''}):
            self.assertIsNone(online.start(self.dir, 'mlb26.exe'))
        self.assertEqual(self.exe.read_bytes(), self.image)

    def test_a_folder_without_a_server_leaves_the_game_offline(self):
        with mock.patch.dict(os.environ, {online.SERVER_VARIABLE: str(self.dir)}):
            self.assertIsNone(online.start(self.dir, 'mlb26.exe'))

    @unittest.skipUnless(os.environ.get('FASTBALLX_TEST_SERVER'), 'no server given')
    def test_the_server_starts_is_trusted_and_ends(self):
        shutil.copytree(os.environ['FASTBALLX_TEST_STATS'], self.dir / 'app0' / 'FRONTEND' / 'STATS')
        rtts = self.dir / 'app0' / 'FRONTEND' / 'RTTS'
        rtts.mkdir()
        (rtts / 'INVENTORYDATA.XML').write_text('<inventory><items><item id="1" type_id="2"/></items></inventory>')
        (rtts / 'INVQUANTITYDATA.XML').write_text('<inventory/>')
        (self.dir / 'settings.ini').write_text('# Written by the settings menu\nMLB_NICKNAME=Rad\noverlay=2\n')
        with mock.patch.dict(os.environ, {online.SERVER_VARIABLE: os.environ['FASTBALLX_TEST_SERVER']}):
            server = online.start(self.dir, 'mlb26.exe')
        log = self.dir / 'logs' / 'packages-server.log'
        self.assertIsNotNone(server, log.read_text(errors='replace') if log.exists() else 'no log')
        try:
            env = server.environment()
            self.assertEqual(env['APS5_LOCAL_NP_NAME'], 'Rad')
            context = ssl.create_default_context(cafile=str(self.dir / env['APS5_NET_LOOPBACK_CA'].replace('\\', '/')))
            import socket
            for name in online.HOSTS:
                with socket.create_connection(('127.0.0.1', server.port), 10) as raw:
                    with context.wrap_socket(raw, server_hostname=name):
                        pass
            self.assertIn(server.certificate.read_bytes().strip(), self.exe.read_bytes())
            self.assertTrue((self.dir / 'download0').is_dir())      # the server was told where the game downloads to
        finally:
            server.close()
        self.assertIsNotNone(server.process.poll())


if __name__ == '__main__':
    unittest.main()
