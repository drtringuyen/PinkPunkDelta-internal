"""Advance Setup: working files and the master hand pieces to each other, like MultiCamProject's
Send Out / Send Back - through files in 01.Bake/_handoff, matched by the piece's key, never by
its name.

Master        Send to        the selected placeholders (bound to their high-poly by Source
              Working File   Mesh) -> a working file, new or not; their high-poly goes to
                             00.HighMesh (linked there) and leaves the master.
Working file  Send Back      every set-up piece (mesh, modifiers, material, shader, parts,
                             sheet, weights) -> <file>.back.blend + .json; sheet.json written.
Master        Receive        a piece the master has: only its mesh, modifiers and shading are
                             replaced - the object, its parent, constraints and Armature
                             modifiers stay. Weights: the working file's when it has any (it
                             got the rig), else the master's carried over to the new mesh.
                             A new piece lands in a collection named after its working file,
                             bound to the rig when its vertex groups name its bones.
Master        Send Out       the rigger's mesh (with weights) of the selected pieces ->
                             <file>.out.blend; the master is saved, so the rig can be linked.
Working file  Receive from   each piece takes the master's mesh (the old one goes to 'old
              Master         version'), new pieces arrive with their linked high-poly, and the
                             rig is linked from the master as a library override: posable and
                             weight-paintable, never editable here.
"""
import hashlib
import os
import struct
import subprocess
import time
from array import array

import bpy
from mathutils import Matrix

from ... import identity as idn
from ... import links, material
from . import project

LAYOUT = "ppd_layout"           # scene ID property of a working file: see layout()
OLD_COLLECTION = "old version"
RIG_COLLECTION = "Rig (master)"
HIGH_COLLECTION = "High"
PIECES_COLLECTION = "Pieces"
WORKER = os.path.join(os.path.dirname(__file__), "new_work_worker.py")
_ID_KINDS = ("objects", "meshes", "materials", "images", "node_groups", "textures", "actions",
             "libraries")


def layout():
    """Where this working file's space sits in the master (a 4x4 matrix, identity when unset).
    A working file keeps its pieces where its high-poly is - baking is world space - while the
    master may place them elsewhere; meshes cross between them through this matrix, and the
    linked rig is put at its inverse so its bones meet the pieces here."""
    v = bpy.data.scenes[0].get(LAYOUT) if bpy.data.scenes else None
    if v is None or len(v) != 16:
        return Matrix.Identity(4)
    v = list(v)
    return Matrix((v[0:4], v[4:8], v[8:12], v[12:16]))


def set_layout(m):
    bpy.data.scenes[0][LAYOUT] = [float(x) for row in m for x in row]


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
    _copy_props(src.ppd, dst.ppd, skip=("key", "original", "work_file", "received",
                                        "base_weights", "sent"))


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


# ------------------------------------------------------------------ the rig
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


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _lib_path(lib):
    return os.path.normpath(bpy.path.abspath(lib.filepath))


def find_rig(name, master_rel):
    """This working file's override of the master's armature `name`, or None."""
    path = idn.project_abs(master_rel)
    for o in bpy.data.objects:
        ol = o.override_library
        if o.type != 'ARMATURE' or ol is None or ol.reference is None:
            continue
        ref = ol.reference
        if ref.name == name and ref.library is not None and _same(_lib_path(ref.library), path):
            return o
    return None


def link_rig(name, master_rel):
    """The master's armature `name`, linked and overridden here (once), in 'Rig (master)'.
    A local armature of that name (an old copy) is replaced by it. Returns the override."""
    ov = find_rig(name, master_rel)
    if ov is None:
        path = idn.project_abs(master_rel)
        if not os.path.isfile(path):
            raise RuntimeError(f"No master at {master_rel}")
        with bpy.data.libraries.load(path, link=True, relative=True) as (src, dst):
            if name not in src.objects:
                raise RuntimeError(f"The master has no armature '{name}' (saved?)")
            dst.objects = [name]
        linked = dst.objects[0]
        coll = _collection(RIG_COLLECTION)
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
    """The rig as the master has it now (saved): its library read again. Returns how many."""
    libs = {o.override_library.reference.library for o in bpy.data.objects
            if o.type == 'ARMATURE' and o.override_library is not None
            and o.override_library.reference is not None
            and o.override_library.reference.library is not None}
    for lib in libs:
        lib.reload()
    return len(libs)


def _pick_rig(names):
    """The master's armature whose bones the vertex group names fit best, or None."""
    best, hits = None, 0
    for a in bpy.data.objects:
        if a.type != 'ARMATURE' or a.library is not None:
            continue
        n = len(set(names) & {b.name for b in a.data.bones})
        if n > hits:
            best, hits = a, n
    return best


# ------------------------------------------------------------------ high-poly sources
def link_high(lib_rel, name):
    """A high-poly source from 00.HighMesh, linked here (once) in 'High'."""
    path = idn.project_abs(lib_rel)
    for o in bpy.data.objects:
        if o.name == name and o.library is not None and _same(_lib_path(o.library), path):
            break
    else:
        if not os.path.isfile(path):
            raise RuntimeError(f"No high-poly at {lib_rel}")
        with bpy.data.libraries.load(path, link=True, relative=True) as (src, dst):
            if name not in src.objects:
                raise RuntimeError(f"{lib_rel} has no object '{name}'")
            dst.objects = [name]
        o = dst.objects[0]
    if not o.users_scene:
        _collection(HIGH_COLLECTION).objects.link(o)
    return o


def _drop(obj):
    """obj out of this file, with its mesh, materials and images when nothing else uses them;
    a linked one with its library when that is left unused."""
    lib = obj.library
    mesh = obj.data
    mats = [s.material for s in obj.material_slots if s.material]
    images = {n.image for m in mats if m.node_tree for n in m.node_tree.nodes
              if n.type == 'TEX_IMAGE' and n.image}
    bpy.data.objects.remove(obj)
    if lib is not None:
        if not any(i.library == lib and i.users for coll in (bpy.data.objects, bpy.data.meshes,
                                                             bpy.data.materials)
                   for i in coll):
            bpy.data.libraries.remove(lib)
        return
    if mesh is not None and mesh.users == 0:
        bpy.data.meshes.remove(mesh)
    for m in mats:
        if m.users == 0:
            bpy.data.materials.remove(m)
    for img in images:
        if img.users == 0:
            bpy.data.images.remove(img)


# ------------------------------------------------------------------ working file -> master
def pieces_here():
    """Every set-up mesh of this file: Send Back takes them all, on a sheet or not."""
    return sorted(idn.objects(), key=lambda o: o.name)


def no_sheet():
    return [o for o in pieces_here() if not o.ppd.sheet]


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
        raise RuntimeError("No pieces here: set up objects first")
    blend, js = project.back_paths(rel)
    copies, info = [], []
    lay = layout()
    with rest_pose():
        for o in pieces:
            c = _piece_copy(o)
            c.matrix_world = lay @ o.matrix_world       # copies travel in the master's space
            c.ppd.work_file = rel
            copies.append(c)
            info.append({"key": o.ppd.key, "name": o.name, "sheet": o.ppd.sheet,
                         "copy": c.name, "rig": rig_name(o),
                         "weights": weights_print(o), "base": o.ppd.base_weights})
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
    for o in pieces:
        o.ppd.sent = mesh_print(o)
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


def weight_conflict(m, info):
    """The working file sent weights, but the rigger changed m's since that file got them:
    one side's weights have to go."""
    mine = weights_print(m)
    theirs = info.get("weights", "")
    return bool(mine and theirs and mine != theirs and mine != info.get("base", ""))


def _replace(m, c, report, info, weights='WORK'):
    """Master piece m takes c's mesh, modifiers and shading. Weights: c's when it has any
    (the working file got the rig and may have reweighted) - unless they clash with the
    rigger's newer ones and `weights` is 'MASTER' - else m's carried over by position."""
    old_mesh = m.data
    old_mats = {s.material for s in m.material_slots if s.material}
    old_tree = m.ppd.bands
    new = c.data
    # c was just loaded: its matrix_world is not evaluated yet (identity), its basis is right
    new.transform(m.matrix_world.inverted() @ c.matrix_basis)
    theirs = bool(c.vertex_groups)
    clash = weight_conflict(m, info)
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
            _copy_modifier(md, m)
    place_armature(m)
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


def receive_conflicts(rel):
    """The pieces whose weights clash on a Receive from `rel` (see weight_conflict)."""
    _blend, js = project.back_paths(rel)
    data = project.read_json(js)
    by_key = {o.ppd.key: o for o in idn.objects() if o.ppd.key}
    return [by_key[p["key"]].name for p in data.get("pieces", [])
            if p.get("key") in by_key and weight_conflict(by_key[p["key"]], p)]


def receive(rel, weights='WORK'):
    """The master takes what working file `rel` sent back. Returns the report lines.
    weights: whose weights win where both changed them ('WORK' or 'MASTER')."""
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
    pieces = data.get("pieces", [])
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        dst.objects = [p["copy"] for p in pieces if p["copy"] in src.objects]
    infos = {p["key"]: p for p in pieces}
    incoming = [c for c in dst.objects if c is not None]
    stamp = str(data.get("time", ""))
    report, updated, added = [], [], []
    with links.paused(), rest_pose():
        for c in incoming:
            info = infos.get(c.ppd.key, {})
            m = by_key.get(c.ppd.key)
            if m is not None:
                _replace(m, c, report, info, weights)
                bpy.data.objects.remove(c)
                updated.append(m)
            else:
                _collection(project._stem(rel)).objects.link(c)
                c.name = info.get("name", c.name)          # copies are 'A.001'
                c.data.name = c.name
                c.ppd.work_file = rel
                added.append(c)
                if c.vertex_groups:             # split off a rigged piece: rig it too
                    rig = bpy.data.objects.get(info.get("rig", ""))
                    if rig is None or rig.type != 'ARMATURE' or rig.library is not None:
                        rig = _pick_rig([g.name for g in c.vertex_groups])
                    if rig is not None:
                        bind(c, rig)
                        report.append(f"{c.name}: rigged to {rig.name} (its weights came along)")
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
    unrigged = [o.name for o in added if rig_of(o) is None]
    if unrigged:
        lines.append("New, not rigged yet: " + ", ".join(unrigged))
    if gone:
        lines.append("Gone in the working file (kept here): " + ", ".join(gone))
    return lines + report


# ------------------------------------------------------------------ master -> working file
def _send(rel, objs, highs=None):
    """objs' meshes (weights included, no rig) -> <rel>.out.blend + .json. highs: {object:
    {"lib", "name"}} - the high-poly each new piece bakes from."""
    blend, js = project.out_paths(rel)
    copies, info = [], []
    with rest_pose():
        for o in objs:
            new = o.ppd.work_file != rel        # a placeholder: its modifiers come along
            c = _piece_copy(o, keep_modifiers=new)
            copies.append(c)
            info.append({"key": o.ppd.key, "name": o.name, "copy": c.name,
                         "rig": rig_name(o), "high": (highs or {}).get(o)})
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


def _open(rel):
    path = idn.project_abs(rel)
    if os.path.isfile(path):
        subprocess.Popen([bpy.app.binary_path, path])


def work_rel(name):
    stem = idn.safe_part(os.path.splitext(name.strip())[0])
    return f"{project.BAKE}/{stem}.blend"


def send_new(objs, name, open_file=True):
    """The master's placeholders objs -> working file `name` (made when there is none).
    Each one's Source Mesh goes to 00.HighMesh, is linked there and leaves the master -
    unless a placeholder staying here still bakes from it. Returns (rel, report lines)."""
    if project.role() != 'MASTER':
        raise RuntimeError("Send to Working File is for the master")
    objs = [o for o in objs if o.type == 'MESH' and o.library is None and o.ppd.is_setup]
    if not objs:
        raise RuntimeError("Select set-up placeholders")
    rel = work_rel(name)
    taken = [o.name for o in objs if o.ppd.work_file and o.ppd.work_file != rel]
    if taken:
        raise RuntimeError("Already in another working file: " + ", ".join(taken))
    path = idn.project_abs(rel)
    new_file = not os.path.isfile(path)
    lines = []
    highs, libs = {}, {}
    for o in objs:
        src = o.ppd.original
        if src is None:
            lines.append(f"{o.name}: no Source Mesh - pick it in the working file")
            continue
        if src not in libs:
            lib = project.write_high(src) if src.library is None else _lib_path(src.library)
            libs[src] = {"lib": project.rel_to_project(lib), "name": src.name}
        highs[o] = libs[src]
        if not o.ppd.key:
            o.ppd.key = idn.new_key()
    _send(rel, objs, highs)
    if new_file:
        _make_work(path)
        lines.insert(0, f"{rel} made with {len(objs)} pieces")
    else:
        lines.insert(0, f"{len(objs)} pieces sent to {rel}: Receive from Master there")
    for o in objs:
        o.ppd.work_file = rel
        o.ppd.original = None
    for src, h in libs.items():
        if any(p.ppd.original == src for p in idn.objects()):
            lines.append(f"{src.name} stays: another placeholder here bakes from it")
            continue
        lines.append(f"{src.name} -> {h['lib']}, gone from the master")
        _drop(src)
    if open_file:
        _open(rel)
    return rel, lines


def _make_work(path):
    """A new working file at `path`, made in a background Blender: an empty scene that takes
    the master's Send Out at once (pieces, their linked high-poly, the rig)."""
    pkg = __name__.split(".")[0]
    addons = os.path.dirname(os.path.dirname(os.path.abspath(idn.__file__)))
    cmd = [bpy.app.binary_path, "-b", "--factory-startup", "--python", WORKER, "--",
           path, addons, pkg]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if "PPD_NEW_WORK_OK" not in r.stdout:
        tail = (r.stdout + r.stderr).strip().splitlines()[-8:]
        raise RuntimeError("Making the working file failed: " + " | ".join(tail))


def send_out(objs, open_file=True):
    """The master's mesh of objs (weights included) -> their working files. Returns them.
    Save the master first when they are rigged: the working file links the rig from it."""
    if project.role() != 'MASTER':
        raise RuntimeError("Send Out is for the master")
    groups = {}
    for o in objs:
        if o.ppd.work_file:
            groups.setdefault(o.ppd.work_file, []).append(o)
    if not groups:
        raise RuntimeError("None of these pieces came from a working file")
    for rel, group in groups.items():
        _send(rel, group)
        if open_file:
            _open(rel)
    return list(groups)


def unsaved_rig(objs):
    """objs are rigged and the master has unsaved changes: the working file would link the
    rig as last saved."""
    return bpy.data.is_dirty and any(rig_of(o) is not None for o in objs)


TAKEN = "ppd_out_taken"         # scene ID property: the last Send Out this file took


def out_waiting():
    """The master's Send Out for this working file, when not taken yet: its json or None."""
    if project.role() != 'WORK':
        return None
    _blend, js = project.out_paths(project.this_rel())
    data = project.read_json(js)
    if not data:
        return None
    stamp = str(data.get("time", ""))
    taken = bpy.data.scenes[0].get(TAKEN)
    if taken is not None:
        return data if taken != stamp else None
    keys = {p["key"] for p in data.get("pieces", [])}      # a file from before TAKEN
    here = {o.ppd.key: o for o in idn.objects()}
    if any(k not in here or here[k].ppd.received != stamp for k in keys):
        return data
    return None


def out_summary():
    """What Receive from Master would do: replace / changed (not sent back since) / new
    piece names, the rigs it links, and who sent it."""
    data = out_waiting() or {}
    here = {o.ppd.key: o for o in idn.objects()}
    out = {"replace": [], "changed": [], "new": [], "rigs": [], "by": data.get("by", "?")}
    for p in data.get("pieces", []):
        if p.get("rig") and p["rig"] not in out["rigs"]:
            out["rigs"].append(p["rig"])
        w = here.get(p["key"])
        if w is None:
            out["new"].append(p["name"])
            continue
        out["replace"].append(w.name)
        if w.ppd.sent != mesh_print(w):
            out["changed"].append(w.name)
    return out


def receive_from_master():
    """Each piece takes the master's mesh (the old one goes to 'old version'), new pieces
    arrive with their high-poly linked, the rig is linked from the master. Returns lines."""
    data = out_waiting()
    if data is None:
        raise RuntimeError("Nothing new from the master")
    blend, _js = project.out_paths(project.this_rel())
    if not os.path.isfile(blend):
        raise RuntimeError("The master's Send Out file is missing")
    pieces = data.get("pieces", [])
    infos = {p["key"]: p for p in pieces}
    master = data.get("master") or project.config().get("master", "")
    by_key = {o.ppd.key: o for o in idn.objects() if o.ppd.key}    # before the load
    lines = []
    rigs, highs = {}, {}
    with links.paused():
        for p in pieces:                # linked first: the purge below never sees them
            n = p.get("rig")
            if n and n not in rigs:
                try:
                    rigs[n] = link_rig(n, master)
                    lines.append(f"rig {n} linked from the master")
                except RuntimeError as e:
                    lines.append(str(e))
                    rigs[n] = None
            h = p.get("high")
            if h and p["key"] not in by_key:
                try:
                    highs[p["key"]] = link_high(h["lib"], h["name"])
                except RuntimeError as e:
                    lines.append(f"{p['name']}: {e}")
    to_here = layout().inverted()           # the master's space -> this file's
    for rig in rigs.values():
        ref = rig.override_library.reference if rig is not None else None
        if ref is not None:
            rig.matrix_basis = to_here @ ref.matrix_basis
    bpy.context.view_layer.update()
    before = _snapshot()
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        dst.objects = [p["copy"] for p in pieces if p["copy"] in src.objects]
    stamp = str(data.get("time", ""))
    old_coll = None
    with links.paused():
        for c in [c for c in dst.objects if c is not None]:
            info = infos.get(c.ppd.key, {})
            w = by_key.get(c.ppd.key)
            # c was just loaded: its matrix_world is not evaluated yet, its basis is right
            c.matrix_basis = to_here @ c.matrix_basis
            if w is None:               # new: a placeholder of the master
                _collection(PIECES_COLLECTION).objects.link(c)
                c.name = info.get("name", c.name)
                c.data.name = c.name
                c.ppd.work_file = ""
                c.ppd.original = highs.get(c.ppd.key)
                w = c
                src = w.ppd.original
                lines.append(f"{w.name}: new" + (f", bakes from {src.name}" if src else ""))
            else:
                if old_coll is None:
                    old_coll = _collection(OLD_COLLECTION)
                    old_coll.hide_viewport = True
                old = w.data
                keep = w.copy()             # the old version, as it was
                keep.data = old
                keep.name = f"{w.name}_old"
                keep.ppd.is_setup = False
                keep.parent = None
                keep.matrix_world = w.matrix_world.copy()
                keep.modifiers.clear()
                old_coll.objects.link(keep)
                new = c.data
                new.transform(w.matrix_world.inverted() @ c.matrix_basis)
                new.materials.clear()
                for mat in old.materials:
                    new.materials.append(mat)
                old.name = f"{old.name}_old"
                w.data = new
                new.name = w.name
                bpy.data.objects.remove(c)
                lines.append(f"{w.name}: the master's mesh ({len(new.vertices)} vertices)")
            rig = rigs.get(info.get("rig"))
            if rig is not None:
                bind(w, rig)
            w.ppd.received = stamp
            w.ppd.base_weights = weights_print(w)
            w.ppd.sent = mesh_print(w)
    bpy.data.scenes[0][TAKEN] = stamp
    _purge_new(before)
    return lines
