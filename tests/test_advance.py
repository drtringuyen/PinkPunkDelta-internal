"""blender -b --factory-startup -P tests/test_advance.py   (works in a temp folder only)

Advance Setup end to end: a project, a working file with two pieces on one sheet and its
high-poly in 00.HighMesh, a bake, the sheet's PSD (make, find, unpack, conflicts), Send Back,
Receive in the master, a rig, Send Out, Receive from Master, a new topology back with its
weights, Export."""
import os
import shutil
import sys
import tempfile
import time
import traceback

import numpy as np

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "addons"))
import PinkPunkDelta_internal as addon          # noqa: E402

addon.register()
from PinkPunkDelta_internal import identity as idn, links          # noqa: E402
from PinkPunkDelta_internal.modules.advance_setup import (export, operators, project,  # noqa
                                                          transfer)
from PinkPunkDelta_internal.modules.bakenlink import bake           # noqa: E402
from PinkPunkDelta_internal import psdsheet as prepare           # noqa: E402
from PinkPunkDelta_internal.modules.livelink import core          # noqa: E402
from PinkPunkDelta_internal.pipeline import STACK                 # noqa: E402
from PinkPunkDelta_internal.pipekit.devicelink import watch       # noqa: E402

idn.SIZE = 512          # small bakes: the logic is the same
tmp = tempfile.mkdtemp(prefix="ppd_adv_")
P = os.path.join(tmp, "Asset")
MASTER = os.path.join(P, "Asset.blend")
WORK = os.path.join(P, "01.Bake", "Work.blend")


def ok(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        raise AssertionError(what)


def select(objs, active):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active


def open_(path):
    bpy.ops.wm.open_mainfile(filepath=path)


def run():
    print("project")
    os.makedirs(P)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.save_as_mainfile(filepath=MASTER)
    bpy.ops.ppd.adv_new_project()
    ok(os.path.isfile(os.path.join(P, idn.PROJECT_FILE)), "ppd_project.json")
    ok(all(os.path.isdir(os.path.join(P, d)) for d in ("00.HighMesh", "01.Bake",
                                                        "02.FinalTextures")), "folders")
    ok(project.role() == 'MASTER', "this is the master")
    cfg = project.read_json(os.path.join(P, idn.PROJECT_FILE))
    cfg["export"] = "../Delivery"
    project.write_json(os.path.join(P, idn.PROJECT_FILE), cfg)

    print("working file")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.save_as_mainfile(filepath=WORK)
    ok(project.role() == 'WORK' and project.this_rel() == "01.Bake/Work.blend", "a working file")
    src_tex = os.path.join(tmp, "src", "paint.png")
    os.makedirs(os.path.dirname(src_tex))
    im = bpy.data.images.new("paint", 64, 64)
    im.generated_color = (0.8, 0.1, 0.1, 1)
    im.filepath_raw, im.file_format = src_tex, 'PNG'
    im.save()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=1.0)
    high = bpy.context.object
    high.name = "High"
    m = bpy.data.materials.new("metal")
    m.use_nodes = True
    t = m.node_tree.nodes.new("ShaderNodeTexImage")
    t.image = im
    m.node_tree.links.new(t.outputs[0], m.node_tree.nodes["Principled BSDF"].inputs[0])
    high.data.materials.append(m)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=0.98)
    a = bpy.context.object
    a.name = "A"
    bpy.ops.ppd.setup_current()
    bpy.ops.mesh.primitive_cube_add(size=0.5, location=(0, 0, 0.8))
    b = bpy.context.object
    b.name = "B"
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.uv.smart_project()
    bpy.ops.object.mode_set(mode='OBJECT')
    for v in b.data.uv_layers.active.uv:        # B's islands in a corner (they overlap A's
        v.vector = v.vector * 0.2 + v.vector.__class__((0.8, 0.8))      # - only a test)
    bpy.ops.ppd.setup_current()
    for o in (a, b):
        o.ppd.original, o.ppd.cage = high, 0.1
    ok(not links.locked(), "a project file is never locked")

    print("high-poly to 00.HighMesh")
    lib, linked = project.externalize(high)
    ok(os.path.isfile(lib) and linked.library is not None, "linked from " + os.path.basename(lib))
    ok(a.ppd.original == linked and b.ppd.original == linked, "pieces bake from the link")
    ok(os.path.isfile(os.path.join(P, "00.HighMesh", "textures", "paint.png")), "its texture too")
    ok(linked.library.filepath.startswith("//"), "library path relative " + linked.library.filepath)
    ok("High" not in [o.name for o in bpy.data.objects if o.library is None], "no local copy")

    print("bring the high-poly back, edit it, offload it again")
    ok(project.high_lib(linked) == os.path.normpath(lib), "linked from 00.HighMesh")
    local = project.bring_back(linked)
    ok(local.library is None and local.name == "High", "local again")
    ok(a.ppd.original == local and b.ppd.original == local, "pieces follow it")
    ok("High.blend" not in [x.name for x in bpy.data.libraries], "the library went")
    img = local.data.materials[0].node_tree.nodes["Image Texture"].image
    ok(img.library is None and local.data.library is None, "its mesh and image local too")
    ok(img.filepath.startswith("//") and os.path.isfile(idn.abspath(img)) and
       "00.HighMesh" in idn.abspath(img), "its texture still found " + img.filepath)
    n_verts = len(local.data.vertices)
    local.data.vertices[0].co.z += 0.5          # an edit here
    lib, linked = project.externalize(local)
    ok(linked.library is not None and a.ppd.original == linked, "offloaded again")
    ok(len(linked.data.vertices) == n_verts and abs(linked.data.vertices[0].co.z - 1.5) < 1e-4,
       "the edit is in 00.HighMesh")

    print("sheet")
    sh = project.new_sheet("Body")
    project.assign([a, b], sh)
    ok(a.ppd.sheet == b.ppd.sheet == sh.sid and idn.owns_sheet(sh), "both on it, owned here")
    ok(idn.tex_path(a, "ALB") == idn.tex_path(b, "ALB") ==
       os.path.join(P, "02.FinalTextures", "Body", "ALB_Body.png"), "one texture path")
    ok(os.path.isfile(os.path.join(P, "02.FinalTextures", "Body", "sheet.json")), "sheet.json")

    print("bake the sheet")
    for k in idn.BAKED:
        bake.bake_kind(bpy.context, a, k)
    alb = os.path.join(P, "02.FinalTextures", "Body", "ALB_Body.png")
    ok(os.path.isfile(alb), "ALB_Body.png")
    ok(a.ppd.alb == b.ppd.alb and a.ppd.alb is not None, "one image for both pieces")
    ok(b.ppd.material.node_tree.nodes["PPD_ALB"].image == a.ppd.alb, "B shows it")
    ok(not [x for x in bpy.data.objects if x.library is None and x.name.startswith("High")],
       "the bake's appended high-poly is gone")
    ok(a.ppd.alb.filepath.startswith("//"), "relative " + a.ppd.alb.filepath)

    print("PSD")
    psd_path = project.build_psd(sh, size=512)
    ok(psd_path == os.path.join(P, "Body.psd") and os.path.isfile(psd_path), "Body.psd")
    ok(project.psd_key(psd_path) == sh.sid[:6], "its UV layer carries the sheet's key")
    other = os.path.join(tmp, "renamed in photoshop.psd")
    shutil.copy2(psd_path, other)
    g, how = project.guess_sheet(other)
    ok(g == sh and how == "its UV layer", "a renamed PSD finds its sheet")
    msg = project.unpack_psd(other, sh)
    ok(msg.startswith("✓"), msg)
    shutil.copy2(psd_path, os.path.join(P, "Body (1).psd"))
    ok(project.psd_conflicts(sh) == ["Body (1).psd"], "conflict copy seen")
    project.check_out(sh)
    ok(project.psd_state(sh)[2] == project.who(), "checked out")
    project.release(sh)
    ok(not project.psd_state(sh)[2], "released")

    print("pack")
    drive = os.path.join(tmp, "PPD_Procreate")
    os.makedirs(drive, exist_ok=True)
    core.watch_folder = lambda: drive
    st = project.pack_state(sh, fresh=True)
    ok(not st["stale"], f"made, then unpacked: nothing to pack {st}")

    def paint(img, color):
        w, h = img.size
        px = np.array(img.pixels[:], np.float32).reshape(h, w, 4)
        px[10:60, 10:60] = color
        img.pixels.foreach_set(px.ravel())
        ok(img.is_dirty, f"{img.name} painted")

    paint(a.ppd.alb, (1, 0, 0, 1))
    shd_png = idn.sheet_tex_path(sh, "SHD")
    paint(a.ppd.shd, (0.9, 0.9, 0.9, 1))
    st = project.pack_state(sh, fresh=True)
    ok(st["stale"] and set(st["dirty"]) == {"ALB", "SHD"}, f"not packed: {st['dirty']}")
    notes = project.pack(sh)
    ok(sum("layer 'Blender" in n for n in notes) == 2, "; ".join(notes))
    ok(not a.ppd.alb.is_dirty, "the painting was saved first")
    ok(os.path.isfile(os.path.join(P, "_previous", "Body.psd")), "the PSD before in _previous")
    with open(psd_path, "rb") as f:
        data = f.read()
    raw = STACK.raw(data)
    for k in ("ALB", "SHD"):
        e, h = raw.group(k)
        top = raw.layers[h - 1]
        ok(top.name.startswith("Blender"), f"{k}: '{top.name}' on top of its group")
        now = prepare.pixels_of(idn.sheet_tex_path(sh, k), idn.colorspace(k), raw.W)
        flat = STACK.flat(data, k)
        ok(int(np.abs(now.astype(int) - flat.astype(int)).max()) <= project.PACK_TOLERANCE,
           f"{k}: the PSD looks like Blender's texture")
    e, h = raw.group("SHD")
    ok(raw.layers[h].blend == "over", "SHD's Overlay moved to its group")
    found = STACK.extract(data, kinds=["SHD"], stage=lambda ext: os.path.join(tmp, "x" + ext))[0]
    ok(found["SHD"]["mode"] == "over", "Blender still gets SHD as Overlay")
    ok(not project.pack_state(sh, fresh=True)["stale"], "packed")
    ok(project.pack(sh)[-1].startswith("Up to date"), "again: nothing to pack")

    print("send: the packed PSD, for the iPad")
    small = STACK.for_device(data, 256, drop=["NOR"])
    sraw = STACK.raw(small)
    ok((sraw.W, sraw.H) == (256, 256) and sraw.group("NOR") is None, "half size, no NOR")
    ok(sraw.group("ALB") is not None and
       raw.layers[raw.group("ALB")[1] - 1].name == sraw.layers[sraw.group("ALB")[1] - 1].name,
       "the layers came along")
    ok(STACK.flat(small, "ALB").shape == (256, 256, 4), "readable")

    print("auto receive off: a PSD from Procreate waits")
    calls = []

    class FakeLink:
        def receive(self, *args, **kw):
            calls.append(args)
            return "✓"

    ipad = os.path.join(drive, idn.canvas_name(a) + ".psd")
    with open(ipad, "wb") as f:
        f.write(small)
    old = time.time() - 5
    os.utime(ipad, (old, old))
    w = watch.Watcher(FakeLink(), lambda n, key="": a.name, lambda m: None,
                      os.path.join(tmp, "record.json"), lambda: drive, lambda: False)
    w.path = drive               # _run() sets it; the test calls look() itself
    w.look()
    w.look()
    ok(not calls and w.arrived, "only announced")
    st = project.pack_state(sh, fresh=True)
    ok(st["stale"] and st["procreate"] and st["procreate"][1] == ipad, "Pack sees it")

    print("pack: Procreate's PSD becomes the base")
    notes = project.pack(sh)
    ok(any(n.startswith("Base:") for n in notes) and any("NOR: kept" in n for n in notes),
       "; ".join(notes))
    with open(psd_path, "rb") as f:
        packed = STACK.raw(f.read())
    ok(packed.W == idn.SIZE and packed.group("NOR") is not None, "back at full size, NOR kept")
    ok(project.read_sheet(sh)["unpacked"] < os.path.getmtime(psd_path),
       "not in Blender yet: Unpack PSD lights up")
    w.auto = lambda: True
    w.look()
    ok(calls, "auto receive on: taken in")

    print("split a piece: it stays on the sheet")
    dup = a.copy()
    dup.data = a.data.copy()
    bpy.context.collection.objects.link(dup)
    links.sync_all()
    ok(dup.ppd.key != a.ppd.key and dup.ppd.sheet == sh.sid and dup.ppd.alb == a.ppd.alb,
       "own key, same sheet and textures")
    bpy.data.objects.remove(dup)

    print("send back")
    n = transfer.send_back()
    ok(n == 2, f"{n} pieces")
    bpy.ops.wm.save_mainfile()
    akey, sid = a.ppd.key, sh.sid       # plain strings: the objects go with the file

    print("master receives")
    open_(MASTER)
    back = transfer.back_waiting()
    ok(len(back) == 1 and back[0][2], "Work sent something new")
    lines = transfer.receive("01.Bake/Work.blend")
    print("   ", lines)
    ma = next(o for o in idn.objects() if o.ppd.key == akey)
    ok(ma.name == "A" and ma.ppd.work_file == "01.Bake/Work.blend", "piece A, its working file")
    ok(ma.ppd.original is None, "no high-poly in the master")
    ok("High" not in bpy.data.meshes, "not even its mesh")
    ok(idn.sheet_by_id(sid) is not None and not idn.owns_sheet(idn.sheet_by_id(sid)),
       "the master knows the sheet, does not own it")
    ok(idn.abspath(ma.ppd.alb) == alb and ma.ppd.alb.filepath.startswith("//"),
       "ALB from the sheet, relative " + ma.ppd.alb.filepath)
    ok(idn.sheet_problem(ma) != "", "the master may not paint it")
    ok(not operators.path_problems(), f"paths: {operators.path_problems()}")
    ok(not transfer.back_waiting()[0][2], "taken")

    print("rig")
    bpy.ops.object.armature_add(location=(0, 0, 0))
    rig = bpy.context.object
    ma.parent = rig
    md = ma.modifiers.new("Armature", 'ARMATURE')
    md.object = rig
    vg = ma.vertex_groups.new(name="Bone")
    vg.add(list(range(len(ma.data.vertices))), 1.0, 'REPLACE')
    bpy.ops.wm.save_mainfile()

    print("send out")
    files = transfer.send_out([ma], open_file=False)
    ok(files == ["01.Bake/Work.blend"], str(files))

    print("working file receives from the master")
    open_(WORK)
    ok(transfer.out_waiting() is not None, "the master sent something")
    lines = transfer.receive_from_master()
    print("   ", lines)
    wa = next(o for o in idn.objects() if o.ppd.key == akey)
    ok("Bone" in wa.vertex_groups, "the rigger's weights came along")
    ok(any(o.name == "A_old" for o in bpy.data.collections["old version"].objects),
       "old version kept")
    ok(transfer.out_waiting() is None, "taken")
    select([wa], wa)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.subdivide()
    bpy.ops.object.mode_set(mode='OBJECT')
    nverts = len(wa.data.vertices)
    transfer.send_back()
    bpy.ops.wm.save_mainfile()

    print("master takes the new topology")
    open_(MASTER)
    transfer.receive("01.Bake/Work.blend")
    ma = next(o for o in idn.objects() if o.ppd.key == akey)
    ok(len(ma.data.vertices) == nverts, f"{nverts} vertices")
    ok(ma.parent is not None and ma.parent.type == 'ARMATURE', "parent kept")
    ok(any(x.type == 'ARMATURE' for x in ma.modifiers), "Armature modifier kept")
    ok(ma.modifiers[0].type == 'ARMATURE', "and first")
    g = ma.vertex_groups["Bone"].index
    w = [e.weight for v in ma.data.vertices for e in v.groups if e.group == g]
    ok(len(w) == nverts and min(w) > 0.99, f"weights on every new vertex ({len(w)})")
    ok(len([m for m in bpy.data.materials if m.name.startswith("MAT_A")]) == 1, "one MAT_A")
    ok(not operators.path_problems(), f"paths: {operators.path_problems()}")
    bpy.ops.wm.save_mainfile()

    print("export")
    blend, lines = export.export(export.destination(), 256)
    ok(os.path.isfile(blend) and blend == os.path.join(tmp, "Delivery", "Asset.blend"), blend)
    ok("Asset_Body_ALB.png" in lines and not any("_2." in x for x in lines), str(lines))
    open_(blend)
    imgs = [i for i in bpy.data.images if i.source == 'FILE']
    ok(imgs and all(i.filepath.startswith("//Textures") and
                    os.path.isfile(bpy.path.abspath(i.filepath)) for i in imgs),
       "relative, found: " + ", ".join(i.filepath for i in imgs))
    ok(tuple(next(i for i in imgs if "ALB" in i.name).size) == (256, 256), "scaled")
    ok(not idn.in_project(), "the delivery is no project")

    print("export, packed")
    open_(MASTER)
    blend, lines = export.export(export.destination(), 256, pack=True)
    dl = os.path.join(tmp, "Delivery")
    ok(not os.path.isdir(os.path.join(dl, "Textures")), "no Textures folder beside it")
    ok(any(n.startswith("Textures_") for n in os.listdir(os.path.join(dl, "_previous"))),
       "the earlier Textures went to _previous")
    ok(not os.path.isfile(blend + "1"), "no .blend1")
    open_(blend)
    imgs = [i for i in bpy.data.images if i.source == 'FILE']
    ok(imgs and all(i.packed_file is not None for i in imgs), "every texture packed")
    ok(all(i.filepath.replace("\\", "/").startswith("//Textures/") for i in imgs),
       "unpacks to //Textures: " + ", ".join(i.filepath for i in imgs))
    alb = next(i for i in imgs if "ALB" in i.name)
    ok(alb.name == "Asset_Body_ALB.png" and tuple(alb.size) == (256, 256),
       f"clean name, scaled, readable: {alb.name} {tuple(alb.size)}")
    ok(not idn.in_project(), "the delivery is no project")
    print("ALL OK")


try:
    run()
except Exception:
    traceback.print_exc()
    print("FAILED")
    sys.exit(1)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
sys.exit(0)
