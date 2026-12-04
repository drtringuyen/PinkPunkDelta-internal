"""Datablocks written to and read from hand-off .blend files, and cleaned up after."""
import os
import re

import bpy

ID_KINDS = ("objects", "meshes", "materials", "images", "node_groups", "textures", "actions",
            "libraries")


def snapshot():
    return {k: set(getattr(bpy.data, k)) for k in ID_KINDS}


def purge_new(before):
    """IDs a load brought in (since snapshot `before`) that nothing uses: gone."""
    for _ in range(3):              # a material freed frees its images and groups next round
        for k in ID_KINDS:
            coll = getattr(bpy.data, k)
            for idb in set(coll) - before[k]:
                try:
                    if k == "libraries":        # the hand-off file itself, once appended
                        if not any(i.library == idb for kk in ID_KINDS[:-1]
                                   for i in getattr(bpy.data, kk)):
                            coll.remove(idb)
                    elif idb.users == 0:
                        coll.remove(idb)
                except ReferenceError:
                    pass


def write(path, ids):
    """ids into a .blend at path (paths in it relative), written beside and swapped in."""
    tmp = path[:-len(".blend")] + ".part.blend"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    bpy.data.libraries.write(tmp, set(ids), path_remap='RELATIVE_ALL', fake_user=False)
    os.replace(tmp, path)


def append_objects(path, names):
    """The objects `names` of the .blend at path, appended (not linked). Missing ones skipped."""
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = [n for n in names if n in src.objects]
    return [o for o in dst.objects if o is not None]


def link_object(path, name):
    """The object `name` of the .blend at path, linked (once)."""
    for o in bpy.data.objects:
        if o.name == name and o.library is not None and same(lib_path(o.library), path):
            return o
    if not os.path.isfile(path):
        raise RuntimeError(f"No file at {path}")
    with bpy.data.libraries.load(path, link=True, relative=True) as (src, dst):
        if name not in src.objects:
            raise RuntimeError(f"{os.path.basename(path)} has no object '{name}'")
        dst.objects = [name]
    return dst.objects[0]


def collection(name):
    """This file's collection `name`, made (in the scene) when there is none."""
    c = bpy.data.collections.get(name)
    if c is None or c.library is not None:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    return c


def same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def safe_name(name):
    """name usable as a file name on every system."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "Part"


def image_path(img):
    """The image's file, absolute (a linked image's beside its library), '' when none."""
    fp = img.filepath_raw or img.filepath
    return os.path.normpath(bpy.path.abspath(fp, library=img.library)) if fp else ""


def rel(path):
    """path relative to this .blend ('//...'), as it is when on another drive."""
    try:
        return bpy.path.relpath(path)
    except ValueError:
        return path


def lib_path(lib):
    return os.path.normpath(bpy.path.abspath(lib.filepath))


def images_of(obj):
    """The file images obj's materials use."""
    return {n.image for s in obj.material_slots if s.material and s.material.node_tree
            for n in s.material.node_tree.nodes
            if n.type == 'TEX_IMAGE' and n.image and n.image.source == 'FILE'}


def drop(obj):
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


def id_collections():
    """Every bpy.data collection of IDs a library can bring (not screens and the like)."""
    for attr in dir(bpy.data):
        ids = getattr(bpy.data, attr, None)
        if isinstance(ids, bpy.types.bpy_prop_collection) and attr not in ("libraries",
                                                                            "window_managers",
                                                                            "screens",
                                                                            "workspaces"):
            if len(ids) and isinstance(ids[0], bpy.types.ID):
                yield ids
