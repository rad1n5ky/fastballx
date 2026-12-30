"""NVIDIA's DLSS and AMD's FSR libraries (docs/upscalers.md), fetched from their makers' own repositories: the upscalers
and the frame generation.

They are not in this repository or in a release: their licences are NVIDIA's and AMD's. The addresses hold a fixed
version, and a file is used only when its size and SHA-256 are the ones written here. The game runs without them; its
Graphics menu then says which one is missing.

    python -m installer.upscalers FOLDER     puts them into FOLDER (a developer's run-hybrid/)
"""
import hashlib
import http.client
import io
import ssl
import sys
import urllib.request
import zipfile
from pathlib import Path

from .events import log, progress, warning

DLSS_VERSION = '310.9.1'
STREAMLINE_VERSION = '2.14.16'
# the FSR SDK 2.4.0: the revision of the headers Kyty is built with (3rdparty/ffx)
FSR_REVISION = '7539ae8b6568ad29ed78a753404351daf3b5cca7'
DLSS = f'https://raw.githubusercontent.com/NVIDIA/DLSS/v{DLSS_VERSION}/lib/Windows_x86_64/rel/'
FSR = f'https://raw.githubusercontent.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK/{FSR_REVISION}/Kits/FidelityFX/signedbin/'
# A zip of 263 MB: only the files named here are read out of it.
STREAMLINE = ('https://github.com/NVIDIA-RTX/Streamline/releases/download/'
              f'v{STREAMLINE_VERSION}/streamline-sdk-v{STREAMLINE_VERSION}.zip')

# name, where it comes from, size, SHA-256
DLSS_FILES = (('nvngx_dlss.dll', DLSS, 58956912, '3975567b8943c53acce397f2b72380092f84f162d00b0d2c7d08a1025c563983'),)
FSR_FILES = (('amd_fidelityfx_loader_vk.dll', FSR, 39184, '38a56a01fb3565c0757d9f5c1e4e69de4b65e5f2e5769b323b200dc1f142bab9'),
             ('amd_fidelityfx_upscaler_vk.dll', FSR, 36135696,
              '4a7e895af6e0b615d40a84d59eb8c2b1054ad91cdd0c739567940270d51bdab7'),
             ('amd_fidelityfx_framegeneration_vk.dll', FSR, 36806928,
              'd002dabff8c5e71eaa715fc99438cd4dc81230262a7897b16bc402efec3498b4'))
STREAMLINE_FILES = tuple((name, STREAMLINE, size, digest) for name, size, digest in (
    ('sl.interposer.dll', 652928, 'b1d7395aebd7b9722841d64dcf7433680020b6a8e421f851c16d5ba0c2182edf'),
    ('sl.common.dll', 843904, '38eea3b4209afc455636ea372b5933d65fcc13becec6c84d101dcfc4d8648f75'),
    ('sl.dlss_g.dll', 637056, '3ed9538df724993bea8a050195a6a78b9c8c8a566d5b05ade477aab3c390e90f'),
    ('sl.reflex.dll', 388736, '443577e869352436ff7ec8f4d9c90418d3e95368436ce219261e0f4f07a38122'),
    ('sl.pcl.dll', 360064, '5698c38e722318681f215c9fe68e45b9bedd51378acc699d8eee26e961e57770'),
    ('nvngx_dlssg.dll', 7506544, '8d59d49b36410dd6b62fef2503a5871d347415bd85d943fa0848563a95dd50c7'),
    ('NvLowLatencyVk.dll', 57840, '2a77dc3e1c724b7eea5755be0ae7423752e79a2459fae72181a9f00e3507e5d6')))
NAMES = tuple(f[0] for f in (*DLSS_FILES, *FSR_FILES, *STREAMLINE_FILES))


def good(path, size, digest):
    """Whether the file is there and is exactly the one meant."""
    try:
        if path.stat().st_size != size:
            return False
        with open(path, 'rb') as f:
            return hashlib.file_digest(f, 'sha256').hexdigest() == digest
    except OSError:
        return False


def request(url, span=None):
    headers = {'User-Agent': 'FastballX'}
    if span:
        headers['Range'] = f'bytes={span[0]}-{span[1]}'
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30, context=ssl.create_default_context())


class RemoteFile(io.RawIOBase):
    """A file on a web server, read piece by piece: what zipfile needs to take a few files out of a large archive."""

    def __init__(self, url):
        self.url, self.at = url, 0
        with request(url, (0, 0)) as r:
            if r.status != 206:
                raise OSError('the server gives no parts of files')
            self.size = int(r.headers['Content-Range'].rpartition('/')[2])

    def seekable(self):
        return True

    def readable(self):
        return True

    def seek(self, offset, whence=io.SEEK_SET):
        self.at = offset + {io.SEEK_SET: 0, io.SEEK_CUR: self.at, io.SEEK_END: self.size}[whence]
        return self.at

    def tell(self):
        return self.at

    def readinto(self, buffer):
        count = min(len(buffer), self.size - self.at)
        if count <= 0:
            return 0
        with request(self.url, (self.at, self.at + count - 1)) as r:
            data = r.read(count + 1) if r.status == 206 else b''
        if len(data) != count:
            raise OSError('a part of the file did not arrive')
        buffer[:count] = data
        self.at += count
        return count


def fetch(folder, name, source, size, digest, report, archives):
    part = folder / (name + '.part')
    try:
        if source.endswith('.zip'):
            if source not in archives:
                archives[source] = zipfile.ZipFile(io.BufferedReader(RemoteFile(source), 1 << 20))
            stream = archives[source].open('bin/x64/' + name)
        else:
            stream = request(source + name)
        with stream as r, open(part, 'wb') as f:
            done = 0
            while block := r.read(1 << 20):
                done += len(block)
                if done > size:
                    break
                f.write(block)
                report(done)
        if not good(part, size, digest):
            raise OSError(f'{name} is not the file expected')
        part.replace(folder / name)
    finally:
        part.unlink(missing_ok=True)


def install(folder, cards=None, start=0.0, end=1.0):
    """Puts the libraries this PC can use into the folder. True when all are there; a download that fails is only a
    warning. `cards`: the names of the graphics cards (None: not known, everything is fetched)."""
    folder = Path(folder)
    nvidia = cards is None or any('nvidia' in c.lower() or 'geforce' in c.lower() for c in cards)
    files = (*(DLSS_FILES if nvidia else ()), *FSR_FILES, *(STREAMLINE_FILES if nvidia else ()))
    wanted = [f for f in files if not good(folder / f[0], f[2], f[3])]
    total = sum(f[2] for f in wanted)
    before = 0
    archives = {}
    for name, source, size, digest in wanted:
        def report(done, before=before, maker='AMD FSR' if source == FSR else 'NVIDIA DLSS'):
            share = (before + done) / total
            progress(f'Downloading {maker}: {before + done >> 20} of {total >> 20} MB', start + (end - start) * share)
        try:
            fetch(folder, name, source, size, digest, report, archives)
            log(f'{name}: downloaded')
        except (OSError, http.client.HTTPException, zipfile.BadZipFile, KeyError) as e:   # urllib's own errors are OSErrors
            log(f'{name}: {e}')
            warning('DLSS and FSR could not be downloaded; the game runs without them. Choose Repair when this PC is '
                    'online to get them.')
            return False
        before += size
    return True


def main():
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        print(__doc__)
        return 2
    return 0 if install(sys.argv[1]) else 1


if __name__ == '__main__':
    sys.exit(main())
