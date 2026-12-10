"""The line nodes: the node group "GP Sketch Lines v2" (assets/ppd_lineart.blend), which breaks,
overlaps, wobbles and tapers the strokes Line Art finds. Each .blend gets its own copy."""
import os

import bpy

GROUP = "GP Sketch Lines v2"
ASSET = os.path.join(os.path.dirname(__file__), "..", "..", "assets", "ppd_lineart.blend")
MOD = "Sketch Lines"
INK = "SL_Ink"
THICKNESS = 0.012       # the group's own 0.005 is about one pixel from 25-30 m away
SEED = "Seed"


# ------------------------------------------------------------------ finding them
def modifier(o):
    """The line nodes' modifier on o, or None."""
    if o is None or o.type != 'GREASEPENCIL':
        return None
    return next((m for m in o.modifiers if m.type == 'NODES' and m.node_group
                 and m.node_group.name.startswith(GROUP)), None)


def lineart(o):
    """The Line Art modifier on o, or None."""
    if o is None or o.type != 'GREASEPENCIL':
        return None
    return next((m for m in o.modifiers if m.type == 'LINEART'), None)


def objects(scene):
    return [o for o in scene.objects if modifier(o) is not None]


def current(context):
    """What the panel shows: the active object if it has line nodes, else the scene's first."""
    o = context.active_object
    if modifier(o) is not None:
        return o
    return next(iter(objects(context.scene)), None)


def _sockets(group):
    return [i for i in group.interface.items_tree
            if i.item_type == 'SOCKET' and i.in_out == 'INPUT'
            and i.socket_type != 'NodeSocketGeometry']


def value(mod, item):
    """What layout.prop(x, "value") draws for this input of the group; None: nothing."""
    return getattr(mod.properties.inputs, item.identifier, None)


def named(mod, name):
    item = next((i for i in _sockets(mod.node_group) if i.name == name), None)
    return value(mod, item) if item is not None else None


def panels(group):
    """[(sub-panel, [inputs])] as the group has them, in its order. New inputs made in the
    node group show up in the sidebar by themselves."""
    out = [(i, []) for i in group.interface.items_tree if i.item_type == 'PANEL']
    for s in _sockets(group):
        for p, inputs in out:
            if s.parent == p:
                inputs.append(s)
    return [(p, inputs) for p, inputs in out if inputs]


# ------------------------------------------------------------------ the seed follows Boil Every
def seed_is_automatic(group):
    return not any(i.name == SEED for i in _sockets(group))


def make_seed_automatic(group):
    """The Seed input goes: the seed is the frame / Boil Every, for the wobble and the stroke
    breaks alike (0: it never changes). Call only from an UNDO operator."""
    def node(name):
        return next((n for n in group.nodes if getattr(n, "node_tree", None)
                     and n.node_tree.name.startswith(name)), None)

    boil, breaks = node("SL · Boil Seed"), node("SL · Stroke Breaks")
    if boil is None or breaks is None:
        return False
    group.links.new(boil.outputs["Seed"], breaks.inputs["Seed"])
    for item in [i for i in _sockets(group) if i.name == SEED]:
        group.interface.remove(item)
    boil.inputs["Seed"].default_value = 0
    return True


# ------------------------------------------------------------------ making them
def ensure_group():
    """The node group: this .blend's, else a copy of the add-on's. Call only from an UNDO
    operator."""
    group = bpy.data.node_groups.get(GROUP)
    if group is None:
        if not os.path.isfile(ASSET):
            raise RuntimeError("Missing: " + os.path.abspath(ASSET))
        with bpy.data.libraries.load(ASSET, link=False) as (_src, dst):
            dst.node_groups = [GROUP]
        group = bpy.data.node_groups[GROUP]
        group.use_fake_user = False
    if group.is_editable and not seed_is_automatic(group):
        make_seed_automatic(group)
    return group


def ink():
    mat = bpy.data.materials.get(INK)
    if mat is None:
        mat = bpy.data.materials.new(INK)
        bpy.data.materials.create_gpencil_data(mat)
        mat.grease_pencil.color = (0.02, 0.02, 0.02, 1.0)
    return mat


def add(o):
    """The line nodes at the end of o's modifiers, inked like its Line Art."""
    mod = modifier(o)
    if mod is not None:
        return mod
    group = ensure_group()
    mod = o.modifiers.new(MOD, 'NODES')
    mod.node_group = group
    thick = named(mod, "Thickness")
    if thick is not None:
        thick.value = THICKNESS
    la = lineart(o)
    mat = la.target_material if la is not None else None
    if mat is None and o.material_slots:
        mat = o.material_slots[0].material
    slot = named(mod, "Material")
    if slot is not None and mat is not None:
        slot.value = mat
    return mod


# ------------------------------------------------------------------ baking
def bake_slot(mod):
    """The group's Bake node on this modifier, or None."""
    return next((b for b in mod.bakes if b.node and b.node.bl_idname == 'GeometryNodeBake'),
                None)


def baked(o):
    return o is not None and "sl_baked" in o
