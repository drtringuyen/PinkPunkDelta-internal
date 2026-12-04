"""An object's PSD sheet: built from its textures, and textures taken back from one. The layers
are pipeline.STACK; the pixel work and the PSD file format are pipekit's (texsheet, psd).

Out   the Procreate file of an object, at the Send Size (8K or 4K), named <name>_k<key>.psd.
      From the top: UV layout (25 %, its name carries the key too), then a group per texture
      in the order the shader stacks them - SHD (50 % gray, shown Overlay), TEX, ALB, BASE (the
      parts' Mid, a guide), NOR (hidden). Each group holds the texture as it is now; the artist
      adds layers inside the groups. Per PC, each layer can be left out or built at lower
      detail (stack()).
Back  deliver(): the textures of an unpacked PSD (STACK.unpack) become the object's, 8K, in
      its textures folder; ALB's and TEX's blend modes go to the shader.

Used by LiveLink (send, receive), Advance Setup (a sheet's PSD, Pack, Unpack) and Bake."""
import os
import shutil

import bpy
import numpy as np

from . import bands, links, material
from . import identity as idn
from .pipeline import STACK
from .pipekit.core import hooks
from .pipekit.psd import write as psd
from .pipekit.texsheet import images

UV_OPACITY = STACK["UV"].opacity        # 25 %
LAYERS = STACK.order                    # UV, SHD, TEX, ALB, BASE, NOR: top first, as in the PSD
ISLAND_GROW = 8         # px kept around the UV islands: sampling at an edge stays clean
_srgb = images.srgb
grow = images.grow
clear_outside = images.clear_outside
upscale = images.upscale
pixels_of = images.pixels_of


def pixels(img, size=idn.SIZE):
    """The image's file as top-down uint8 RGBA, scaled to `size` when it is not."""
    return images.pixels_of(idn.abspath(img), img.colorspace_settings.name, size)


def uv_layout(obj, size=idn.SIZE, width=3):
    """The UV edges of obj as lines on a transparent layer (black, readable on any ALB)."""
    return images.uv_layout(obj.data, idn.bake_uv(obj), size, width)


def base_layer(obj, size=idn.SIZE):
    """BASE: every part flat in its Mid color, drawn over the UV layout. Only a guide in
    Procreate - Blender colors these parts from the ramps."""
    me = obj.data
    if me.uv_layers.get(idn.bake_uv(obj)) is None or not len(me.polygons):
        return np.zeros((size, size, 4), np.uint8)
    pids = np.zeros(len(me.polygons), np.int32)
    a = me.attributes.get(bands.ATTR)
    if a is not None and a.domain == 'FACE' and a.data_type == 'INT':
        a.data.foreach_get("value", pids)
    lookup = {p.pid: (*_srgb(p.mid), 1.0) for p in idn.all_parts(obj)}
    colors = np.array([lookup.get(int(v), lookup[0]) for v in pids], np.float32)
    return images.uv_faces(me, idn.bake_uv(obj), colors, size)


def stack(obj, size=idn.SIZE, settings=None):
    """The layers of the PSD, top first, as Procreate shows them; and its preview.
    settings: {layer: {"on": bool, "detail": 1 | 2 | 4}} (livelink.core.psd_layers), None =
    every layer, full detail. A layer is built at size / detail, then scaled up to size."""
    for o in idn.sheet_pieces(obj):
        if o.mode == 'EDIT':
            o.update_from_editmode()

    def on(k):
        return STACK.on(k, settings)

    def detail(k):
        return STACK.detail(k, size, settings)

    px = {}
    for k in idn.KINDS:
        img = idn.image(obj, k)
        if on(k) and img and os.path.isfile(idn.abspath(img)):
            f = detail(k)
            px[k] = upscale(pixels(img, size // f), f)
        else:
            px[k] = None
    pieces = idn.sheet_pieces(obj)      # a sheet (Advance Setup): every piece painted on it
    f = detail("BASE")
    base = None
    for o in pieces:                    # also ALB's islands and the preview
        b = upscale(base_layer(o, size // f), f)
        base = b if base is None else np.where(b[..., 3:4] > 0, b, base)
    if px["ALB"] is not None and base[..., 3].any():
        clear_outside(px["ALB"], grow(base[..., 3] > 0, ISLAND_GROW))
    f = detail("UV")
    uv = None
    if on("UV"):
        for o in pieces:
            u = upscale(uv_layout(o, size // f, width=max(1, 3 // f)), f)
            uv = u if uv is None else np.maximum(uv, u)
    layers = STACK.items({**px, "UV": uv, "BASE": base}, size, idn.short_key(obj), settings)
    preview = base
    for k in ("ALB", "TEX"):
        if px[k] is not None and on(k):
            preview = psd.under(px[k], preview)
    return layers, preview


def prepare(obj, path, size=idn.SIZE, settings=None):
    """Writes the PSD for Procreate to `path`; returns it."""
    layers, preview = stack(obj, size, settings)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    psd.write(tmp, size, layers, preview)
    os.replace(tmp, path)
    return path


# ------------------------------------------------------------------ back into Blender
def install(obj, kind, tmp):
    """The finished file `tmp` becomes obj's texture: on disk, in the .blend, in the material."""
    if links.locked():
        os.remove(tmp)
        raise RuntimeError(links.LOCK_MESSAGE)
    path = idn.tex_path(obj, kind)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    links.set_aside(path)
    os.replace(tmp, path)
    img = idn.image(obj, kind)
    if img is None:
        img = bpy.data.images.load(path, check_existing=True)
        idn.set_image(obj, kind, img)
    if img.packed_file:
        img.unpack(method='REMOVE')
    if img.source != 'FILE':
        img.source = 'FILE'
    img.filepath = idn.relpath(path)
    img.name = os.path.basename(path)
    img.reload()
    img.colorspace_settings.name = idn.colorspace(kind)
    material.show_images(obj)
    for o in idn.sheet_pieces(obj)[1:]:     # the other pieces on the sheet show it too
        idn.set_image(o, kind, img)
        material.show_images(o)
    return img


def put(obj, kind, path):
    """The received image becomes obj's texture: 8K, in the textures folder, linked."""
    tmp = idn.tex_path(obj, kind) + ".part.png"
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    note = ""
    if psd.png_size(path) == (idn.SIZE, idn.SIZE):
        shutil.copyfile(path, tmp)
    else:
        links.scale_file(path, tmp, idn.colorspace(kind))
        note = " (scaled to 8K)"
    install(obj, kind, tmp)
    return kind + note


def remove_files(item):
    for p in item["files"].values():
        try:
            os.remove(p)
        except OSError:
            pass


def deliver(obj, item, kind=""):
    """An unpacked PSD or image (item, see pipekit.texsheet.spec.Stack.unpack) into obj.
    Its temporary files are removed. Returns the message."""
    done = [put(obj, k or kind, p) for k, p in item["files"].items()]
    sh = idn.sheet_of(obj)
    if sh is not None and idn.owns_sheet(sh):   # Pack: these came from a PSD, not Blender
        hooks.call("sheet.unpacked", sh, [k or kind for k in item["files"]], default=None)
    note = ""
    for k, (mode, opacity, label) in item.get("blend", {}).items():
        if k not in item["files"]:
            continue
        d = obj.ppd
        setattr(d, k.lower() + "_blend", mode)
        setattr(d, k.lower() + "_opacity", opacity)
        if mode != 'MIX' or opacity < 1:
            note += f" {k} keeps {label} {opacity * 100:.0f} % in Blender."
    remove_files(item)
    return f"✓ {obj.name}: {', '.join(done)} updated.{note}{item.get('note', '')}"
