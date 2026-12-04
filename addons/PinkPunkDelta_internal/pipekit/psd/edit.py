"""Editing a layered PSD without re-encoding it: every layer record and its channel data are
copied byte for byte, so what this add-on cannot read (adjustment layers, layer effects, smart
objects, text) survives. Used to pack (a layer added on top of a group, a group taken from
another PSD) and to send (groups left out, the canvas scaled for the device).

Pure numpy, no bpy. 8-bit RGB PSD only (Procreate, Photoshop and Affinity save those)."""
import struct

import numpy as np

from . import read as compose
from . import write as psdw

GROUP_OPEN, GROUP_CLOSED, GROUP_END = compose.GROUP_OPEN, compose.GROUP_CLOSED, compose.GROUP_END


class Layer:
    """One layer record: its bytes, its channels' bytes (each with its compression word)."""

    def __init__(self, rec, chans, name="", divider=0, src=None):
        self.rec, self.chans = rec, chans
        self.name, self.divider = name, divider
        self.src = src          # compose.Layer it was read as (None: made here)

    # -------------------------------------------------------------- record fields
    def _tail_at(self):
        nch = struct.unpack(">H", self.rec[16:18])[0]
        return 18 + 6 * nch     # '8BIM', blend, opacity, clip, flags, filler, extra

    @property
    def blend(self):
        t = self._tail_at()
        return self.rec[t + 4:t + 8].decode("latin-1")

    @property
    def opacity(self):
        return self.rec[self._tail_at() + 8]

    def set_blend(self, key, opacity=None):
        rec = bytearray(self.rec)
        t = self._tail_at()
        rec[t + 4:t + 8] = key.encode("latin-1")
        if opacity is not None:
            rec[t + 8] = opacity
        i = rec.find(b"8BIMlsct", t + 16)
        if i >= 0 and struct.unpack(">I", rec[i + 8:i + 12])[0] >= 12:
            rec[i + 20:i + 24] = key.encode("latin-1")
        self.rec = bytes(rec)


class Raw:
    """order: the group names top first, as the PSD stacks them (where add_group puts one)."""

    def __init__(self, data, order=()):
        self.order = tuple(order)
        data = bytes(data)
        p = compose.PSD(data)
        if p.big:
            raise ValueError("A large-document PSB cannot be packed: save it as PSD")
        if p.depth != 8:
            raise ValueError("Only 8-bit PSD files can be packed: save it as 8 bits/channel")
        self.W, self.H = p.W, p.H
        self.psd = p
        self.head = data[:26]
        r = 26
        cm = struct.unpack(">I", data[r:r + 4])[0]
        self.colormode = data[r:r + 4 + cm]
        r += 4 + cm
        ir = struct.unpack(">I", data[r:r + 4])[0]
        self.resources = data[r + 4:r + 4 + ir]
        r += 4 + ir
        lm_len = struct.unpack(">I", data[r:r + 4])[0]
        lm_end = r + 4 + lm_len
        li_len = struct.unpack(">I", data[r + 4:r + 8])[0]
        li_start = r + 8
        li_end = li_start + li_len
        count = struct.unpack(">h", data[li_start:li_start + 2])[0]
        self.alpha_first = count < 0
        q = li_start + 2
        recs = []
        for _ in range(abs(count)):
            s = q
            nch = struct.unpack(">H", data[q + 16:q + 18])[0]
            lens = [struct.unpack(">I", data[q + 20 + 6 * c:q + 24 + 6 * c])[0]
                    for c in range(nch)]
            q += 18 + 6 * nch + 12
            q += 4 + struct.unpack(">I", data[q:q + 4])[0]
            recs.append((data[s:q], lens))
        self.layers = []
        for (rec, lens), la in zip(recs, p.layers):
            chans = []
            for ln in lens:
                chans.append(data[q:q + ln])
                q += ln
            self.layers.append(Layer(rec, chans, la.name, la.divider, la))
        self.tail = data[li_end:lm_end]         # global layer mask, tagged blocks
        self.merged = data[lm_end:]

    # -------------------------------------------------------------- writing
    def to_bytes(self):
        body = [struct.pack(">h", -len(self.layers) if self.alpha_first else len(self.layers))]
        body += [la.rec for la in self.layers]
        body += [c for la in self.layers for c in la.chans]
        body = b"".join(body)
        body += b"\0" * (-len(body) % 4)
        li = struct.pack(">I", len(body)) + body
        lm = li + self.tail
        return b"".join((self.head, self.colormode, struct.pack(">I", len(self.resources)),
                         self.resources, struct.pack(">I", len(lm)), lm, self.merged))

    # -------------------------------------------------------------- groups
    def spans(self):
        """[(end marker index, header index, depth)] of every group, bottom first."""
        stack, out = [], []
        for i in reversed(range(len(self.layers))):
            d = self.layers[i].divider
            if d in (GROUP_OPEN, GROUP_CLOSED):
                stack.append(i)
            elif d == GROUP_END and stack:
                h = stack.pop()
                out.append((i, h, len(stack)))
        return out

    def group(self, name):
        """(end, header) of the group of that name, top level first; None when absent."""
        want = name.casefold()
        hits = [(d, -h, e, h) for e, h, d in self.spans()
                if self.layers[h].name.casefold() == want]
        if not hits:
            return None
        _d, _h, e, h = min(hits)
        return e, h

    def kinds(self):
        return [k for k in self.order if self.group(k)]

    def take_group(self, name):
        g = self.group(name)
        return None if g is None else self.layers[g[0]:g[1] + 1]

    def drop_group(self, name):
        g = self.group(name)
        if g is not None:
            del self.layers[g[0]:g[1] + 1]

    def add_group(self, name, records):
        """records (bottom first, end marker .. header) placed where the order puts the
        group: below the nearest group that stacks above it, else on top."""
        order = self.order
        above = [k for k in order[:order.index(name)] if self.group(k)] if name in order \
            else []
        at = self.group(above[-1])[0] if above else len(self.layers)
        self.layers[at:at] = records

    def add_on_top(self, name, layer):
        """layer on top inside the group `name`. A group whose one layer carries the blend
        mode (a sent PSD may put it there) hands it to the group first, so the group still
        looks the same with two layers in it - and Blender still gets the mode."""
        e, h = self.group(name)
        inside = [la for la in self.layers[e + 1:h] if la.divider == 0]
        if len(inside) == 1 and self.layers[h].blend in ("norm", "pass") and \
                self.layers[h].opacity == 255 and \
                (inside[0].blend not in ("norm", "pass") or inside[0].opacity < 255):
            only = inside[0]
            self.layers[h].set_blend(only.blend, only.opacity)
            only.set_blend("norm", 255)
        self.layers.insert(h, layer)

    # -------------------------------------------------------------- scaling
    def scaled(self, size):
        """A copy at size x size: every pixel layer and mask resized (down: averaged, up:
        repeated), everything else as it was. The preview image is left blank."""
        if size == self.W == self.H:
            return self
        if self.W != self.H or not (size % self.W == 0 or self.W % size == 0):
            raise ValueError(f"Cannot scale a {self.W} x {self.H} PSD to {size}")
        out = object.__new__(Raw)
        out.__dict__.update(self.__dict__)
        out.W = out.H = size
        out.psd = None
        out.head = self.head[:14] + struct.pack(">IIHH", size, size, 8, 3)
        out.head = out.head[:12] + struct.pack(">H", 3) + out.head[14:]
        out.resources = _RESOLUTION
        out.alpha_first = False
        out.layers = [_scale_layer(self.psd, la, size / self.W) for la in self.layers]
        blank = psdw._pack_row(np.full(size, 255, np.uint8))
        counts = np.full(size, len(blank), '>u2').tobytes()
        out.merged = struct.pack(">H", 1) + counts * 3 + blank * (size * 3)
        return out


_RESOLUTION = b"8BIM" + struct.pack(">HH", 1005, 0) + struct.pack(
    ">IIHHIHH", 16, 300 << 16, 1, 1, 300 << 16, 1, 1)


def _resize(a, f):
    """uint8 (h, w[, c]) by factor f: >1 repeats, <1 averages (sizes already aligned)."""
    if f >= 1:
        k = int(round(f))
        return a.repeat(k, 0).repeat(k, 1)
    k = int(round(1 / f))
    h, w = a.shape[:2]
    return a.reshape(h // k, k, w // k, k, *a.shape[2:]).mean((1, 3))


def _scale_box(box, f):
    top, left, bottom, right = box
    if f >= 1:
        k = int(round(f))
        return top * k, left * k, bottom * k, right * k
    k = int(round(1 / f))
    return top // k, left // k, -(-bottom // k), -(-right // k)


def _channel(rows):
    counts, body = psdw.pack_channel(np.ascontiguousarray(rows, np.uint8))
    return struct.pack(">H", 1) + counts + body


def _scale_layer(p, la, f):
    src = la.src
    top, left, bottom, right = src.box if src is not None else (0, 0, 0, 0)
    if src is None or la.divider or bottom <= top or right <= left:
        return la               # groups and empty layers have no pixels
    ids = [struct.unpack(">h", la.rec[18 + 6 * c:20 + 6 * c])[0] for c in range(len(la.chans))]
    if any(i not in (-2, -1, 0, 1, 2) for i in ids):
        raise ValueError(f"Layer '{la.name}' has channels that cannot be scaled")
    k = int(round(1 / f)) if f < 1 else 1
    # the box grown to whole k x k cells of the canvas, so averaging lines up
    gbox = (top // k * k, left // k * k, -(-bottom // k) * k, -(-right // k) * k)
    gh, gw = gbox[2] - gbox[0], gbox[3] - gbox[1]

    def grown(cid, box, default=0):
        rows = p._rows(src, cid, box[0], box[2], box)
        g = np.full((gh, gw), default, np.uint8) if box is not gbox else rows
        if box is not gbox:
            g[box[0] - gbox[0]:box[2] - gbox[0], box[1] - gbox[1]:box[3] - gbox[1]] = rows
        return g

    a = grown(-1, src.box) if -1 in ids else None
    if a is None:
        a = np.zeros((gh, gw), np.uint8)
        a[top - gbox[0]:bottom - gbox[0], left - gbox[1]:right - gbox[1]] = 255
    rgb = np.stack([grown(c, src.box) for c in (0, 1, 2)], -1)
    if f < 1:                   # premultiplied, so empty pixels do not darken the edges
        af = a.astype(np.float32)
        sa = _resize(af, f)
        rgb = _resize(rgb.astype(np.float32) * af[..., None], f) / np.maximum(sa, 1e-6)[..., None]
        a = sa
    else:
        rgb, a = _resize(rgb, f), _resize(a, f)
    a = np.clip(a + .5, 0, 255).astype(np.uint8)
    rgb = np.clip(rgb + .5, 0, 255).astype(np.uint8)
    nbox = _scale_box(gbox, f)
    chans = {-1: _channel(a), 0: _channel(rgb[..., 0]), 1: _channel(rgb[..., 1]),
             2: _channel(rgb[..., 2])}
    rec = bytearray(la.rec)
    t = 18 + 6 * len(ids)
    if -2 in ids and src.mask is not None:
        mbox, default = src.mask
        mt, ml, mb, mr = mbox
        mg = (mt // k * k, ml // k * k, -(-mb // k) * k, -(-mr // k) * k)
        rows = p._rows(src, -2, mt, mb, mbox)
        g = np.full((mg[2] - mg[0], mg[3] - mg[1]), default, np.uint8)
        g[mt - mg[0]:mb - mg[0], ml - mg[1]:mr - mg[1]] = rows
        m = _resize(g.astype(np.float32) if f < 1 else g, f)
        chans[-2] = _channel(np.clip(m + .5, 0, 255) if f < 1 else m)
        rec[t + 20:t + 36] = struct.pack(">4i", *_scale_box(mg, f))    # the mask's own box
    elif -2 in ids:
        chans[-2] = la.chans[ids.index(-2)]
    rec[0:16] = struct.pack(">4i", *nbox)
    for c, cid in enumerate(ids):
        rec[20 + 6 * c:24 + 6 * c] = struct.pack(">I", len(chans[cid]))
    return Layer(bytes(rec), [chans[cid] for cid in ids], la.name, la.divider, None)


# ------------------------------------------------------------------ new layers
def _extra(name, divider=None, blend="norm"):
    pas = name.encode("ascii", "replace")[:255]
    pas = bytes((len(pas),)) + pas
    pas += b"\0" * (-len(pas) % 4)
    uni = name.encode("utf-16-be")
    luni = struct.pack(">I", len(uni) // 2) + uni
    luni += b"\0" * (-len(luni) % 4)
    extra = struct.pack(">I", 0) + struct.pack(">I", 0) + pas
    extra += b"8BIMluni" + struct.pack(">I", len(luni)) + luni
    if divider is not None:
        body = struct.pack(">I", divider)
        if divider != GROUP_END:
            body += b"8BIM" + blend.encode("latin-1")
        extra += b"8BIMlsct" + struct.pack(">I", len(body)) + body
    return extra


def _record(box, chans, name, blend="norm", opacity=255, visible=True, divider=None):
    ids = (-1, 0, 1, 2)
    rec = struct.pack(">4iH", *box, len(ids))
    for cid, ch in zip(ids, chans):
        rec += struct.pack(">hI", cid, len(ch))
    flags = (0 if visible else 2) | (0x18 if divider is not None else 0)
    extra = _extra(name, divider, blend)
    rec += b"8BIM" + blend.encode("latin-1") + struct.pack(">BBBB", opacity, 0, flags, 0)
    rec += struct.pack(">I", len(extra)) + extra
    return Layer(rec, list(chans), name, divider or 0)


def pixel_layer(name, px, top=0, left=0, visible=True):
    """A layer of straight RGBA uint8 px (h, w, 4) at (top, left)."""
    h, w = px.shape[:2]
    chans = [_channel(px[..., 3])] + [_channel(px[..., i]) for i in range(3)]
    return _record((top, left, top + h, left + w), chans, name, visible=visible)


def group_records(name, layers, visible=True):
    """A group (bottom first: end marker, layers, header) holding layers (bottom first)."""
    empty = [struct.pack(">H", 0)] * 4
    end = _record((0, 0, 0, 0), empty, "</Layer group>", divider=GROUP_END)
    head = _record((0, 0, 0, 0), empty, name, visible=visible, divider=GROUP_OPEN)
    return [end] + list(layers) + [head]


def changed_layer(name, now, before, tolerance=3):
    """A layer holding the pixels of `now` that differ from `before` (both straight RGBA
    uint8, same size), cropped to them. Returns (layer or None, share of pixels changed)."""
    diff = np.empty(now.shape[:2], bool)
    for y in range(0, len(now), 512):        # in bands: an 8K int16 copy would be 512 MB
        a, b = now[y:y + 512], before[y:y + 512]
        d = (np.abs(a.astype(np.int16) - b.astype(np.int16)) > tolerance).any(-1)
        diff[y:y + 512] = d & ((a[..., 3] > 0) | (b[..., 3] > 0))
    n = int(diff.sum())
    if not n:
        return None, 0.0
    rows, cols = np.flatnonzero(diff.any(1)), np.flatnonzero(diff.any(0))
    t, b, l, r = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
    px = now[t:b, l:r].copy()
    px[~diff[t:b, l:r]] = 0
    return pixel_layer(name, px, int(t), int(l)), n / diff.size


def flat(data, kind, visible_only=False, background=None):
    """The group `kind` of the PSD merged as Blender gets it (straight RGBA uint8), or None.
    background: rgb laid under it (as read.extract's backgrounds)."""
    p = compose.PSD(data)
    pl = compose.plan(p, kind, visible_only)
    if pl is None:
        return None
    root, _remember, override = pl
    return np.concatenate(list(compose.bands_of(p, root, override, background,
                                                visible_only=visible_only)))


def size_of(data):
    return struct.unpack(">II", bytes(data[14:22]))[::-1]


def for_device(data, size, drop=()):
    """The PSD as a device gets it: groups in `drop` left out, at size x size."""
    raw = Raw(data)
    for k in drop:
        raw.drop_group(k)
    return raw.scaled(size).to_bytes()
