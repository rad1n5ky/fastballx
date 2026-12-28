"""Drawing and BC7 helpers from Fastball's tools/make_prompts.py (https://github.com/sam110411/fastball, MIT:
LICENSE-fastball.txt), unchanged apart from what is left out. Letters: Windows' own Bahnschrift font."""
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT = Path('C:/Windows/Fonts/bahnschrift.ttf')
# The game's letters: a DIN-like face, stem about 0.14 of the cap height; Bahnschrift at weight 430 matches.
FONT_WEIGHT = 430
SS = 8   # supersampling: everything is drawn 8 times larger, then each 8x8 square averaged

FILL = (44, 44, 44, 255)          # inside a disc or tab (sRGB)
WHITE = (245, 245, 245, 255)      # the game's rings and letters

# Xbox: letters: letters in the colours of the controller's buttons, a little brighter for a dark disc.
XBOX_COLOURS = {'A': (108, 194, 74, 255), 'B': (232, 72, 72, 255), 'X': (64, 150, 232, 255), 'Y': (246, 196, 46, 255)}
FACE_CAP, TAB_CAP = 43, 46   # cap heights of the game's letters in a disc and in a tab


class Canvas:
    """An RGBA box of the texture at (x0, y0), w x h texels, drawn SS times larger; coordinates are texture texels."""
    def __init__(self, x0, y0, w, h, background):
        self.x0, self.y0, self.w, self.h = x0, y0, w, h
        self.im = Image.new('RGBA', (w * SS, h * SS), background)
        self.d = ImageDraw.Draw(self.im)

    def p(self, x, y):
        return ((x - self.x0) * SS, (y - self.y0) * SS)

    def box(self, x0, y0, x1, y1):
        return [*self.p(x0, y0), *self.p(x1, y1)]

    def rect(self, b, colour):
        self.d.rectangle(self.box(*b), fill=colour)

    def rrect(self, b, r, fill=None, outline=None, width=0.0):
        self.d.rounded_rectangle(self.box(*b), radius=r * SS, fill=fill, outline=outline, width=round(width * SS))

    def ellipse(self, b, fill=None, outline=None, width=0.0):
        self.d.ellipse(self.box(*b), fill=fill, outline=outline, width=round(width * SS))

    def polygon(self, pts, colour):
        self.d.polygon([self.p(x, y) for x, y in pts], fill=colour)

    def line(self, pts, w, colour):
        """A polyline w texels wide with round ends and joints."""
        self.d.line([self.p(x, y) for x, y in pts], fill=colour, width=round(w * SS), joint='curve')
        for x, y in pts:
            self.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=colour)

    def text(self, cx, cy, s, cap, colour, max_w=None):
        """s centred on (cx, cy) by its ink, capitals cap texels tall; narrowed to max_w texels when wider."""
        f = font(cap)
        x0, y0, x1, y1 = self.d.textbbox((0, 0), s, font=f)
        if max_w and x1 - x0 > max_w * SS:
            f = font(cap * max_w * SS / (x1 - x0))
            x0, y0, x1, y1 = self.d.textbbox((0, 0), s, font=f)
        px, py = self.p(cx, cy)
        self.d.text((px - (x0 + x1) / 2, py - (y0 + y1) / 2), s, font=f, fill=colour)

    def texels(self):
        """The box averaged down to texels: (h, w, 4) uint8. Colour is averaged by coverage, so an edge over
        transparency keeps the colour of what covers it."""
        a = np.asarray(self.im, dtype=np.float64).reshape(self.h, SS, self.w, SS, 4)
        al = a[..., 3:4]
        rgb = (a[..., :3] * al).sum(axis=(1, 3)) / np.maximum(al.sum(axis=(1, 3)), 1e-9)
        out = np.concatenate([rgb, al.mean(axis=(1, 3))], axis=-1)
        return np.clip(np.round(out), 0, 255).astype(np.uint8)


_fonts = {}


def font(cap):
    """Bahnschrift at FONT_WEIGHT, sized so that a capital is cap texels tall (drawn SS times larger)."""
    if cap not in _fonts:
        f = ImageFont.truetype(str(FONT), 100)
        f.set_variation_by_axes([FONT_WEIGHT, 100])
        top, bottom = f.getbbox('H')[1], f.getbbox('H')[3]
        f = ImageFont.truetype(str(FONT), round(100 * cap * SS / (bottom - top)))
        f.set_variation_by_axes([FONT_WEIGHT, 100])
        _fonts[cap] = f
    return _fonts[cap]


# ---------------------------------------------------------------- BC7: modes 4, 5 and 6 (one subset)
W2 = np.array([0, 21, 43, 64])
W3 = np.array([0, 9, 18, 27, 37, 46, 55, 64])
W4 = np.array([0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64])


def interp(e0, e1, w):
    """BC7 interpolation between integer endpoints (N, C) at weights w (K,): (N, K, C)."""
    return ((64 - w)[None, :, None] * e0[:, None, :] + w[None, :, None] * e1[:, None, :] + 32) >> 6


class Quant:
    """Endpoint precision: bits per channel, expanded to 8 by bit replication; pbit: mode 6's shared lowest bit."""
    def __init__(self, bits, pbit=False):
        self.bits, self.pbit = bits, pbit

    def codes(self, e):
        if not self.pbit:
            m = (1 << self.bits) - 1
            return np.clip(np.round(e * m / 255.0), 0, m).astype(np.int64)
        best = None
        for p in (0, 1):   # the p-bit that brings the endpoint closest
            c = np.clip(np.round((e - p) / 2.0), 0, 127).astype(np.int64)
            err = ((c * 2 + p - e) ** 2).sum(1)
            c = np.concatenate([c, np.full((len(e), 1), p)], 1)
            if best is None:
                best = (c, err)
            else:
                b = err < best[1]
                best = (np.where(b[:, None], c, best[0]), np.where(b, err, best[1]))
        return best[0]

    def expand(self, c):
        if self.pbit:
            return c[:, :-1] * 2 + c[:, -1:]
        b = self.bits
        return (c << (8 - b)) | (c >> (2 * b - 8))


def principal(x, wt):
    """Weighted mean and principal axis of x (N, 16, C) with weights wt (N, 16)."""
    s = wt.sum(1)[:, None] + 1e-9
    mean = (x * wt[..., None]).sum(1) / s
    d = (x - mean[:, None]) * np.sqrt(wt)[..., None]
    cov = np.einsum('nkc,nkd->ncd', d, d)
    v = x.max(1) - x.min(1) + 1e-3
    for _ in range(12):
        v = np.einsum('ncd,nd->nc', cov, v)
        v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-12
    return mean, v


def fit(x, wt, weights, q):
    """One index set: x (N, 16, C) in 0..255, wt (N, 16) error weights, weights the interpolation table, q a Quant.
    Endpoints at the ends of the principal axis, then twice least squares for the indices found; keeps the best.
    Returns codes0, codes1, indices (N, 16), error (N,)."""
    mean, axis = principal(x, wt)
    t = np.einsum('nkc,nc->nk', x - mean[:, None], axis)
    e0 = mean + np.where(wt > 0, t, np.inf).min(1)[:, None] * axis
    e1 = mean + np.where(wt > 0, t, -np.inf).max(1)[:, None] * axis
    e0, e1 = np.nan_to_num(e0, posinf=0, neginf=0), np.nan_to_num(e1, posinf=0, neginf=0)
    best = None
    sw = np.sqrt(wt)
    for _ in range(3):
        c0, c1 = q.codes(np.clip(e0, 0, 255)), q.codes(np.clip(e1, 0, 255))
        pal = interp(q.expand(c0), q.expand(c1), weights)                  # (N, K, C)
        dist = ((x[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(-1)      # (N, 16, K)
        idx = dist.argmin(-1)
        err = (np.take_along_axis(dist, idx[..., None], -1)[..., 0] * wt).sum(1)
        if best is None:
            best = [c0, c1, idx, err]
        else:
            b = err < best[3]
            best = [np.where(b[:, None], c0, best[0]), np.where(b[:, None], c1, best[1]),
                    np.where(b[:, None], idx, best[2]), np.where(b, err, best[3])]
        f = weights[idx] / 64.0 * sw
        g = sw - f
        xs = x * sw[..., None]
        a11, a12, a22 = (g * g).sum(1), (g * f).sum(1), (f * f).sum(1)
        b1, b2 = np.einsum('nk,nkc->nc', g, xs), np.einsum('nk,nkc->nc', f, xs)
        det = a11 * a22 - a12 * a12
        ok = (np.abs(det) > 1e-6)[:, None]
        det = np.where(ok[:, 0], det, 1.0)[:, None]
        e0 = np.where(ok, (a22[:, None] * b1 - a12[:, None] * b2) / det, e0)
        e1 = np.where(ok, (a11[:, None] * b2 - a12[:, None] * b1) / det, e1)
    return best


def anchor_fix(c0, c1, idx, nbits):
    """Texel 0's index must have its top bit clear: where it has not, swap the endpoints and mirror the indices."""
    top = 1 << (nbits - 1)
    s = idx[:, 0] >= top
    return (np.where(s[:, None], c1, c0), np.where(s[:, None], c0, c1), np.where(s[:, None], 2 * top - 1 - idx, idx))


class Bits:
    """BC7 blocks written field by field, least significant bit first."""
    def __init__(self, n):
        self.v, self.pos = [0] * n, 0

    def put(self, vals, nbits):
        vals = np.broadcast_to(np.asarray(vals, dtype=np.int64), (len(self.v),))
        for i, x in enumerate(vals):
            self.v[i] |= int(x) << self.pos
        self.pos += nbits

    def indices(self, idx, nbits):
        self.put(idx[:, 0], nbits - 1)
        for k in range(1, 16):
            self.put(idx[:, k], nbits)

    def blocks(self):
        assert self.pos == 128, self.pos
        return [x.to_bytes(16, 'little') for x in self.v]


def encode(px):
    """BC7 blocks of px (N, 16, 4) uint8: per block the best of mode 6 (RGBA together, 4-bit indices) and modes 5 and 4
    (colour and alpha apart, which keeps antialiased edges over transparency clean)."""
    x = px.astype(np.float64)
    a = x[..., 3]
    cov = a / 255.0
    # a transparent texel's colour does not count: it takes the block's mean colour, so the colours stay on a line
    mean_rgb = (x[..., :3] * cov[..., None]).sum(1) / np.maximum(cov.sum(1), 1e-9)[:, None]
    rgb = np.where(cov[..., None] > 0, x[..., :3], mean_rgb[:, None, :])
    cw = cov + 1e-3
    ones = np.ones_like(a)

    def colour_err(q, c0, c1, idx, w):
        got = np.take_along_axis(interp(q.expand(c0), q.expand(c1), w), idx[..., None], 1)
        return (((got - rgb) ** 2).sum(-1) * cw).sum(1)

    def alpha_err(q, c0, c1, idx, w):
        got = np.take_along_axis(interp(q.expand(c0), q.expand(c1), w)[..., 0], idx, 1)
        return ((got - a) ** 2).sum(1)

    q6 = Quant(7, pbit=True)
    m6 = fit(np.concatenate([rgb, a[..., None]], -1), ones, W4, q6)
    got = np.take_along_axis(interp(q6.expand(m6[0]), q6.expand(m6[1]), W4), m6[2][..., None], 1)
    e6 = (((got[..., :3] - rgb) ** 2).sum(-1) * cw + (got[..., 3] - a) ** 2).sum(1)

    q7, q8 = Quant(7), Quant(8)
    m5c, m5a = fit(rgb, cw, W2, q7), fit(a[..., None], ones, W2, q8)
    e5 = colour_err(q7, *m5c[:3], W2) + alpha_err(q8, *m5a[:3], W2)

    q5b, q6b = Quant(5), Quant(6)
    m4c, m4a = fit(rgb, cw, W3, q5b), fit(a[..., None], ones, W2, q6b)   # index mode 1: 3-bit colour, 2-bit alpha
    e4 = colour_err(q5b, *m4c[:3], W3) + alpha_err(q6b, *m4a[:3], W2)

    choice = np.argmin(np.stack([e6, e5, e4]), 0)
    out = [None] * len(px)
    for mode, sel in ((6, np.nonzero(choice == 0)[0]), (5, np.nonzero(choice == 1)[0]),
                      (4, np.nonzero(choice == 2)[0])):
        if not len(sel):
            continue
        b = Bits(len(sel))
        if mode == 6:
            c0, c1, idx = anchor_fix(m6[0][sel], m6[1][sel], m6[2][sel], 4)
            b.put(1 << 6, 7)
            for ch in range(4):
                b.put(c0[:, ch], 7)
                b.put(c1[:, ch], 7)
            b.put(c0[:, 4], 1)
            b.put(c1[:, 4], 1)
            b.indices(idx, 4)
        else:
            mc, ma = (m5c, m5a) if mode == 5 else (m4c, m4a)
            cbits, abits, cidx_bits = (7, 8, 2) if mode == 5 else (5, 6, 3)
            c0, c1, ci = anchor_fix(mc[0][sel], mc[1][sel], mc[2][sel], cidx_bits)
            a0, a1, ai = anchor_fix(ma[0][sel], ma[1][sel], ma[2][sel], 2)
            if mode == 5:
                b.put(1 << 5, 6)
                b.put(0, 2)        # rotation: none
            else:
                b.put(1 << 4, 5)
                b.put(0, 2)        # rotation: none
                b.put(1, 1)        # index mode 1: the 3-bit indices are the colour's
            for ch in range(3):
                b.put(c0[:, ch], cbits)
                b.put(c1[:, ch], cbits)
            b.put(a0[:, 0], abits)
            b.put(a1[:, 0], abits)
            if mode == 5:
                b.indices(ci, 2)
                b.indices(ai, 2)
            else:
                b.indices(ai, 2)   # the 2-bit set comes first; in index mode 1 that is alpha's
                b.indices(ci, 3)
        for i, blk in zip(sel, b.blocks()):
            out[i] = blk
    return out
