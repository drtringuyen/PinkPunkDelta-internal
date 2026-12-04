"""Source objects (a high-poly a piece bakes from) kept in a .blend of their own and linked
wherever they are needed: the working file stays light, and every file sees the same one.

followers(obj) -> the objects that point at obj (pieces baking from it);
retarget(follower, new): point it at the new object. Both come from the add-on."""
import os
import shutil

import bpy

from . import blendio


def write_library(obj, lib, tex_dir):
    """obj written to the .blend `lib`, its image files copied to tex_dir (packed ones written
    out) and obj's images pointed there. Returns lib."""
    if obj.library is not None or obj.type != 'MESH':
        raise RuntimeError("Only a local mesh")
    os.makedirs(tex_dir, exist_ok=True)
    for img in blendio.images_of(obj):      # the library's textures live beside it
        if img.packed_file is not None:     # packed: written out, the library stays light
            fname = blendio.safe_name(os.path.splitext(img.name)[0]) + "." + (
                img.file_format.lower().replace("jpeg", "jpg") or "png")
            dst = os.path.join(tex_dir, fname)
            if not os.path.isfile(dst):
                with open(dst, "wb") as f:
                    f.write(img.packed_file.data)
            img.unpack(method='REMOVE')
            img.filepath = bpy.path.relpath(dst)
            continue
        src = blendio.image_path(img)
        if src and os.path.isfile(src):
            dst = os.path.join(tex_dir, os.path.basename(src))
            if not os.path.isfile(dst):
                shutil.copy2(src, dst)
            img.filepath = bpy.path.relpath(dst)
    bpy.data.libraries.write(lib, {obj}, path_remap='RELATIVE_ALL', fake_user=False)
    return lib


def externalize(obj, lib, tex_dir, followers, retarget):
    """obj moved into its own .blend `lib` (see write_library) and linked back in its place:
    its collections, and every follower pointing at the linked one. Returns the linked obj."""
    images = blendio.images_of(obj)
    write_library(obj, lib, tex_dir)
    name = obj.name
    users = followers(obj)
    colls = list(obj.users_collection)
    mesh, mats = obj.data, [s.material for s in obj.material_slots if s.material]
    bpy.data.objects.remove(obj)
    if mesh.users == 0:
        bpy.data.meshes.remove(mesh)
    for m in mats:
        if m.users == 0:
            bpy.data.materials.remove(m)
    for img in images:
        if img.users == 0:
            bpy.data.images.remove(img)
    with bpy.data.libraries.load(lib, link=True, relative=True) as (src, dst):
        dst.objects = [name]
    linked = dst.objects[0]
    for c in colls or [bpy.context.scene.collection]:
        c.objects.link(linked)
    for o in users:
        retarget(o, linked)
    return linked


def library_in(obj, folder):
    """The .blend in `folder` obj is linked from, '' when it is local or linked from elsewhere."""
    lib = getattr(obj, "library", None)
    if lib is None or not folder:
        return ""
    path = blendio.lib_path(lib)
    return path if os.path.normcase(os.path.dirname(path)) == os.path.normcase(folder) else ""


def bring_back(obj, followers, retarget):
    """The opposite of externalize: a linked source becomes a local object again (appended),
    to edit or sculpt here. Followers follow it; the library goes when nothing else uses it.
    Its .blend stays on disk (other files may link it). Returns the local object."""
    lib = obj.library
    if lib is None:
        raise RuntimeError("Only a linked object")
    users = followers(obj)
    where = {img.name: blendio.image_path(img)
             for img in blendio.images_of(obj)}         # read beside the library
    local = obj.make_local()
    for o in users:
        retarget(o, local)
    others = [o for o in bpy.data.objects if o.library == lib]
    if not others:          # the library held only this source: all of it becomes local
        for ids in blendio.id_collections():
            for i in list(ids):
                if i.library == lib:
                    i.make_local()
    else:                   # the library is shared: only what this source uses
        if local.data is not None and local.data.library is not None:
            local.data = local.data.make_local()
        for s in local.material_slots:
            if s.material is not None and s.material.library is not None:
                s.material = s.material.make_local()
        for img in blendio.images_of(local):
            if img.library is not None:
                img.make_local()
    for img in blendio.images_of(local):    # a texture keeps pointing where the library had it
        src = where.get(img.name)
        if img.library is None and src and img.packed_file is None:
            img.filepath = blendio.rel(src)
    if not any(i.library == lib for ids in blendio.id_collections() for i in ids):
        bpy.data.libraries.remove(lib)
    return local
