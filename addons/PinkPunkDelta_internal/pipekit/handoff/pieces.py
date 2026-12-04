"""A piece: a mesh object that travels between .blend files, found again by its key (never by
its name). Here: copying one to send it, taking over what came back, carrying weights, and
fingerprints that tell whether a mesh or its weights changed."""
import hashlib
import struct
from array import array

import bpy
from mathutils import Matrix

from . import rig as rg


# ------------------------------------------------------------------ the space of a file
def space(key):
    """Where this file's space sits in the master's (a 4x4 matrix, identity when unset),
    stored on the first scene as ID property `key`. A working file keeps its pieces where its
    high-poly is - baking is world space - while the master may place them elsewhere."""
    v = bpy.data.scenes[0].get(key) if bpy.data.scenes else None
    if v is None or len(v) != 16:
        return Matrix.Identity(4)
    v = list(v)
    return Matrix((v[0:4], v[4:8], v[8:12], v[12:16]))


def set_space(key, m):
    bpy.data.scenes[0][key] = [float(x) for row in m for x in row]


# ------------------------------------------------------------------ copying
def copy_props(src, dst, skip=()):
    """Every writable property of a PropertyGroup (nested groups and collections too)."""
    for p in src.bl_rna.properties:
        k = p.identifier
        if k in skip or k == "rna_type":
            continue
        if p.type == 'COLLECTION':
            if p.is_readonly and hasattr(getattr(dst, k), "add"):
                cd = getattr(dst, k)
                cd.clear()
                for it in getattr(src, k):
                    copy_props(it, cd.add())
            continue
        if p.type == 'POINTER' and p.is_readonly:
            sub_src, sub_dst = getattr(src, k), getattr(dst, k)
            if isinstance(sub_src, bpy.types.PropertyGroup):
                copy_props(sub_src, sub_dst)
            continue
        if p.is_readonly:
            continue
        try:
            setattr(dst, k, getattr(src, k))
        except (AttributeError, TypeError, ValueError):
            pass


def copy_modifier(md, obj):
    n = obj.modifiers.new(md.name, md.type)
    for p in md.bl_rna.properties:
        k = p.identifier
        if p.is_readonly or k in ("name", "type", "rna_type"):
            continue
        try:
            setattr(n, k, getattr(md, k))
        except (AttributeError, TypeError, ValueError):
            pass
    if md.type == 'NODES':
        try:
            keys = md.keys()        # Blender 5: node inputs are no ID properties any more
        except TypeError:
            keys = ()
        for k in keys:
            try:
                n[k] = md[k]
            except (TypeError, KeyError):
                pass
    return n


def travel_copy(o, keep_modifiers=True):
    """A copy of piece o to write into a hand-off file: own mesh, no animation, no parent, no
    constraints, no Armature modifier (the rig is linked, never sent)."""
    c = o.copy()
    c.data = o.data.copy()
    c.animation_data_clear()
    c.parent = None
    c.matrix_world = o.matrix_world.copy()
    for md in list(c.modifiers):
        if md.type == 'ARMATURE' or not keep_modifiers:
            c.modifiers.remove(md)
    c.constraints.clear()
    return c


def remove_copies(copies):
    for c in copies:
        mesh = c.data
        bpy.data.objects.remove(c)
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh)


# ------------------------------------------------------------------ weights
def transfer_weights(src_obj, dst_obj):
    """src_obj's vertex weights onto dst_obj's mesh (single user), by the nearest face. dst_obj
    is placed at src_obj for it; its own modifiers do not take part."""
    names = [g.name for g in src_obj.vertex_groups]
    if not names:
        return 0
    root = bpy.context.scene.collection
    linked = dst_obj.name not in root.objects
    if linked:
        root.objects.link(dst_obj)
    dst_obj.matrix_world = src_obj.matrix_world.copy()
    for n in names:
        if n not in dst_obj.vertex_groups:
            dst_obj.vertex_groups.new(name=n)
    hidden = [(m, m.show_viewport) for o in (src_obj, dst_obj) for m in o.modifiers]
    try:
        for m, _v in hidden:            # the bare meshes: no tubes, no pose
            m.show_viewport = False
        md = dst_obj.modifiers.new("PIPEKIT_WEIGHTS", 'DATA_TRANSFER')
        dst_obj.modifiers.move(len(dst_obj.modifiers) - 1, 0)
        md.object = src_obj
        md.use_object_transform = True
        md.use_vert_data = True
        md.data_types_verts = {'VGROUP_WEIGHTS'}
        md.vert_mapping = 'POLYINTERP_NEAREST'
        md.layers_vgroup_select_src = 'ALL'
        md.layers_vgroup_select_dst = 'NAME'
        bpy.context.view_layer.update()
        with bpy.context.temp_override(object=dst_obj, active_object=dst_obj,
                                       selected_objects=[dst_obj],
                                       selected_editable_objects=[dst_obj]):
            bpy.ops.object.modifier_apply(modifier=md.name)
    finally:
        for m, v in hidden:
            m.show_viewport = v
        if linked:
            root.objects.unlink(dst_obj)
    return len(names)


# ------------------------------------------------------------------ fingerprints
def weights_print(o):
    """o's vertex weights as a short fingerprint ('' without vertex groups)."""
    if o is None or o.type != 'MESH' or not o.vertex_groups:
        return ""
    h = hashlib.md5("|".join(g.name for g in o.vertex_groups).encode())
    for v in o.data.vertices:
        for e in v.groups:
            h.update(struct.pack("<iif", v.index, e.group, round(e.weight, 4)))
    return h.hexdigest()


def mesh_print(o):
    """o's mesh - points, faces, UVs, weights - as a short fingerprint."""
    m = o.data
    co = array('f', [0.0]) * (len(m.vertices) * 3)
    m.vertices.foreach_get("co", co)
    h = hashlib.md5(co.tobytes())
    h.update(f"{len(m.vertices)} {len(m.edges)} {len(m.polygons)}".encode())
    uv = m.uv_layers.active
    if uv is not None:
        a = array('f', [0.0]) * (len(uv.uv) * 2)
        uv.uv.foreach_get("vector", a)
        h.update(a.tobytes())
    h.update(weights_print(o).encode())
    return h.hexdigest()


def weight_conflict(m, sent, base):
    """Weights came in (`sent`: their fingerprint), but m's changed since the sender got them
    (`base`): one side's weights have to go."""
    mine = weights_print(m)
    return bool(mine and sent and mine != sent and mine != base)


# ------------------------------------------------------------------ taking over
def take_over(m, c, report, clash=False, weights='WORK', copy_extra=None, matrix=None):
    """Piece m takes c's mesh, modifiers and shading; m itself (name, parent, constraints,
    Armature modifier) stays. c was just loaded: its matrix_basis is right (matrix_world is
    not evaluated yet), or give `matrix`. Weights: c's when it has any - unless they clash
    with m's newer ones and `weights` is 'MASTER' - else m's carried over by position.
    copy_extra(c, m): the add-on's own data on the object. Returns m's old mesh."""
    old_mesh = m.data
    old_mats = {s.material for s in m.material_slots if s.material}
    new = c.data
    new.transform(m.matrix_world.inverted() @ (matrix if matrix is not None else c.matrix_basis))
    theirs = bool(c.vertex_groups)
    if m.vertex_groups and (not theirs or (clash and weights == 'MASTER')):
        try:
            n = transfer_weights(m, c)
            if clash:
                report.append(f"{m.name}: kept the master's weights, the working file's "
                              "were dropped")
            elif len(new.vertices) != len(old_mesh.vertices):
                report.append(f"{m.name}: new topology, {n} vertex groups carried over")
        except RuntimeError as e:
            report.append(f"{m.name}: weights not carried over ({e})")
    elif clash:
        report.append(f"{m.name}: the working file's weights replaced the master's newer ones")
    keep = {g.name for g in m.vertex_groups}
    m.data = new
    new.name = old_mesh.name
    for md in list(m.modifiers):
        if md.type != 'ARMATURE':
            m.modifiers.remove(md)
    for md in c.modifiers:
        if md.type != 'ARMATURE':
            copy_modifier(md, m)
    rg.place_armature(m)
    for i, s in enumerate(c.material_slots):
        if i < len(m.material_slots) and m.material_slots[i].link == 'OBJECT':
            m.material_slots[i].material = s.material
    if copy_extra is not None:
        copy_extra(c, m)
    for g in keep - {g.name for g in m.vertex_groups}:
        m.vertex_groups.new(name=g)
    if old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)
    for mat in old_mats:
        if mat.users == 0:
            bpy.data.materials.remove(mat)


def keep_old(w, collection, suffix="_old", prepare=None):
    """A copy of piece w as it is now (its mesh, no modifiers) put in `collection`: the old
    version, before w takes a new mesh. prepare(copy): before it is linked (no piece any more)."""
    old = w.data
    keep = w.copy()
    keep.data = old
    keep.name = f"{w.name}{suffix}"
    if prepare is not None:
        prepare(keep)
    keep.parent = None
    keep.matrix_world = w.matrix_world.copy()
    keep.modifiers.clear()
    collection.objects.link(keep)
    return keep


def swap_mesh(w, c, suffix="_old"):
    """w takes c's mesh (c just loaded, see take_over), keeping w's materials; c goes."""
    old = w.data
    new = c.data
    new.transform(w.matrix_world.inverted() @ c.matrix_basis)
    new.materials.clear()
    for mat in old.materials:
        new.materials.append(mat)
    old.name = f"{old.name}{suffix}"
    w.data = new
    new.name = w.name
    bpy.data.objects.remove(c)
    return new
