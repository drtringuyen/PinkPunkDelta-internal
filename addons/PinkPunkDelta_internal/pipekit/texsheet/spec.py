"""No bpy: what a sheet's PSD holds, as data - a Stack of Layers, top first.

    STACK = Stack([
        Layer("UV", title="UV layout", returns=False, group=False, opacity=64,
              carries_key=True, detail=4),
        Layer("SHD", blend="over", fill=(128, 128, 128, 255)),
        Layer("ALB", keeps_blend=True),
        Layer("NOR", visible=False, background=(128, 128, 255), colorspace="Non-Color"),
    ], key_in=lambda text: ...)

A layer that `returns` is a texture: a group of that name in the PSD, merged back into one
image when the PSD comes home (masks, clipping, blend modes applied, every layer counted).
One that does not is a guide (a UV layout, a flat base color): sent, never read back.
The device may add any layers inside the groups; what it puts outside them is reported."""
import struct

import numpy as np

from ..psd import edit, read


class Layer:
    """name: the group's name in the PSD (the texture's kind). returns: read back as a texture.
    group: a group holding one layer (a texture) or one plain layer (a guide). blend / opacity
    / visible: how the content layer starts. keeps_blend: the group's blend mode and opacity
    come back with the image (the shader redoes them). background: rgb laid under it when it
    is read back (a normal map: the flat normal). fill: rgba to start with when there is no
    image yet. detail: built at size / detail by default (guides need little). carries_key:
    its name carries the sheet's key, so a renamed canvas is still found ('<title> k<key>').
    title: its name in the PSD when that is not `name`."""

    def __init__(self, name, returns=True, group=True, blend="norm", opacity=255, visible=True,
                 keeps_blend=False, background=None, fill=None, detail=1, carries_key=False,
                 colorspace="sRGB", title=None):
        self.name, self.returns, self.group = name, returns, group
        self.title = title or name
        self.blend, self.opacity, self.visible = blend, opacity, visible
        self.keeps_blend, self.background, self.fill = keeps_blend, background, fill
        self.detail, self.carries_key, self.colorspace = detail, carries_key, colorspace

    def __repr__(self):
        return f"Layer({self.name!r})"


def _or(names):
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


class Stack:
    """layers: top first. kinds: the textures read back, in the order they are delivered
    (default: every layer that returns, top first). key_in(text) -> the key in a layer name,
    or ''. ignore: top-level names (their start, any case) never reported as unused."""

    def __init__(self, layers, kinds=None, key_in=None, ignore=("background", "background color")):
        self.layers = tuple(layers)
        self.by_name = {la.name: la for la in self.layers}
        self.order = tuple(la.name for la in self.layers)
        self.kinds = tuple(kinds) if kinds else tuple(la.name for la in self.layers if la.returns)
        self.key_in = key_in or (lambda text: "")
        guides = tuple(la.title.casefold() for la in self.layers if not la.returns)
        self.ignore = tuple(i.casefold() for i in ignore) + guides

    def __getitem__(self, name):
        return self.by_name[name]

    def backgrounds(self):
        return {la.name: la.background for la in self.layers if la.background is not None}

    # -------------------------------------------------------------- reading back
    def extract(self, data, stage, kinds=None, visible_only=False):
        """read.extract with this stack's kinds, backgrounds and guides."""
        return read.extract(data, kinds or self.kinds, stage, ignore=self.ignore,
                            visible_only=visible_only, backgrounds=self.backgrounds())

    def key_of(self, data):
        """The key in the PSD's layer names (the layer that carries it), '' when none."""
        try:
            names = read.layer_names(data)
        except (ValueError, struct.error):
            return ""
        return next((k for k in map(self.key_in, names) if k), "")

    def unpack(self, stem, data, stage, visible_only=False):
        """A PSD's textures as image files (stage(ext) gives each a path): (item, '') or (None,
        the warning). item: {"stem", "psd": True, "key", "files": {kind: path}, "blend": {kind:
        (Blender mode, opacity 0-1, label)}, "note"} - the payload a device link delivers."""
        item = {"stem": stem, "psd": True, "files": {}, "note": "", "blend": {}}
        found, unused, _size = self.extract(data, stage, visible_only=visible_only)
        item["key"] = self.key_of(data)
        for kind, f in found.items():
            if not f["path"]:
                item["note"] += f" {kind} is empty, its file was kept."
                continue
            item["files"][kind] = f["path"]
            if self.by_name.get(kind) is not None and self.by_name[kind].keeps_blend:
                item["blend"][kind] = (f["blend"], f["opacity"],
                                       read.MODE_LABEL.get(f["mode"], f["mode"]))
        if unused:
            item["note"] += " Not used: " + ", ".join(unused[:4]) + \
                f" (put it in the {_or(self.kinds)} group)."
        if not found:
            return None, f"⚠ {stem}: no group named {_or(self.kinds)}"
        if not item["files"]:
            return None, f"⚠ {stem}:{item['note']}"
        return item, ""

    def flat(self, data, kind, visible_only=False):
        """One group merged as it comes back (straight RGBA uint8), or None."""
        la = self.by_name.get(kind)
        return edit.flat(data, kind, visible_only, la.background if la else None)

    # -------------------------------------------------------------- editing
    def raw(self, data):
        """The PSD for byte-exact editing; a group added goes where this stack puts it."""
        return edit.Raw(data, self.order)

    def for_device(self, data, size, drop=()):
        """The PSD as a device gets it: layers in `drop` left out, at size x size."""
        raw = self.raw(data)
        for k in drop:
            raw.drop_group(k)
        return raw.scaled(size).to_bytes()

    # -------------------------------------------------------------- writing
    def items(self, px, size, key="", settings=None):
        """The layers for psd.write, top first. px: {name: rgba uint8 or None}. A layer
        turned off in settings ({name: {"on": bool}}) is left out - except the one that
        carries the key, which stays as an empty layer. A texture without pixels starts as
        its fill, else empty."""
        settings = settings or {}
        out = []
        for la in self.layers:
            on = settings.get(la.name, {}).get("on", True)
            if not on and not la.carries_key:
                continue
            p = px.get(la.name) if on else None
            if p is None and on and la.fill is not None:
                p = np.empty((size, size, 4), np.uint8)
                p[...] = la.fill
            name = f"{la.title} k{key}" if la.carries_key else la.title
            if la.group:
                out.append({"name": la.name, "visible": la.visible,
                            "children": [{"name": la.name, "px": p, "blend": la.blend,
                                          "opacity": la.opacity}]})
            else:
                out.append({"name": name, "px": p, "opacity": la.opacity, "blend": la.blend,
                            "visible": la.visible})
        return out

    def defaults(self):
        """{name: {"on": True, "detail": the layer's}}: settings before the user changes any."""
        return {la.name: {"on": True, "detail": la.detail} for la in self.layers}

    @staticmethod
    def detail(name, size, settings=None):
        """The factor a layer is built smaller by (1, 2 or 4) as settings say (none: 1)."""
        f = (settings or {}).get(name, {}).get("detail", 1)
        return f if f in (1, 2, 4) and size % f == 0 else 1

    @staticmethod
    def on(name, settings=None):
        return (settings or {}).get(name, {}).get("on", True)
