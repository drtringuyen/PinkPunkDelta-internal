"""blender -b --factory-startup -P tests/test_lineart.py [-- external]

Line Art (modules/lineart), in the internal add-on alone, or with "external" in the customer's
edition as build_customer.py makes it, enabled next to the internal one."""
import importlib
import os
import subprocess
import sys
import tempfile
import traceback
import zipfile

import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp(prefix="ppd_lineart_")
os.environ["SIDEBAR_TABS_FILE"] = os.path.join(tmp, "sidebar_tabs.json")
sys.path.insert(0, os.path.join(ROOT, "addons"))
sys.dont_write_bytecode = True
EXTERNAL = "external" in sys.argv
PKG = "PinkPunkDelta_external" if EXTERNAL else "PinkPunkDelta_internal"
PANEL = f"{PKG.upper()}_PT_lineart"
packages = ["PinkPunkDelta_internal"]
if EXTERNAL:
    subprocess.run([sys.executable if "python" in os.path.basename(sys.executable).lower()
                    else "python", os.path.join(ROOT, "build_customer.py")], check=True)
    zipfile.ZipFile(os.path.join(ROOT, f"{PKG}.zip")).extractall(tmp)
    sys.path.insert(0, tmp)
    packages.append(PKG)
mods = [importlib.import_module(p) for p in packages]
for m in mods:
    m.register()
    bpy.context.preferences.addons.new().module = m.__name__
nodes = importlib.import_module(PKG + ".modules.lineart.nodes")
ops = bpy.ops.ppdx if EXTERNAL else bpy.ops.ppd


def ok(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        raise AssertionError(what)


def points(o, frame):
    bpy.context.scene.frame_set(frame)
    ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    d = ev.data.layers[0].current_frame().drawing
    n = len(d.attributes["position"].data)
    out = np.zeros(n * 3)
    d.attributes["position"].data.foreach_get("vector", out)
    return out, len(d.strokes)


def differ(a, b):
    return a[0].shape != b[0].shape or not np.allclose(a[0], b[0], atol=1e-6)


def run():
    s = bpy.context.scene
    print(PKG)
    ok(hasattr(bpy.types, PANEL), "the panel is there")
    ok(not hasattr(bpy.types, "SKETCHLINES_PT_main"), "no Sketch Lines panel")
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    asset = bpy.data.collections.new("Asset")
    setup = bpy.data.collections.new("Scene Setup")
    for c in (asset, setup):
        s.collection.children.link(c)
    bpy.ops.mesh.primitive_monkey_add(size=3)
    monkey = bpy.context.active_object
    for c in list(monkey.users_collection):
        c.objects.unlink(monkey)
    asset.objects.link(monkey)
    s.ppd_lineart.source = asset
    ok(not ops.lineart_add.poll(), "no camera: it waits")
    bpy.ops.object.camera_add(location=(28, 0, 0), rotation=(1.5708, 0, 1.5708))
    s.camera = bpy.context.active_object
    ok(ops.lineart_add() == {'FINISHED'}, "Create Line Art")
    o = bpy.context.active_object
    ok(o.name == "SL_Asset" and o.users_collection[0] == setup, "SL_Asset, in Scene Setup")
    mod = nodes.modifier(o)
    ok(nodes.current(bpy.context) == o and mod is not None, "it has the line nodes")
    ok(nodes.named(mod, "Material").value.name == "SL_Ink", "inked")
    ok(abs(nodes.named(mod, "Thickness").value - nodes.THICKNESS) < 1e-6, "thick enough to see")

    print("the sub-panels")
    got = [(p.name, [i.name for i in inputs]) for p, inputs in nodes.panels(mod.node_group)]
    ok(got == [("Strokes", ["Stroke Length", "Length Randomness", "Break Angle", "Angle Window",
                            "Gap", "Min Stroke Length"]),
               ("Line Look", ["Thickness", "Taper", "Material"]),
               ("Line Wobble", ["Distortion", "Distortion Scale"]),
               ("Animation", ["Boil Every"]), ("Advanced", ["Resolution"])],
       "as on the node group, without Seed")
    ok(all(nodes.value(mod, i) is not None for _p, ii in nodes.panels(mod.node_group)
           for i in ii), "every input can be drawn")

    print("the seed follows Boil Every")
    boil = nodes.named(mod, "Boil Every")
    a, b, c = (points(o, f) for f in (2, 3, 4))
    ok(a[1] > 0, f"it draws {a[1]} strokes")
    ok(not differ(a, b) and differ(b, c), "every 2 frames: the same on 2 and 3, new on 4")
    nodes.named(mod, "Distortion").value = 0.0
    o.update_tag()
    ok(differ(points(o, 2), points(o, 4)), "the stroke breaks follow it too")
    boil.value = 0
    o.update_tag()
    ok(not differ(points(o, 2), points(o, 9)), "0: it never changes")

    print("lines made before")
    g = mod.node_group
    g.interface.new_socket("Seed", in_out='INPUT', socket_type='NodeSocketInt')
    nodes.named(mod, "Taper").value = 0.25
    ok(not nodes.seed_is_automatic(g) and ops.lineart_update.poll(), "an update is offered")
    ok(ops.lineart_update() == {'FINISHED'} and nodes.seed_is_automatic(g), "Update Line Nodes")
    ok(abs(nodes.named(mod, "Taper").value - 0.25) < 1e-6, "the settings stay")
    ok(not differ(points(o, 2), points(o, 9)), "... the new seed too")

    print("bake")
    s.frame_start, s.frame_end = 1, 4
    path = os.path.join(tmp, "Lines.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    ok(ops.lineart_bake() == {'FINISHED'} and nodes.baked(o), "Bake")
    la = nodes.lineart(o)
    ok(not la.show_viewport and points(o, 3)[1] > 0, "Line Art pauses, the lines stay")
    ok(not ops.lineart_update.poll(), "nodes are not updated under a bake")
    ok(ops.lineart_bake() == {'FINISHED'} and ops.lineart_bake_delete() == {'FINISHED'} and
       not nodes.baked(o), "baked twice, deleted")
    ok(la.show_viewport and la.show_render and points(o, 3)[1] > 0, "Line Art is back on")

    print("an object with Line Art of its own")
    gp = bpy.data.grease_pencils.new("Own")
    own = bpy.data.objects.new("Own", gp)
    s.collection.objects.link(own)
    bpy.context.view_layer.objects.active = own
    ok(not ops.lineart_convert.poll(), "no Line Art: nothing to add to")
    own.modifiers.new("LA", 'LINEART')
    ok(ops.lineart_convert() == {'FINISHED'} and nodes.modifier(own) is not None, "Add to Active")
    ok(len([x for x in bpy.data.node_groups if x.name.startswith(nodes.GROUP)]) == 1,
       "both share one node group")
    ok(ops.lineart_pick(object_name="SL_Asset") == {'FINISHED'} and nodes.current(bpy.context) == o,
       "picking one shows it")

    print("off and on")
    for m in reversed(mods):
        m.unregister()
    ok(not hasattr(bpy.types.Scene, "ppd_lineart") and not hasattr(bpy.types, PANEL), "all gone")
    for m in mods:
        m.register()
    ok(bpy.context.scene.ppd_lineart.source == asset, "the Source is still set")
    if EXTERNAL:
        mods[0].unregister()
        ok(bpy.context.scene.ppd_lineart.source == asset and ops.lineart_add.poll(),
           "the other edition goes: this one still works")


code = 0
try:
    run()
    print("ALL OK")
except Exception:
    traceback.print_exc()
    code = 1
sys.stdout.flush()
os._exit(code)
