"""Can this PC run the port? Each check says what is wrong and what to do, before the player waits for anything.

checks() gives a list of {id, label, state: ok | warn | bad, text, link}. Only "bad" stops an install.
"""
import ctypes
import os
import platform
import re
import shutil
import struct
import sys
from pathlib import Path

from . import files, layout

GIB = 1 << 30
NEEDED = 3 * GIB // 2         # the install (~0.5 GB), its shader cache and logs
VC_REDIST = 'https://aka.ms/vs/17/release/vc_redist.x64.exe'   # Microsoft's own permanent link
VC_DLLS = ('msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'msvcp140_atomic_wait.dll',
           'msvcp140_codecvt_ids.dll')
KINDS = {1: 'integrated', 2: 'discrete', 3: 'virtual', 4: 'cpu'}


def check(ident, label, state, text, link=''):
    return {'id': ident, 'label': label, 'state': state, 'text': text, 'link': link}


def graphics_cards():
    """[{name, kind, api (major, minor), memory}] as the Vulkan driver lists them; None without a Vulkan loader."""
    if os.name != 'nt':
        return None
    try:
        vk = ctypes.WinDLL('vulkan-1.dll')
    except OSError:
        return None
    p = ctypes.c_void_p
    vk.vkCreateInstance.argtypes = [p, p, ctypes.POINTER(p)]
    vk.vkEnumeratePhysicalDevices.argtypes = [p, ctypes.POINTER(ctypes.c_uint32), p]
    vk.vkGetPhysicalDeviceProperties.argtypes = [p, p]
    vk.vkGetPhysicalDeviceMemoryProperties.argtypes = [p, p]
    vk.vkDestroyInstance.argtypes = [p, p]
    # VkApplicationInfo {sType 0, pNext, name, version, engine, version, apiVersion 1.3}; VkInstanceCreateInfo {sType 1}
    app = ctypes.create_string_buffer(struct.pack('<IxxxxQQIxxxxQII', 0, 0, 0, 0, 0, 0, 1 << 22 | 3 << 12), 48)
    info = ctypes.create_string_buffer(struct.pack('<IxxxxQIxxxxQIxxxxQIxxxxQ', 1, 0, 0, ctypes.addressof(app), 0, 0, 0, 0), 64)
    instance = p()
    if vk.vkCreateInstance(info, None, ctypes.byref(instance)) != 0:
        return []
    try:
        count = ctypes.c_uint32(16)
        devices = (p * 16)()
        if vk.vkEnumeratePhysicalDevices(instance, ctypes.byref(count), devices) not in (0, 5):   # 5: more than 16
            return []
        out = []
        for device in devices[:count.value]:
            props = ctypes.create_string_buffer(4096)
            vk.vkGetPhysicalDeviceProperties(device, props)
            api, _, _, _, kind = struct.unpack_from('<IIIII', props.raw, 0)
            name = props.raw[20:276].split(b'\0')[0].decode('utf-8', 'replace')
            # VkPhysicalDeviceMemoryProperties: u32 count, 32 types of 8 bytes, u32 count, 16 heaps {u64 size, u32 flags}
            memory = ctypes.create_string_buffer(1024)
            vk.vkGetPhysicalDeviceMemoryProperties(device, memory)
            heaps = struct.unpack_from('<I', memory.raw, 260)[0]
            sizes = [struct.unpack_from('<QI', memory.raw, 264 + i * 16) for i in range(min(heaps, 16))]
            out.append({'name': name, 'kind': KINDS.get(kind, 'other'), 'api': (api >> 22 & 0x7f, api >> 12 & 0x3ff),
                        'memory': max([size for size, flags in sizes if flags & 1], default=0)})
        return out
    finally:
        vk.vkDestroyInstance(instance, None)


def memory():
    """Bytes of RAM, 0 when unknown."""
    if os.name != 'nt':
        return 0
    status = ctypes.create_string_buffer(64)
    struct.pack_into('<I', status, 0, 64)
    return struct.unpack_from('<Q', status.raw, 8)[0] if ctypes.windll.kernel32.GlobalMemoryStatusEx(status) else 0


def runs_amd_code():
    """Whether this processor has the instructions of the PS5's own (AMD Zen 2) that Intel's lack: SSE4A, CLZERO. Without
    them the relinker has to convert those places of the game (--to-intel). Every AMD Zen has them (family 23 and up);
    anything else, or unknown, counts as "no": the converted game runs on every processor."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
            vendor, name = (winreg.QueryValueEx(key, v)[0] for v in ('VendorIdentifier', 'Identifier'))
    except (ImportError, OSError):
        return False
    family = re.search(r'Family (\d+)', name)
    return vendor.strip() == 'AuthenticAMD' and bool(family) and int(family[1]) >= 23


def check_windows():
    build = sys.getwindowsversion().build if os.name == 'nt' else 0
    if platform.machine().upper() not in ('AMD64', 'X86_64'):
        return check('windows', 'Windows', 'bad', 'FastballX needs a 64-bit Intel or AMD processor.')
    if build < 17134:   # 1803: the memory calls the game's address space is built with
        return check('windows', 'Windows', 'bad', 'FastballX needs Windows 10 version 1803 or newer.')
    return check('windows', 'Windows', 'ok', f'Windows {"11" if build >= 22000 else "10"}, build {build}')


def check_processor():
    if os.name == 'nt' and not ctypes.windll.kernel32.IsProcessorFeaturePresent(40):   # PF_AVX2_INSTRUCTIONS_AVAILABLE
        return check('processor', 'Processor', 'bad', 'This processor has no AVX2, which the game itself uses (Intel '
                     'Core 4th generation, AMD Ryzen or newer have it).')
    cores = os.cpu_count() or 0
    if cores < 8:
        return check('processor', 'Processor', 'warn', f'{cores} threads. The game will run, but busy scenes will be slow.')
    return check('processor', 'Processor', 'ok', f'AVX2, {cores} threads')


def check_graphics():
    cards = graphics_cards()
    if cards is None:
        return check('graphics', 'Graphics card', 'bad', 'No Vulkan driver was found. Install the newest driver for your '
                     'graphics card from NVIDIA, AMD or Intel.')
    cards = [c for c in cards if c['kind'] != 'cpu']
    if not cards:
        return check('graphics', 'Graphics card', 'bad', 'No graphics card with a Vulkan driver was found. Install the '
                     'newest driver from NVIDIA, AMD or Intel.')
    best = max(cards, key=lambda c: (c['api'] >= (1, 3), c['kind'] == 'discrete', c['memory']))
    size = best['memory'] / GIB
    text = f'{best["name"]}, {size:.0f} GB'
    if best['api'] < (1, 3):
        return check('graphics', 'Graphics card', 'bad', f'{best["name"]} has Vulkan {best["api"][0]}.{best["api"][1]}; '
                     'the game needs 1.3. A newer driver may add it.')
    if best['kind'] != 'discrete':
        return check('graphics', 'Graphics card', 'warn', f'{text}. Built-in graphics are too slow for smooth play.')
    if size < 5.5:
        return check('graphics', 'Graphics card', 'warn', f'{text}. 8 GB is recommended: with less, stadiums may stutter.')
    return check('graphics', 'Graphics card', 'ok', text)


def check_memory():
    size = memory() / GIB
    if size and size < 15:
        return check('memory', 'Memory', 'warn', f'{size:.0f} GB. 16 GB is recommended; close other programs while you play.')
    return check('memory', 'Memory', 'ok', f'{size:.0f} GB' if size else 'Unknown')


def check_runtime():
    system = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32'
    if os.name == 'nt' and any(not (system / name).is_file() for name in VC_DLLS):
        return check('runtime', 'Visual C++ runtime', 'bad', "Microsoft's Visual C++ runtime (x64) is missing or too old. "
                     'Get it from Microsoft, install it, then check again.', VC_REDIST)
    return check('runtime', 'Visual C++ runtime', 'ok', 'Installed')


def check_folder(dest):
    kind = files.filesystem(dest)
    if str(dest).startswith('\\\\') or files.drive_type(dest.anchor) == 4:
        return check('folder', 'This folder', 'bad', 'FastballX is on a network drive. Move its folder to a disk of this PC.')
    if kind and kind not in ('NTFS', 'ReFS'):
        return check('folder', 'This folder', 'bad', f'FastballX is on a disk with the {kind} file system, which cannot '
                     'link the game data. Move its folder to an NTFS disk, such as C:. The game files may stay where they are.')
    if len(str(dest)) > 120:
        return check('folder', 'This folder', 'bad', 'The path to this folder is too long for some game files. Move it '
                     'nearer to the top of the disk.')
    protected = [os.environ.get(v, '') for v in ('ProgramFiles', 'ProgramFiles(x86)', 'SystemRoot')]
    if any(p and str(dest).lower().startswith(p.lower() + '\\') for p in protected):
        return check('folder', 'This folder', 'bad', 'Windows protects this folder. Move FastballX out of it, for example '
                     'to a folder of its own on the desktop or on another disk.')
    try:
        free = shutil.disk_usage(dest.parent if not dest.exists() else dest).free
    except OSError:
        free = 0
    installed = (dest / layout.RECORD).is_file()
    if free < (NEEDED // 3 if installed else NEEDED):
        return check('folder', 'Free space', 'bad', f'{free / GIB:.1f} GB free on this disk; {NEEDED / GIB:.1f} GB is needed. '
                     'The game files themselves are not copied.')
    return check('folder', 'Free space', 'ok', f'{free / GIB:.0f} GB free; the game files are not copied')


def checks(dest=None):
    return [check_windows(), check_processor(), check_graphics(), check_memory(), check_runtime(),
            check_folder(Path(dest or layout.GAME))]
