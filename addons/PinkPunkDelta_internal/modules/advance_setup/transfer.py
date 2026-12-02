"""Advance Setup: working files and the master hand pieces to each other, like MultiCamProject's
Send Out / Send Back - through files in 01.Bake/_handoff, matched by the piece's key, never by
its name.

Working file  Send Back      every piece (mesh, modifiers, material, shader, parts, sheet) ->
                             <file>.back.blend + .json; the sheets' sheet.json are written.
Master        Receive        a piece the master has: only its mesh, modifiers and shading are
                             replaced - the object, its parent, constraints and Armature
                             modifiers stay, vertex weights are carried over to the new mesh.
                             A new piece lands in a collection named after its working file.
Master        Send Out       the rigger's mesh of the selected pieces -> <file>.out.blend, and
                             the working file opens in a new Blender.
Working file  Receive from   each piece takes the master's mesh; its old mesh is kept in the
              Master         'old version' collection.
"""
import os
import subprocess
import time

import bpy

from ... import identity as idn
from ... import links, material
from . import project

OLD_COLLECTION = "old version"
_ID_KINDS = ("objects", "meshes", "materials", "images", "node_groups", "textures", "actions",
             "libraries")


def _snapshot():
    return {k: set(getattr(bpy.data, k)) for k in _ID_KINDS}


def _purge_new(before):
    """IDs a load brought in that nothing uses: gone."""
    for _ in range(3):              # a material freed frees its images and groups next round
        for k in _ID_KINDS:
            coll = getattr(bpy.data, k)
            for idb in set(coll) - before[k]:
                try:
                    if k == "libraries":        # the hand-off file itself, once appended
                        if not any(i.library == idb for kk in _ID_KINDS[:-1]
                                   for i in getattr(bpy.data, kk)):
                            coll.remove(idb)
                    elif idb.users == 0:
                        coll.remove(idb)
                except ReferenceError:
                    pass


class rest_pose:
    """with rest_pose(): every armature in its rest position - pieces placed by a pose would
    carry the pose into the mesh."""
    def __enter__(self):
        self.old = [(a, a.pose_position) for a in bpy.data.armatures if a.library is None]
        for a, _p in self.old:
            a.pose_position = 'REST'
        bpy.context.view_layer.update()

    def __exit__(self, *exc):
        for a, p in self.old:
            a.pose_position = p
        bpy.context.view_layer.update()


def _copy_props(src, dst, skip=()):
    for p in src.bl_rna.properties:
        k = p.identifier
        if k in skip or k == "rna_type":
            continue
        if p.type == 'COLLECTION':
            if p.is_readonly and hasattr(getattr(dst, k), "add"):
                cd = getattr(dst, k)
                cd.clear()
                for it in getattr(src, k):
                    _copy_props(it, cd.add())
            continue
        if p.type == 'POINTER' and p.is_readonly:
            sub_src, sub_dst = getattr(src, k), getattr(dst, k)
            if isinstance(sub_src, bpy.types.PropertyGroup):
                _copy_props(sub_src, sub_dst)
            continue
        if p.is_readonly:
            continue
        try:
            setattr(dst, k, getattr(src, k))
        except (AttributeError, TypeError, ValueError):
            pass


def copy_ppd(src, dst):
    """Everything the add-on keeps on src (colors, parts, sheet, material, images) onto dst -
    but dst's key, Original and working file."""
    _copy_props(src.ppd, dst.ppd, skip=("key", "original", "work_file", "received"))


def _copy_modifier(md, obj):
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
        md = dst_obj.modifiers.new("PPD_WEIGHTS", 'DATA_TRANSFER')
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


# ------------------------------------------------------------------ working file -> master
def pieces_here():
    return sorted((o for o in idn.objects() if o.ppd.sheet), key=lambda o: o.name)


def _piece_copy(o, keep_modifiers=True):
    c = o.copy()
    c.data = o.data.copy()
    c.animation_data_clear()
    c.parent = None
    c.matrix_world = o.matrix_world.copy()
    c.ppd.original = None
    for md in list(c.modifiers):
        if md.type == 'ARMATURE' or not keep_modifiers:
            c.modifiers.remove(md)
    c.constraints.clear()
    return c


def _write(path, ids):
    tmp = path[:-len(".blend")] + ".part.blend"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    bpy.data.libraries.write(tmp, set(ids), path_remap='RELATIVE_ALL', fake_user=False)
    os.replace(tmp, path)


def send_back():
    """Every piece of this working file -> the master's inbox. Returns how many."""
    rel = project.this_rel()
    if project.role() != 'WORK':
        raise RuntimeError("Send Back is for working files of a project")
    pieces = pieces_here()
    if not pieces:
        raise RuntimeError("No pieces here: put objects on a sheet first")
    blend, js = project.back_paths(rel)
    copies, info = [], []
    with rest_pose():
        for o in pieces:
            c = _piece_copy(o)
            c.ppd.work_file = rel
            copies.append(c)
            info.append({"key": o.ppd.key, "name": o.name, "sheet": o.ppd.sheet,
                         "copy": c.name})
    owned = [sh for sh in idn.scene_data().sheets if idn.owns_sheet(sh)]
    try:
        _write(blend, copies)
    finally:
        for c in copies:
            mesh = c.data
            bpy.data.objects.remove(c)
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)
    for sh in owned:
        project.write_sheet(sh)
    stamp = time.time()
    project.write_json(js, {"time": stamp, "work": rel, "by": project.who(), "pieces": info,
                            "sheets": [project.sheet_dict(sh) for sh in owned]})
    return len(pieces)


def back_waiting():
    """[(working file, its Send Back json, new since this master took it)]."""
    out = []
    for rel in project.work_files():
        _blend, js = project.back_paths(rel)
        data = project.read_json(js)
        if not data:
            continue
        stamp = str(data.get("time", ""))
        mine = [o for o in idn.objects() if o.ppd.work_file == rel]
        new = not mine or any(o.ppd.received != stamp for o in mine) or \
            {p["key"] for p in data.get("pieces", [])} - {o.ppd.key for o in mine}
        out.append((rel, data, bool(new)))
    return out


def _collection(name):
    c = bpy.data.collections.get(name)
    if c is None or c.library is not None:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    return c


def _replace(m, c, report):
    """Master piece m takes c's mesh, modifiers and shading."""
    old_mesh = m.data
    old_mats = {s.material for s in m.material_slots if s.material}
    old_tree = m.ppd.bands
    new = c.data
    new.transform(m.matrix_world.inverted() @ c.matrix_world)
    if m.vertex_groups:
        try:
            n = transfer_weights(m, c)
            if len(new.vertices) != len(old_mesh.vertices):
                report.append(f"{m.name}: new topology, {n} vertex groups carried over")
        except RuntimeError as e:
            report.append(f"{m.name}: weights not carried over ({e})")
    keep = {g.name for g in m.vertex_groups}
    m.data = new
    new.name = old_mesh.name
    for md in list(m.modifiers):
        if md.type != 'ARMATURE':
            m.modifiers.remove(md)
    for md in c.modifiers:
        if md.type != 'ARMATURE':
            _copy_modifier(md, m)
    for i, s in enumerate(c.material_slots):
        if i < len(m.material_slots) and m.material_slots[i].link == 'OBJECT':
            m.material_slots[i].material = s.material
    copy_ppd(c, m)
    for g in keep - {g.name for g in m.vertex_groups}:
        m.vertex_groups.new(name=g)
    if old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)
    for mat in old_mats:
        if mat.users == 0:
            bpy.data.materials.remove(mat)
    if old_tree is not None and old_tree.users == 0 and old_tree != m.ppd.bands:
        bpy.data.node_groups.remove(old_tree)


def receive(rel):
    """The master takes what working file `rel` sent back. Returns the report lines."""
    if project.role() != 'MASTER':
        raise RuntimeError("Receive is for the master")
    blend, js = project.back_paths(rel)
    data = project.read_json(js)
    if not data or not os.path.isfile(blend):
        raise RuntimeError(f"{rel} sent nothing back yet")
    for d in data.get("sheets", []):
        project.take_sheet(d)
    by_key = {o.ppd.key: o for o in idn.objects() if o.ppd.key}    # before the load
    before = _snapshot()
    names = [p["copy"] for p in data.get("pieces", [])]
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        dst.objects = [n for n in names if n in src.objects]
    incoming = [c for c in dst.objects if c is not None]
    real = {p["key"]: p["name"] for p in data.get("pieces", [])}  # copies are 'A.001'
    stamp = str(data.get("time", ""))
    report, updated, added = [], [], []
    with links.paused(), rest_pose():
        for c in incoming:
            m = by_key.get(c.ppd.key)
            if m is not None:
                _replace(m, c, report)
                bpy.data.objects.remove(c)
                updated.append(m)
            else:
                _collection(project._stem(rel)).objects.link(c)
                c.name = real.get(c.ppd.key, c.name)
                c.data.name = c.name
                c.ppd.work_file = rel
                added.append(c)
        for o in updated + added:
            o.ppd.work_file = rel
            o.ppd.received = stamp
            project.show_sheet(o)
            links.sync_object(o)
    _purge_new(before)
    keys = {c["key"] for c in data.get("pieces", [])}
    gone = [o.name for o in idn.objects() if o.ppd.work_file == rel and o.ppd.key not in keys]
    lines = [f"{rel}: {len(updated)} updated, {len(added)} new"
             + (f", {len(gone)} no longer there" if gone else "")]
    if added:
        lines.append("New, not rigged yet: " + ", ".join(o.name for o in added))
    if gone:
        lines.append("Gone in the working file (kept here): " + ", ".join(gone))
    return lines + report


# ------------------------------------------------------------------ master -> working file
def send_out(objs, open_file=True):
    """The master's mesh of objs -> their working files. Returns the working files."""
    if project.role() != 'MASTER':
        raise RuntimeError("Send Out is for the master")
    groups = {}
    for o in objs:
        if o.ppd.work_file:
            groups.setdefault(o.ppd.work_file, []).append(o)
    if not groups:
        raise RuntimeError("None of these pieces came from a working file")
    for rel, group in groups.items():
        blend, js = project.out_paths(rel)
        copies, info = [], []
        with rest_pose():
            for o in group:
                c = _piece_copy(o, keep_modifiers=False)
                copies.append(c)
                info.append({"key": o.ppd.key, "name": o.name, "copy": c.name})
        try:
            _write(blend, copies)
        finally:
            for c in copies:
                mesh = c.data
                bpy.data.objects.remove(c)
                if mesh.users == 0:
                    bpy.data.meshes.remove(mesh)
        project.write_json(js, {"time": time.time(), "master": project.this_rel(),
                                "by": project.who(), "pieces": info})
        if open_file:
            path = idn.project_abs(rel)
            if os.path.isfile(path):
                subprocess.Popen([bpy.app.binary_path, path])
    return list(groups)


def out_waiting():
    """The master's Send Out for this working file, when not taken yet: its json or None."""
    if project.role() != 'WORK':
        return None
    _blend, js = project.out_paths(project.this_rel())
    data = project.read_json(js)
    if not data:
        return None
    stamp = str(data.get("time", ""))
    keys = {p["key"] for p in data.get("pieces", [])}
    mine = [o for o in idn.objects() if o.ppd.key in keys]
    return data if any(o.ppd.received != stamp for o in mine) else None


def receive_from_master():
    """Each piece takes the master's mesh; the old one goes to 'old version'. Returns lines."""
    data = out_waiting()
    if data is None:
        raise RuntimeError("Nothing new from the master")
    blend, _js = project.out_paths(project.this_rel())
    by_key = {o.ppd.key: o for o in idn.objects() if o.ppd.key}    # before the load
    before = _snapshot()
    names = [p["copy"] for p in data.get("pieces", [])]
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        dst.objects = [n for n in names if n in src.objects]
    stamp = str(data.get("time", ""))
    old_coll = None
    lines = []
    with links.paused():
        for c in [c for c in dst.objects if c is not None]:
            w = by_key.get(c.ppd.key)
            if w is None:
                lines.append(f"{c.name}: no piece with its key here")
                bpy.data.objects.remove(c)
                continue
            if old_coll is None:
                old_coll = _collection(OLD_COLLECTION)
                old_coll.hide_viewport = True
            old = w.data
            keep = w.copy()             # the old version, as it was
            keep.data = old
            keep.name = f"{w.name}_old"
            keep.ppd.is_setup = False
            keep.modifiers.clear()
            old_coll.objects.link(keep)
            new = c.data
            new.transform(w.matrix_world.inverted() @ c.matrix_world)
            new.materials.clear()
            for mat in old.materials:
                new.materials.append(mat)
            old.name = f"{old.name}_old"
            w.data = new
            new.name = w.name
            w.ppd.received = stamp
            bpy.data.objects.remove(c)
            lines.append(f"{w.name}: the master's mesh ({len(new.vertices)} vertices)")
    _purge_new(before)
    return lines
