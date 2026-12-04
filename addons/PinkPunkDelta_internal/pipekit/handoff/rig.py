"""The rig: which armature deforms a piece, binding a piece to one, and the master's armature
linked into a working file as a library override - posable and weight-paintable there, never
editable."""
import os

import bpy

from . import blendio


class rest_pose:
    """with rest_pose(): every local armature in its rest position - pieces placed by a pose
    would carry the pose into the mesh."""
    def __enter__(self):
        self.old = [(a, a.pose_position) for a in bpy.data.armatures if a.library is None]
        for a, _p in self.old:
            a.pose_position = 'REST'
        bpy.context.view_layer.update()

    def __exit__(self, *exc):
        for a, p in self.old:
            a.pose_position = p
        bpy.context.view_layer.update()


def rig_of(o):
    """The armature deforming o (its Armature modifier's, else its parent), or None."""
    for md in o.modifiers:
        if md.type == 'ARMATURE' and md.object is not None:
            return md.object
    p = o.parent
    return p if p is not None and p.type == 'ARMATURE' else None


def rig_name(o):
    """The rig's name in the master: an override's is its reference's."""
    r = rig_of(o)
    if r is None:
        return ""
    ref = r.override_library.reference if r.override_library else None
    return ref.name if ref is not None else r.name


def place_armature(o):
    """o's Armature modifier first - but after leading Mirror modifiers: a half-modelled mesh
    gets its other half (and that half's .R weights) before the rig deforms it."""
    mods = list(o.modifiers)
    md = next((m for m in mods if m.type == 'ARMATURE'), None)
    if md is None:
        return
    want = 0
    for m in mods:
        if m == md:
            continue
        if m.type != 'MIRROR':
            break
        want += 1
    i = mods.index(md)
    if i != want:
        o.modifiers.move(i, want)


def bind(o, rig):
    """o deformed by rig: parented (staying where it is), its Armature modifier first (after
    any leading Mirror)."""
    mw = o.matrix_world.copy()
    if o.parent != rig:
        o.parent = rig
        o.parent_type = 'OBJECT'
        o.matrix_parent_inverse = rig.matrix_world.inverted()
        o.matrix_world = mw
    md = next((m for m in o.modifiers if m.type == 'ARMATURE'), None)
    if md is None:
        md = o.modifiers.new("Armature", 'ARMATURE')
    md.object = rig
    place_armature(o)


def find_rig(name, path):
    """This file's override of the armature `name` of the .blend at path, or None."""
    for o in bpy.data.objects:
        ol = o.override_library
        if o.type != 'ARMATURE' or ol is None or ol.reference is None:
            continue
        ref = ol.reference
        if ref.name == name and ref.library is not None and \
                blendio.same(blendio.lib_path(ref.library), path):
            return o
    return None


def link_rig(name, path, collection="Rig (master)"):
    """The armature `name` of the .blend at path (the master), linked and overridden here
    (once), in `collection`. A local armature of that name (an old copy) is replaced by it:
    what it deformed is bound to the override. Returns the override."""
    ov = find_rig(name, path)
    if ov is None:
        if not os.path.isfile(path):
            raise RuntimeError(f"No master at {path}")
        with bpy.data.libraries.load(path, link=True, relative=True) as (src, dst):
            if name not in src.objects:
                raise RuntimeError(f"The master has no armature '{name}' (saved?)")
            dst.objects = [name]
        linked = dst.objects[0]
        coll = blendio.collection(collection)
        if coll not in linked.users_collection:
            coll.objects.link(linked)
        ov = linked.override_hierarchy_create(bpy.context.scene, bpy.context.view_layer,
                                              do_fully_editable=True)
        if ov is None:
            raise RuntimeError(f"Could not override the master's '{name}'")
        for c in list(linked.users_collection):     # the override takes its place
            if c.library is None and c.override_library is None:
                c.objects.unlink(linked)
        if coll not in ov.users_collection:
            coll.objects.link(ov)
    for old in [o for o in bpy.data.objects if o.type == 'ARMATURE' and o.library is None
                and o.override_library is None and o != ov
                and (o.name == name or o.name.startswith(name + "."))]:
        for p in bpy.data.objects:
            if p.parent == old:
                bind(p, ov)
            for md in p.modifiers:
                if md.type == 'ARMATURE' and md.object == old:
                    md.object = ov
        arm = old.data
        bpy.data.objects.remove(old)
        if arm is not None and arm.users == 0:
            bpy.data.armatures.remove(arm)
    return ov


def reload_rigs():
    """The rigs as their masters have them now (saved): the libraries read again. Returns how
    many."""
    libs = {o.override_library.reference.library for o in bpy.data.objects
            if o.type == 'ARMATURE' and o.override_library is not None
            and o.override_library.reference is not None
            and o.override_library.reference.library is not None}
    for lib in libs:
        lib.reload()
    return len(libs)


def pick_rig(names):
    """The local armature whose bones the vertex group names fit best, or None."""
    best, hits = None, 0
    for a in bpy.data.objects:
        if a.type != 'ARMATURE' or a.library is not None:
            continue
        n = len(set(names) & {b.name for b in a.data.bones})
        if n > hits:
            best, hits = a, n
    return best


def unsaved(objs):
    """objs are rigged and this file has unsaved changes: a working file would link the rig
    as last saved."""
    return bpy.data.is_dirty and any(rig_of(o) is not None for o in objs)
