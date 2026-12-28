"""Makes tools/data/xbox-buttons.pack: Xbox button icons over the game's PlayStation ones (KYTY_TEXTURE_PACK, Kyty patch
0093, texturePack.h has the file format).

    py -3 tools/button_icons/make_pack.py [--app <folder with PS5/>] [--preview <folder>]

Needs numpy, scipy and Pillow, and your own untouched copy of the game: it is read for the checksums by which the
textures are recognised and for the places of the DualSense in the still pictures. Nothing of it goes into the pack:
every block there is drawn here (icons in the look of Fastball's prompts, pad.png from pad.py). --preview writes the
game's textures with the icons over them, for looking at; those pictures hold the game's art, keep them to yourself.

How the game shows buttons. Text holds codes (^b0^), each a cell of one 1024x1024 sheet, "symbols" in FONTS.TEX. The play
HUD, the training modes and the menus draw 128x128 textures, one per button, the same bytes in every pack. One
picture of a DualSense is shown on its own, and 13 stills beside the control settings hold one. Options keeps
the game's icon: its three lines are Menu's too. L and R in a disc are the sticks on both pads."""
import argparse
import io
import struct
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

import fastball_draw as fb
from fastball_draw import FILL, SS, WHITE, XBOX_COLOURS, Canvas

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / 'tools' / 'data' / 'xbox-buttons.pack'
CLEAR = (0, 0, 0, 0)

FONTS, GAME, THEME = 'ART/FONTS/FONTS.TEX', 'GAME/GAME.TEX', 'GAME/THEME2.TEX'
# The other packs that hold copies of the same textures (--preview counts them)
COPIES = ['GAME/TRAIN.TEX', 'GAME/THEME1.TEX', 'GAME/THEME4.TEX', 'HRDERBY/HRDERBY.TEX', 'FRONTEND/FRONTEND.TEX',
          *(f'GAME/PRES/PRESOSDS{n}.TEX' for n in range(1, 5))]


# ---------------------------------------------------------------- the game's texture packs (TX12PS5)
def entries(path):
    """(name, width, height, place, bytes) of each texture: 0x140-byte entries from 0x30."""
    with open(path, 'rb') as f:
        head = f.read(0x30)
        if not head.startswith(b'TX12PS5'):
            raise SystemExit(f'{path} is not a texture pack')
        table = f.read(struct.unpack_from('<I', head, 0x14)[0] * 0x140)
    for at in range(0, len(table) - 0x13f, 0x140):
        width, height = struct.unpack_from('<HH', table, at + 0x54)
        yield (table[at:at + 0x40].split(b'\0')[0].decode('latin-1'), width, height,
               struct.unpack_from('<I', table, at + 0x124)[0], struct.unpack_from('<I', table, at + 0xc0)[0])


def read(ui, pack, wanted):
    """{name: (bytes, width, height)} of the wanted textures."""
    out = {}
    with open(ui / pack, 'rb') as f:
        for name, width, height, place, size in entries(ui / pack):
            if name in wanted:
                f.seek(place)
                out[name] = (f.read(size), width, height)
    return out


def untile(raw, width, height):
    """BC7 blocks in rows (h, w, 16) from tiles of 4x4 blocks, which run down, column by column."""
    bw, bh = (width + 3) // 4, (height + 3) // 4
    pw, ph = (bw + 3) & ~3, (bh + 3) & ~3
    tiles = np.frombuffer(raw[:pw * ph * 16], np.uint8).reshape(ph // 4, pw // 4, 16, 16)
    out = np.zeros((ph, pw, 16), np.uint8)
    for i in range(16):
        out[i % 4::4, i // 4::4] = tiles[:, :, i]
    return out[:bh, :bw]


def decode(blocks):
    """A picture from BC7 blocks in rows, decoded by Pillow (as a DDS file)."""
    bh, bw = blocks.shape[:2]
    head = struct.pack('<4sIIIIIII44x', b'DDS ', 124, 0x81007, bh * 4, bw * 4, bh * bw * 16, 0, 1)
    head += struct.pack('<II4sIIIII', 32, 4, b'DX10', 0, 0, 0, 0, 0) + struct.pack('<5I', 0x1000, 0, 0, 0, 0)
    head += struct.pack('<5I', 98, 3, 0, 1, 0)
    return Image.open(io.BytesIO(head + blocks.tobytes())).convert('RGBA')


def checksum(raw):
    """TexturePack::Hash: FNV-1a over the first 8 bytes of every 64."""
    h = 0xcbf29ce484222325
    for v in np.frombuffer(raw[:len(raw) & ~63], '<u8')[::8].tolist():
        h = ((h ^ v) * 0x100000001b3) & 0xffffffffffffffff
    return h


# ---------------------------------------------------------------- the icons
# Outer box or disc, ring width, corners: measured on the Switch build's icons, so both ports look alike.
SHEET_DISC = dict(size=(94, 95), centre=(47.0, 47.5), radius=46.5, ring=3.3)
SHEET_STICK = dict(size=(100, 101), centre=(50.0, 50.5), radius=49.5, ring=3.6)
HUD_DISC = dict(size=(128, 128), centre=(64.0, 64.0), radius=53.0, ring=3.8)
SHEET_TAB = dict(size=(127, 95), box=(0.2, 1.0, 126.2, 94.0), ring=6.6, big=52.0, small=12.5, cap=46, width=78.0)
HUD_TAB_1 = dict(size=(128, 128), box=(11.4, 25.0, 117.0, 103.0), ring=5.7, big=43.0, small=11.0, cap=40, width=65.8)
HUD_TAB_2 = dict(size=(128, 128), box=(8.0, 23.0, 120.0, 105.0), ring=5.7, big=49.0, small=12.5, cap=40, width=69.3)


def shoulder(c, box, big, small, side, colour):
    """A rectangle with one large top corner ('tl' or 'tr'), through one mask so that no seam shows."""
    mask = Image.new('L', c.im.size, 0)
    x0, y0, x1, y1 = c.box(*box)
    ImageDraw.Draw(mask).rounded_rectangle((x0, y0, x1, y1), radius=small * SS, fill=255)
    a, r = np.asarray(mask).copy(), big * SS
    cx, cy = (x0 + r if side == 'tl' else x1 - r), y0 + r
    yy, xx = np.ogrid[:a.shape[0], :a.shape[1]]
    corner = (xx < cx if side == 'tl' else xx > cx) & (yy < cy)
    a[corner] = np.where((xx - cx) ** 2 + (yy - cy) ** 2 <= r * r, 255, 0)[corner]
    c.im.paste(colour, (0, 0), Image.fromarray(a.astype(np.uint8)))


def ring(c, s):
    (cx, cy), r = s['centre'], s['radius']
    c.ellipse((cx - r, cy - r, cx + r, cy + r), fill=WHITE)
    r -= s['ring']
    c.ellipse((cx - r, cy - r, cx + r, cy + r), fill=FILL)


def face(letter, s, cap):
    c = Canvas(0, 0, *s['size'], CLEAR)
    ring(c, s)
    c.text(*s['centre'], letter, cap, XBOX_COLOURS[letter])
    return Image.fromarray(c.texels())


def view(s):
    """Two overlapping windows, the back one up and to the right (Fastball's icon)."""
    c = Canvas(0, 0, *s['size'], CLEAR)
    ring(c, s)
    (cx, cy), h, o = s['centre'], 13.0, 7.5
    c.rrect((cx - h + o, cy - h - o, cx + h + o, cy + h - o), 4.0, outline=WHITE, width=5.0)
    c.rrect((cx - h - o, cy - h + o, cx + h - o, cy + h + o), 4.0, fill=FILL, outline=WHITE, width=5.0)
    return Image.fromarray(c.texels())


def stick_click(text, s, cap):
    """The game's sign for a pressed stick: a white wedge from above and below."""
    c = Canvas(0, 0, *s['size'], CLEAR)
    ring(c, s)
    (cx, cy), k = s['centre'], s['radius'] / 53.0
    for d in (-1, 1):
        c.polygon([(cx - 17 * k, cy + d * 50.5 * k), (cx + 17 * k, cy + d * 50.5 * k), (cx, cy + d * 26 * k)], WHITE)
    c.text(cx, cy, text, cap, WHITE, max_w=52 * k)
    return Image.fromarray(c.texels())


def tab(text, s):
    c = Canvas(0, 0, *s['size'], CLEAR)
    (x0, y0, x1, y1), k, side = s['box'], s['ring'], 'tl' if text[0] == 'L' else 'tr'
    shoulder(c, s['box'], s['big'], s['small'], side, WHITE)
    shoulder(c, (x0 + k, y0 + k, x1 - k, y1 - k), s['big'] - k, s['small'] - k, side, FILL)
    c.text((x0 + x1) / 2, (y0 + y1) / 2, text, s['cap'], WHITE, max_w=s['width'])
    return Image.fromarray(c.texels())


def broadcast(text):
    """L1 and R1 of two broadcast styles, bold on black: only the black inside is replaced."""
    f = fb.ImageFont.truetype(str(fb.FONT), 100)
    f.set_variation_by_axes([700, 100])
    top, bottom = f.getbbox('H')[1], f.getbbox('H')[3]
    f = fb.ImageFont.truetype(str(fb.FONT), round(100 * 34 * SS / (bottom - top)))
    f.set_variation_by_axes([700, 100])
    c = Canvas(32, 40, 64, 44, (0, 0, 0, 255))
    x0, y0, x1, y1 = c.d.textbbox((0, 0), text, font=f)
    c.d.text((32 * SS - (x0 + x1) / 2, 22 * SS - (y0 + y1) / 2), text, font=f, fill=(255, 255, 255, 255))
    out = Image.new('RGBA', (128, 128))
    out.paste(Image.fromarray(c.texels()), (32, 40))
    return out


def glow():
    """The light around the touchpad's icon, round for View: a line 7 texels wide, soft on both sides."""
    yy, xx = np.mgrid[:256, :256]
    d = np.abs(np.hypot(xx + 0.5 - 125, yy + 0.5 - 126) - 77.5)
    alpha = np.maximum(np.clip(4.0 - d, 0, 1), np.exp(-np.maximum(d - 3.5, 0) ** 2 / 50.0) * 0.55) * 255
    out = np.full((256, 256, 4), 255.0)
    out[..., 3] = alpha
    out[alpha < 2] = 0
    return Image.fromarray(out.round().astype(np.uint8))


# ---------------------------------------------------------------- the stills with a controller
PAD_BOX = (4, 92, 509, 426)   # the DualSense in its own 512x512 texture
# where it is in each still: width, x, y (found by comparing; checked again in every run)
STILLS = {
    'analogmeterall': (370, 71, 264), 'buttonaccuracythrowing': (496, 8, 177), 'buttonthrowing': (486, 13, 119),
    'classicmeterall': (396, 58, 245), 'classicbaserunning': (372, 70, 263), 'defaultbaserunning': (388, 62, 251),
    'directionhittingall': (361, 75, 269), 'fieldingdriftingball': (376, 68, 260), 'fieldingoff': (376, 68, 260),
    'fieldingtrackball': (376, 68, 260), 'pinpointpitch': (377, 68, 260), 'pitchmeterall': (438, 37, 219),
    'pulsemeterall': (368, 72, 265)}
# small buttons in two of them: centres of the shoulder tabs, and of the face buttons
SMALL = {
    'classicbaserunning': ({'LB': (127.5, 62), 'RB': (384, 62)}, {}),
    'defaultbaserunning': ({'LB': (133, 59.5), 'RB': (377.5, 59.5)},
                           {'Y': (256, 41), 'X': (166, 131), 'B': (346, 131), 'A': (256, 221)})}
GREY = (88, 88, 88)           # the flat field they lie on
LIGHT, INK = (238, 238, 238, 255), (35, 35, 45, 255)


def region(x0, y0, x1, y1):
    return {(x, y) for y in range(y0 // 4, -(-y1 // 4)) for x in range(x0 // 4, -(-x1 // 4))}


def by_block(a):
    h, w = a.shape
    return a.reshape(h // 4, 4, w // 4, 4).swapaxes(1, 2).reshape(h // 4, w // 4, 16)


def grey(im):
    flat = Image.new('RGBA', im.size, (0, 0, 0, 255))
    flat.alpha_composite(im)
    return np.asarray(flat.convert('L')).astype(float)


def still(name, old, dualsense, pad):
    """Our pad on black where the DualSense was; (picture, blocks). What else the still shows stays the game's."""
    width, x, y = STILLS[name]
    height = round(width * dualsense.height / dualsense.width)
    small = dualsense.resize((width, height), Image.LANCZOS)
    end = min(512, y + height)
    there, wanted = grey(old)[y + height // 5:end, x:x + width], grey(small)[height // 5:end - y]
    light = (there * wanted).sum() / (wanted * wanted).sum()
    if np.abs(there - light * wanted).mean() > 8:
        raise SystemExit(f'{name}: the DualSense is not where it was; is this an untouched copy of 01.018.000?')

    mask = Image.new('L', (512, 512))
    mask.paste(small.getchannel('A').point(lambda v: 255 if v > 8 else 0), (x, y))
    covered = np.asarray(mask.filter(ImageFilter.MaxFilter(5))) > 0
    ours_h = round(width * pad.height / pad.width)
    p = np.asarray(pad.resize((width, ours_h), Image.LANCZOS)).astype(float)
    p[..., :3] *= min(light, 1.0)
    out = Image.new('RGBA', (512, 512), (0, 0, 0, 255))
    out.alpha_composite(Image.fromarray(p.clip(0, 255).astype(np.uint8)), (x, min(y + (height - ours_h) // 2, 512 - ours_h)))

    need = by_block(covered | np.asarray(out)[..., :3].any(-1)).any(2)
    beside = by_block((np.asarray(old)[..., :3].max(-1) > 14) & ~covered).sum(2) >= 5   # mostly something else of the game
    need &= ~(beside & (by_block(covered).sum(2) < 8))
    blocks = {(int(bx), int(by)) for by, bx in np.argwhere(need)}
    if name in SMALL:
        small_buttons(name, out, blocks, old)
    return out, blocks


def small_buttons(name, out, blocks, old):
    texels = np.asarray(old)[..., :3].astype(int)

    def put(box, draw, allowed=lambda x, y: True):
        x0, y0, x1, y1 = box
        c = Canvas(x0 // 4 * 4 - 4, y0 // 4 * 4 - 4, x1 - x0 + 16, y1 - y0 + 16, (*GREY, 255))
        draw(c)
        layer = Image.new('RGBA', (512, 512), CLEAR)
        layer.paste(Image.fromarray(c.texels()), (c.x0, c.y0))
        for bx, by in region(*box):
            if not allowed(bx * 4 + 2, by * 4 + 2):
                continue
            for v in range(by * 4, by * 4 + 4):   # around the old button there may only be the flat field
                for u in range(bx * 4, bx * 4 + 4):
                    if not (x0 - 1 <= u <= x1 and y0 - 1 <= v <= y1) and np.abs(texels[v, u] - GREY).max() > 12:
                        raise SystemExit(f'{name}: something of the game lies beside a small button at {u}, {v}')
            out.paste(layer.crop((bx * 4, by * 4, bx * 4 + 4, by * 4 + 4)), (bx * 4, by * 4))
            blocks.add((bx, by))

    tabs, faces = SMALL[name]
    for text, (cx, cy) in tabs.items():
        px, py = int(cx) - 24, int(cy) - 20
        parts, _ = ndimage.label(ndimage.binary_closing(texels[py:py + 40, px:px + 48].mean(-1) > 150))
        ys, xs = np.nonzero(parts == (parts[11, 24] or parts[20, 15] or parts[20, 33]))   # the old tab's field
        box = tuple(int(v) for v in (xs.min() + px, ys.min() + py, xs.max() + 1 + px, ys.max() + 1 + py))

        def shoulder_tab(c, box=box, text=text):
            shoulder(c, box, 9, 4, 'tl' if text == 'LB' else 'tr', LIGHT)
            c.text((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, text, 12.5, INK, max_w=20)
        put(box, shoulder_tab)
    for letter, (cx, cy) in faces.items():
        def disc(c, letter=letter, cx=cx, cy=cy):
            c.ellipse((cx - 11.7, cy - 11.7, cx + 11.7, cy + 11.7), fill=LIGHT)
            c.text(cx, cy, letter, 12.5, tuple(int(v * 0.82) for v in XBOX_COLOURS[letter][:3]) + (255,))
        low = 8 if letter == 'A' else 11   # below A lies home plate
        put((cx - 12, cy - 12, cx + 12, cy + 12), disc,
            lambda x, y, cx=cx, cy=cy, low=low: abs(x - cx) <= 11 and -11 <= y - cy <= low)


# ---------------------------------------------------------------- everything together
def pictures(ui):
    """{name: (game's bytes, width, height, our picture, blocks it replaces)}"""
    art = {}
    whole = {n: region(0, 0, n, n) for n in (128, 256, 512)}
    for name, letter in (('x', 'A'), ('circle', 'B'), ('square', 'X'), ('triangle', 'Y')):
        art[f'button_{name}'] = (GAME, face(letter, HUD_DISC, 48), whole[128])
    for name, text, s in (('l1', 'LB', HUD_TAB_1), ('r1', 'RB', HUD_TAB_1), ('l2', 'LT', HUD_TAB_2), ('r2', 'RT', HUD_TAB_2)):
        art[f'button_{name}'] = (GAME, tab(text, s), whole[128])
    for name, text in (('l3', 'LS'), ('r3', 'RS')):
        art[f'button_{name}'] = (GAME, stick_click(text, HUD_DISC, 38), whole[128])
    for name, text in (('l1b', 'LB'), ('r1b', 'RB')):
        art[f'button_{name}'] = (THEME, broadcast(text), region(32, 40, 96, 84))
    art['touchpad_glow'] = (GAME, glow(), whole[256])

    sheet, blocks = Image.new('RGBA', (1024, 1024), CLEAR), set()

    def cell(icon, x, y, cleared=None):
        sheet.paste(icon, (x, y))
        x0, x1 = cleared or (x, x + icon.width)
        blocks.update(region(x0, y, x1, y + icon.height))
    for letter, at in (('A', (722, 212)), ('B', (624, 212)), ('X', (526, 212)), ('Y', (907, 107))):
        cell(face(letter, SHEET_DISC, 43), *at)
    for text, at in (('LB', (645, 107)), ('LT', (514, 107)), ('RB', (133, 212)), ('RT', (2, 212))):
        cell(tab(text, SHEET_TAB), *at)
    for text, x in (('RS', 2), ('LS', 600)):
        cell(stick_click(text, SHEET_STICK, 35), x, 2)
    cell(view(SHEET_DISC), 792, 107, cleared=(776, 904))   # in the wider cell of the touchpad
    art['symbols'] = (FONTS, sheet, blocks)

    pad = Image.open(HERE / 'pad.png').convert('RGBA')
    alone = Image.new('RGBA', (512, 512), CLEAR)
    alone.paste(pad.resize((505, round(505 * pad.height / pad.width)), Image.LANCZOS), PAD_BOX[:2])
    art['controller_ps4dualshock'] = (GAME, alone, whole[512])

    names = {*art, *STILLS}
    raw = {**read(ui, FONTS, names), **read(ui, THEME, names), **read(ui, GAME, names)}
    dualsense = decode(untile(*raw['controller_ps4dualshock'])).crop(PAD_BOX)
    for name in STILLS:
        art[name] = (GAME, *still(name, decode(untile(*raw[name])), dualsense, pad))
    return {name: (*raw[name], picture, blocks) for name, (_, picture, blocks) in art.items()}


def encode(job):
    """[(x, y, 16 bytes)] by row."""
    picture, blocks = job
    blocks, texels = sorted(blocks, key=lambda b: (b[1], b[0])), np.asarray(picture)
    cut = np.stack([texels[y * 4:y * 4 + 4, x * 4:x * 4 + 4].reshape(16, 4) for x, y in blocks])
    unique, which = np.unique(cut, axis=0, return_inverse=True)
    done = fb.encode(unique)
    return [(x, y, done[i]) for (x, y), i in zip(blocks, np.asarray(which).ravel())]


def write(path, textures):
    pool, blob, runs, targets = {}, bytearray(), [], []
    for raw, width, height, blocks in textures.values():
        first, i = len(runs), 0
        while i < len(blocks):
            x, y, _ = blocks[i]
            j = i
            while j < len(blocks) and blocks[j][:2] == (x + j - i, y):
                j += 1
            data = b''.join(b[2] for b in blocks[i:j])
            if data not in pool:
                pool[data] = len(blob) // 16
                blob += data
            runs.append(struct.pack('<HHII', x, y, j - i, pool[data]))
            i = j
        middle = len(raw) // 2 & ~63   # TexturePack::SampleOffset, SampleBytes
        targets.append(struct.pack('<QQIHHII', checksum(raw), checksum(raw[middle:middle + 256]), len(raw), width, height, first, len(runs) - first))
    path.write_bytes(b'KTPK' + struct.pack('<4I', 1, len(targets), len(runs), len(blob) // 16)
                     + b''.join(targets) + b''.join(runs) + bytes(blob))


def preview(ui, folder, textures):
    folder.mkdir(parents=True, exist_ok=True)
    known = {checksum(raw): name for name, (raw, *_) in textures.items()}
    for name, (raw, width, height, blocks) in textures.items():
        rows = untile(raw, width, height).copy()
        for x, y, block in blocks:
            rows[y, x] = np.frombuffer(block, np.uint8)
        decode(rows).save(folder / f'{name}.png')
    for pack in (FONTS, GAME, THEME, *COPIES):
        found = [n for n, (raw, *_) in read(ui, pack, set(textures)).items() if known.get(checksum(raw)) == n]
        print(f'{len(found):4} in {pack}')


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--app', type=Path, default=ROOT / 'PPSA30630' / 'PPSA30630-app')
    p.add_argument('--out', type=Path, default=OUT)
    p.add_argument('--preview', type=Path)
    a = p.parse_args()
    ui = a.app / 'PS5' / 'UI'
    found = pictures(ui)
    with ProcessPoolExecutor() as pool:
        done = pool.map(encode, [(picture, blocks) for *_, picture, blocks in found.values()])
        textures = {name: (raw, w, h, blocks) for (name, (raw, w, h, *_)), blocks in zip(found.items(), done)}
    for name, (raw, width, height, blocks) in textures.items():   # a copy that already holds the icons
        rows = untile(raw, width, height)
        if sum(rows[y, x].tobytes() == block for x, y, block in blocks) > 0.7 * len(blocks):
            raise SystemExit(f'{name} already holds these icons: use an untouched copy of the game')
    write(a.out, textures)
    print(f'{a.out}: {len(textures)} textures, {a.out.stat().st_size} bytes')
    if a.preview:
        preview(ui, a.preview, textures)


if __name__ == '__main__':
    main()
