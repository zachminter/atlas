"""Minimal reader/writer for MapLibre glyph PBFs (SDF font ranges)."""


def _varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _key(field, wt):
    return _varint((field << 3) | wt)


def _ld(field, payload):
    return _key(field, 2) + _varint(len(payload)) + payload


def _u(field, v):
    return _key(field, 0) + _varint(v)


def _s(field, v):  # sint32 zigzag
    return _key(field, 0) + _varint((v << 1) ^ (v >> 31) if v < 0 else v << 1)


def encode(name, rng, glyphs):
    body = _ld(1, name.encode()) + _ld(2, rng.encode())
    for g in glyphs:
        gb = _u(1, g["id"])
        if g.get("bitmap"):
            gb += _ld(2, g["bitmap"])
        gb += _u(3, g["width"]) + _u(4, g["height"]) + _s(5, g["left"]) + _s(6, g["top"]) + _u(7, g["advance"])
        body += _ld(3, gb)
    return _ld(1, body)


def _read_varint(b, i):
    shift = n = 0
    while True:
        c = b[i]
        i += 1
        n |= (c & 0x7F) << shift
        shift += 7
        if not c & 0x80:
            return n, i


def _fields(b):
    i = 0
    while i < len(b):
        k, i = _read_varint(b, i)
        f, wt = k >> 3, k & 7
        if wt == 0:
            v, i = _read_varint(b, i)
        elif wt == 2:
            ln, i = _read_varint(b, i)
            v = b[i:i + ln]
            i += ln
        else:
            raise ValueError(wt)
        yield f, v


def decode(b):
    out = []
    for f, stack in _fields(b):
        for f2, v in _fields(stack):
            if f2 == 3:
                g = {}
                for f3, x in _fields(v):
                    key = {1: "id", 2: "bitmap", 3: "width", 4: "height", 5: "left", 6: "top", 7: "advance"}[f3]
                    if key in ("left", "top"):
                        x = (x >> 1) ^ -(x & 1)
                    g[key] = x
                out.append(g)
    return out
