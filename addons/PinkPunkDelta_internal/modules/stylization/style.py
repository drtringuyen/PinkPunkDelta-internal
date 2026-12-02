"""Stylization: one group of a Photoshop PSD (e.g. WATERCOLOR: the ALB at Multiply over a
painted layer) merged as Photoshop shows it, into a new ALB.

The ALB from before is kept in textures/_original_ALB/ALB_<object>.png and never overwritten by
a stylized one: stylizing again starts from that same original. Only when the ALB was replaced
by something else (baked again, loaded) does that become the new original - the one before it
goes to _original_ALB/_previous. A .json next to it remembers which file the stylized ALB is.

Merging: only visible layers count (hidden ones stay hidden, like in Photoshop); masks,
clipping masks, opacity, fill and blend modes are applied. The group's own blend mode and
opacity are not (there is nothing below it). Where the merge leaves the canvas transparent,
the original ALB shows through."""
import hashlib
import json
import os
import shutil
import time

import bpy
import numpy as np

from ... import identity as idn
from ... import links
from ..bakenlink import bake
from ..unpacking import compose

KIND = "ALB"
ORIG_DIR = "_original_ALB"


# ------------------------------------------------------------------ the original ALB
def orig_dir():
    d = idn.tex_dir()
    return os.path.join(d, ORIG_DIR) if d else ""


def orig_path(obj):
    return os.path.join(orig_dir(), f"{KIND}_{obj.name}.png")


def _meta_path(png):
    return os.path.splitext(png)[0] + ".json"


def read_meta(png):
    try:
        with open(_meta_path(png), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _write_meta(png, meta):
    with open(_meta_path(png), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)


def find_original(obj):
    """The kept original ALB of obj: by its name, else by its key (the object was renamed)."""
    p = orig_path(obj)
    if os.path.isfile(p):
        return p
    d = orig_dir()
    if not d or not os.path.isdir(d):
        return ""
    for f in os.listdir(d):
        if f.endswith(".json"):
            png = os.path.join(d, f[:-5] + ".png")
            if read_meta(png).get("key") == obj.ppd.key and os.path.isfile(png):
                return png
    return ""


def current_alb(obj):
    img = idn.image(obj, KIND)
    path = idn.abspath(img) if img else ""
    return path if path and os.path.isfile(path) else ""


def _sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def _stat(path):
    st = os.stat(path)
    return st.st_size, st.st_mtime_ns


def looks_stylized(obj):
    """Cheap (for drawing): the ALB file is still the one Stylize made."""
    cur, orig = current_alb(obj), find_original(obj)
    if not cur or not orig:
        return False
    meta = read_meta(orig)
    try:
        return list(_stat(cur)) == [meta.get("size"), meta.get("mtime_ns")]
    except OSError:
        return False


def _is_stylized(cur, meta):
    """Sure (before replacing anything): the ALB file is the stylized one, by content."""
    if not meta.get("sha1"):
        return False
    if list(_stat(cur)) == [meta.get("size"), meta.get("mtime_ns")]:
        return True
    return _sha1(cur) == meta["sha1"]


def keep_original(obj):
    """Copy the ALB to _original_ALB, unless it is the stylized one (then the original there
    stays). Returns the original's path."""
    cur = current_alb(obj)
    if not cur:
        raise RuntimeError(f"{obj.name} has no ALB file yet: bake ALB first")
    orig = find_original(obj)
    if orig and _is_stylized(cur, read_meta(orig)):
        return orig
    dst = orig_path(obj)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if orig and not links.same(orig, dst):          # renamed object: its old name goes
        links.set_aside(orig)
        try:
            os.remove(_meta_path(orig))
        except OSError:
            pass
    links.set_aside(dst)
    shutil.copy2(cur, dst)
    _write_meta(dst, {"key": obj.ppd.key, "object": obj.name,
                      "kept": time.strftime("%Y-%m-%d %H:%M:%S")})
    return dst


# ------------------------------------------------------------------ merging the PSD
class VisibleMerger(compose.Merger):
    """compose.Merger, but hidden layers stay hidden (Photoshop, not Procreate)."""

    def children(self, items, y0, y1, override=None):
        out = np.zeros((y1 - y0, self.psd.W, 4), np.float32)
        i = 0
        while i < len(items):
            base = items[i]
            i += 1
            clipped = []
            while i < len(items) and items[i].clip and not items[i].group:
                clipped.append(items[i])
                i += 1
            if not base.visible:
                continue
            px = self.node(base, y0, y1)
            for c in clipped:
                if c.visible:
                    compose.composite(px, self.psd.pixels(c, y0, y1), c.blend,
                                      c.opacity / 255, atop=True)
            compose.composite(out, px, base.blend, base.opacity / 255)
        return out


def psd_groups(path):
    """Names of the PSD's groups, then its layers, top first."""
    with open(path, "rb") as f:
        psd = compose.PSD(f.read())
    nodes = list(reversed(list(psd.walk())))
    return [n.name for n in nodes if n.group] + [n.name for n in nodes if not n.group]


def merge(path, group, progress=None):
    """The group merged: straight uint8 RGBA (H, W, 4), top row first."""
    with open(path, "rb") as f:
        psd = compose.PSD(f.read())
    root = psd.find(group)
    if root is None:
        tops = ", ".join(n.name for n in reversed(psd.roots))
        raise RuntimeError(f'No layer or group "{group}" in {os.path.basename(path)} '
                           f"(it has: {tops})")
    m = VisibleMerger(psd)
    out = np.empty((psd.H, psd.W, 4), np.uint8)
    for y0 in range(0, psd.H, compose.BAND):
        y1 = min(psd.H, y0 + compose.BAND)
        if root.group:
            px = m.children(root.children, y0, y1)
            psd.apply_mask(root, px, y0, y1)
        else:
            px = psd.pixels(root, y0, y1)
        out[y0:y1, :, :3] = np.clip(compose._straight(px) * 255 + 0.5, 0, 255)
        out[y0:y1, :, 3] = np.clip(px[..., 3] * 255 + 0.5, 0, 255)
        if progress:
            progress(y1 / psd.H)
    return out


def _image_rows(path, w, h):
    """An image file as straight uint8 RGBA (h, w, 4), top row first, its values untouched."""
    img = bpy.data.images.load(path, check_existing=False)
    try:
        img.colorspace_settings.name = 'Non-Color'
        if tuple(img.size) != (w, h):
            img.scale(w, h)
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)
    finally:
        bpy.data.images.remove(img)
    px = px.reshape(h, w, 4)[::-1]
    return np.clip(px * 255 + 0.5, 0, 255).astype(np.uint8)


def over_background(top, back_path):
    """Where `top` is not opaque, the image at back_path shows through. In place."""
    a = top[..., 3]
    if (a == 255).all():
        return top
    h, w = a.shape
    back = _image_rows(back_path, w, h)
    for y in range(0, h, compose.BAND):
        t = top[y:y + compose.BAND].astype(np.float32)
        b = back[y:y + compose.BAND, :, :3].astype(np.float32)
        ta = t[..., 3:] / 255
        top[y:y + compose.BAND, :, :3] = np.clip(t[..., :3] * ta + b * (1 - ta) + 0.5, 0, 255)
        top[y:y + compose.BAND, :, 3] = 255
    return top


def _bands(px):
    for y in range(0, len(px), compose.BAND):
        yield px[y:y + compose.BAND]


# ------------------------------------------------------------------ the operations
def stylize(obj, psd_path, group, progress=None):
    """The PSD's group becomes obj's ALB; the ALB from before is kept. Returns seconds."""
    t0 = time.perf_counter()
    if not os.path.isfile(psd_path):
        raise RuntimeError(f"PSD not found: {psd_path}")
    orig = keep_original(obj)
    px = merge(psd_path, group, progress)
    over_background(px, orig)
    h, w = px.shape[:2]
    tmp = idn.tex_path(obj, KIND) + ".part.png"
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    compose.write_png(tmp, w, h, _bands(px))
    del px
    if (w, h) != (idn.SIZE, idn.SIZE):          # a 4K PSD: the ALB stays 8K
        tmp8 = tmp + ".8k.png"
        links.scale_file(tmp, tmp8, idn.colorspace(KIND))
        os.replace(tmp8, tmp)
    bake.install(obj, KIND, tmp)
    cur = current_alb(obj)
    meta = read_meta(orig)
    size, mtime = _stat(cur)
    meta.update({"key": obj.ppd.key, "object": obj.name, "psd": psd_path, "group": group,
                 "stylized": time.strftime("%Y-%m-%d %H:%M:%S"), "psd_size": [w, h],
                 "sha1": _sha1(cur), "size": size, "mtime_ns": mtime})
    _write_meta(orig, meta)
    return time.perf_counter() - t0


def restore(obj):
    """The kept original becomes the ALB again (the stylized one goes to textures/_previous)."""
    orig = find_original(obj)
    if not orig:
        raise RuntimeError(f"No original ALB kept for {obj.name}")
    tmp = idn.tex_path(obj, KIND) + ".part.png"
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    shutil.copy2(orig, tmp)
    bake.install(obj, KIND, tmp)
    meta = read_meta(orig)
    for k in ("sha1", "size", "mtime_ns", "stylized"):
        meta.pop(k, None)
    _write_meta(orig, meta)
