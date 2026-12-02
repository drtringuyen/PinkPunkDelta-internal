"""blender -b --factory-startup -P tests/test_handoff.py   (works in a temp folder only)

Advance Setup, master first: the master holds the high-poly chunks and the placeholders bound
to them; Send to Working File makes the working file (pieces, high-poly linked from
00.HighMesh, gone from the master); the working file splits a piece and sends everything
back; the master rigs and sends out; the working file links the rig (an override: posable,
not editable), reweights and sends back; the master keeps those weights - and asks when both
sides changed them."""
import os
import shutil
import sys
import tempfile
import traceback

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "addons"))
import PinkPunkDelta_internal as addon          # noqa: E402

addon.register()
from PinkPunkDelta_internal import identity as idn, links          # noqa: E402
from PinkPunkDelta_internal.modules.advance_setup import project, transfer   # noqa: E402

tmp = tempfile.mkdtemp(prefix="ppd_handoff_")
P = os.path.join(tmp, "Asset")
MASTER = os.path.join(P, "Asset.blend")
WORK = os.path.join(P, "01.Bake", "Trailer.blend")
REL = "01.Bake/Trailer.blend"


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


def piece(name):
    return next(o for o in idn.objects() if o.name == name)


def weights(o, group="Bone"):
    g = o.vertex_groups[group].index
    return [e.weight for v in o.data.vertices for e in v.groups if e.group == g]


def paint(o, w):
    o.vertex_groups["Bone"].add(list(range(len(o.data.vertices))), w, 'REPLACE')


class Layout:
    """Takes every layout call: the panels' draw code runs headless."""
    def __getattr__(self, name):
        if name == "panel":                     # header, body
            return lambda *a, **k: (Layout(), Layout())
        return lambda *a, **k: Layout()

    def __setattr__(self, name, value):
        pass


def draw_panels(what):
    from types import SimpleNamespace
    from PinkPunkDelta_internal.modules.advance_setup import ui as adv_ui
    from PinkPunkDelta_internal.modules.bakenlink import ui as bake_ui
    adv_ui._waiting["t"] = 0.0
    for cls in (adv_ui.PINKPUNKDELTA_INTERNAL_PT_AdvanceSetup,
                bake_ui.PINKPUNKDELTA_INTERNAL_PT_Bakenlink):
        cls.draw(SimpleNamespace(layout=Layout()), bpy.context)
    for o in idn.objects():
        bake_ui.draw_bake(Layout(), o, send=True)
    ok(True, f"panels draw ({what})")


def run():
    print("master with the high-poly and placeholders")
    os.makedirs(P)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.save_as_mainfile(filepath=MASTER)
    bpy.ops.ppd.adv_new_project()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=1.0)
    top = bpy.context.object
    top.name = "Top_High"
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=0.5, depth=1, location=(0, 0, -1))
    low = bpy.context.object
    low.name = "Lower_High"
    bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=6, radius=0.98)
    box = bpy.context.object
    box.name = "Box"
    bpy.ops.ppd.setup_current()
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.48, depth=1, location=(0, 0, -1))
    sup = bpy.context.object
    sup.name = "Support"
    bpy.ops.ppd.setup_current()
    box.ppd.original, sup.ppd.original = top, low
    bpy.ops.wm.save_mainfile()
    ok(transfer.find_rig("x", "Asset.blend") is None, "no rig yet")
    select([box], box)
    draw_panels("master, bound placeholders")

    print("send to a new working file")
    rel, lines = transfer.send_new([box, sup], "Trailer", open_file=False)
    print("   ", lines)
    ok(rel == REL and os.path.isfile(WORK), "Trailer.blend made")
    ok(all(os.path.isfile(os.path.join(P, "00.HighMesh", n + ".blend"))
           for n in ("Top_High", "Lower_High")), "high-poly in 00.HighMesh")
    ok("Top_High" not in bpy.data.objects and "Lower_High" not in bpy.data.objects,
       "gone from the master")
    ok(box.ppd.work_file == sup.ppd.work_file == REL, "the placeholders know their file")
    keys = {box.ppd.key: "Box", sup.ppd.key: "Support"}
    draw_panels("master, sent out")
    bpy.ops.wm.save_mainfile()

    print("the working file")
    open_(WORK)
    ok(project.role() == 'WORK', "a working file")
    ok({o.ppd.key: o.name for o in idn.objects()} == keys, "both pieces, same keys")
    wb = piece("Box")
    ok(wb.ppd.original is not None and wb.ppd.original.library is not None
       and wb.ppd.original.name == "Top_High", "Box bakes from the linked Top_High")
    ok(piece("Support").ppd.original.name == "Lower_High", "Support from Lower_High")
    ok(transfer.out_waiting() is None, "nothing waiting: taken when made")

    print("split a piece, sheets, send back")
    split = wb.copy()
    split.data = wb.data.copy()
    split.name = "Box_Lid"
    bpy.context.collection.objects.link(split)
    links.sync_all()
    ok(split.ppd.key != wb.ppd.key, "the split piece has its own key")
    sh = project.new_sheet("Trailer_Box")
    project.assign([wb, split], sh)
    ok(len(transfer.no_sheet()) == 1, "Support on no sheet yet")
    n = transfer.send_back()
    ok(n == 3, f"{n} pieces sent (one without a sheet)")
    bpy.ops.wm.save_mainfile()

    print("master receives, rigs, sends out")
    open_(MASTER)
    lines = transfer.receive(REL)
    print("   ", lines)
    ok("1 new" in lines[0] and "2 updated" in lines[0], lines[0])
    bpy.ops.object.armature_add(location=(0, 0, 0))
    rig = bpy.context.object
    rig.name = "Rig"
    for name in ("Box", "Support", "Box_Lid"):
        o = piece(name)
        o.vertex_groups.new(name="Bone")
        paint(o, 1.0)
        transfer.bind(o, rig)
    bpy.ops.wm.save_mainfile()
    ok(not transfer.unsaved_rig([piece("Box")]), "saved: the rig can be linked")
    transfer.send_out([piece("Box"), piece("Support"), piece("Box_Lid")], open_file=False)

    print("working file receives the rig")
    open_(WORK)
    s = transfer.out_summary()
    ok(sorted(s["replace"]) == ["Box", "Box_Lid", "Support"] and s["rigs"] == ["Rig"],
       str(s))
    ok(not s["changed"], "nothing changed since the Send Back")
    lines = transfer.receive_from_master()
    print("   ", lines)
    ov = transfer.find_rig("Rig", "Asset.blend")
    ok(ov is not None and ov.override_library is not None, "the rig: an override")
    wb = piece("Box")
    ok(wb.parent == ov and wb.modifiers[0].type == 'ARMATURE' and wb.modifiers[0].object == ov,
       "Box bound to it")
    ok(min(weights(wb)) > 0.99, "the master's weights came along")
    ok(wb.ppd.base_weights == transfer.weights_print(wb), "base weights noted")
    select([wb], wb)
    draw_panels("working file, rigged")
    select([ov], ov)
    try:
        bpy.ops.object.mode_set(mode='EDIT')
        editable = bpy.context.mode == 'EDIT_ARMATURE'
    except RuntimeError:
        editable = False
    ok(not editable, "the rig cannot be edited here")
    bpy.ops.object.mode_set(mode='POSE')
    ov.pose.bones[0].rotation_mode = 'XYZ'
    ov.pose.bones[0].rotation_euler.x = 0.5
    bpy.ops.object.mode_set(mode='OBJECT')
    ok(True, "but posed")
    paint(wb, 0.3)
    s = transfer.out_summary()
    ok(transfer.out_waiting() is None, "taken")
    transfer.send_back()
    bpy.ops.wm.save_mainfile()

    print("master takes the working file's weights")
    open_(MASTER)
    ok(transfer.receive_conflicts(REL) == [], "no clash: the master did not reweight")
    transfer.receive(REL)
    mb = piece("Box")
    ok(abs(max(weights(mb)) - 0.3) < 0.01, f"Box weights 0.3 ({max(weights(mb)):.2f})")
    ok(mb.parent is not None and mb.parent.name == "Rig", "still on the rig")
    ok(len([o for o in bpy.data.objects if o.type == 'ARMATURE']) == 1, "no rig came back")
    bpy.ops.wm.save_mainfile()

    print("both sides reweight")
    transfer.send_out([mb], open_file=False)
    open_(WORK)
    s = transfer.out_summary()
    transfer.receive_from_master()
    bpy.ops.wm.save_mainfile()
    open_(MASTER)
    paint(piece("Box"), 0.5)                   # the rigger, meanwhile
    bpy.ops.wm.save_mainfile()
    open_(WORK)
    paint(piece("Box"), 0.7)
    ok(transfer.out_summary()["changed"] == [], "nothing waiting to overwrite")
    transfer.send_back()
    bpy.ops.wm.save_mainfile()
    open_(MASTER)
    ok(transfer.receive_conflicts(REL) == ["Box"], "the clash is seen")
    lines = transfer.receive(REL, 'MASTER')
    print("   ", lines)
    ok(abs(max(weights(piece("Box"))) - 0.5) < 0.01, "the master's weights kept")
    bpy.ops.wm.save_mainfile()

    print("Receive from Master warns about unsent changes")
    transfer.send_out([piece("Box")], open_file=False)
    open_(WORK)
    wb = piece("Box")
    wb.data.vertices[0].co.z += 0.1
    s = transfer.out_summary()
    ok(s["changed"] == ["Box"], "Box changed since its Send Back")
    transfer.receive_from_master()
    ok(any(o.name == "Box_old" for o in bpy.data.collections["old version"].objects),
       "its old mesh kept")

    print("a rigged piece split here is rigged in the master")
    sp = piece("Support")
    part = sp.copy()
    part.data = sp.data.copy()
    part.name = "Support_Leg"
    bpy.context.collection.objects.link(part)
    links.sync_all()
    transfer.send_back()
    bpy.ops.wm.save_mainfile()
    open_(MASTER)
    lines = transfer.receive(REL)
    print("   ", lines)
    leg = piece("Support_Leg")
    ok(leg.parent is not None and leg.parent.name == "Rig" and
       leg.modifiers[0].type == 'ARMATURE' and leg.modifiers[0].object == leg.parent,
       "Support_Leg rigged to Rig")
    ok(not any("not rigged" in ln for ln in lines), "nothing left unrigged")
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
