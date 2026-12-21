"""Build MapLibre SDF glyph ranges ({fontstack}/{start}-{end}.pbf) from a TTF.

Usage: python make_glyphs.py FONT.ttf "Fontstack Name" OUTDIR

Matches the standard (fontnik) glyph format: 24 px em, 3 px buffer, SDF
radius 8, cutoff 0.25; baseline 26 px below glyph-top origin, as in the
OpenFreeMap Noto Sans ranges, so labels sit where the old ones did.
Every range 0-65535 is written (empty ones too) so no request 404s.
"""
import os
import sys

import freetype
import numpy as np
from scipy import ndimage

import glyphpbf

SIZE, BUFFER, RADIUS, CUTOFF, SCALE, BASELINE = 24, 3, 8, 0.25, 8, 26

font_path, stack, outdir = sys.argv[1:4]
face = freetype.Face(font_path)
face.set_char_size(SIZE * SCALE * 64, 0, 72, 72)
os.makedirs(os.path.join(outdir, stack), exist_ok=True)

charmap = {}
code, gi = face.get_first_char()
while gi:
    charmap[code] = gi
    code, gi = face.get_next_char(code, gi)


def glyph(cp):
    face.load_char(cp, freetype.FT_LOAD_RENDER | freetype.FT_LOAD_NO_HINTING)
    s = face.glyph
    adv = int(round(s.advance.x / 64 / SCALE))
    bm = s.bitmap
    if bm.width == 0 or bm.rows == 0:
        return {"id": cp, "width": 0, "height": 0, "left": 0, "top": -BASELINE, "advance": adv}
    img = np.array(bm.buffer, dtype=np.uint8).reshape(bm.rows, bm.pitch)[:, : bm.width] >= 128
    bl, bt = s.bitmap_left, s.bitmap_top  # hi-res px, top is above baseline
    left = int(np.floor(bl / SCALE))
    right = int(np.ceil((bl + bm.width) / SCALE))
    top = int(np.ceil(bt / SCALE))
    bottom = int(np.floor((bt - bm.rows) / SCALE))
    w, h = right - left, top - bottom
    pad = (BUFFER + RADIUS + 1) * SCALE
    big = np.pad(img, pad)
    inside = ndimage.distance_transform_edt(big)
    outside = ndimage.distance_transform_edt(~big)
    sd = (outside - inside) / SCALE  # +outside, in 24 px units
    # sample the centre of each output pixel (with buffer)
    xs = np.arange(left - BUFFER, right + BUFFER) + 0.5
    ys = np.arange(top + BUFFER, bottom - BUFFER, -1) - 0.5
    cols = xs * SCALE - bl - 0.5 + pad
    rows = bt - ys * SCALE - 0.5 + pad
    rr, cc = np.meshgrid(rows, cols, indexing="ij")
    d = ndimage.map_coordinates(sd, [rr, cc], order=1, mode="nearest")
    val = np.clip(np.round(255 - 255 * (d / RADIUS + CUTOFF)), 0, 255).astype(np.uint8)
    return {"id": cp, "bitmap": val.tobytes(), "width": w, "height": h,
            "left": left, "top": top - BASELINE, "advance": adv}


n = 0
for start in range(0, 65536, 256):
    end = start + 255
    gs = [glyph(cp) for cp in range(start, end + 1) if cp in charmap]
    n += len(gs)
    with open(os.path.join(outdir, stack, f"{start}-{end}.pbf"), "wb") as f:
        f.write(glyphpbf.encode(stack, f"{start}-{end}", gs))
print(stack, n, "glyphs")
