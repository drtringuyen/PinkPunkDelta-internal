"""blender -b --factory-startup -P tests/test_source.py

A Source Mesh joined into another mesh (or deleted) is flagged, the mesh that now covers it
is picked, and the bake coverage check sees a source that lacks part of the object."""
import os
import sys
import tempfile

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "addons"))
import PinkPunkDelta_internal as addon          # noqa: E402

addon.register()
from PinkPunkDelta_internal import identity as idn, links       # noqa: E402
from PinkPunkDelta_internal.modules.bakenlink import bake       # noqa: E402


def ok(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        raise AssertionError(what)


def mesh(name, op, **kw):
    op(**kw)
    o = bpy.context.active_object
    o.name = name
    return o


def run():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tmp = tempfile.mkdtemp(prefix="ppd_src_")
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(tmp, "VHC_Src.blend"))
    sc = bpy.context.scene

    # low: a frame (cube) + a wheel (cylinder) in one object, set up
    frame_lo = mesh("lo", bpy.ops.mesh.primitive_cube_add, size=1.0)
    wheel_lo = mesh("w", bpy.ops.mesh.primitive_cylinder_add, radius=0.3, depth=0.2,
                    location=(1.0, 0, 0), rotation=(0, 1.5708, 0))
    for o in sc.objects:
        o.select_set(o in (frame_lo, wheel_lo))
    bpy.context.view_layer.objects.active = frame_lo
    bpy.ops.object.join()
    low = frame_lo
    low.ppd.is_setup = True
    low.name = idn.full_name("Support")

    # high: frame only ("Under") and the wheel apart, then joined like the trailer scan
    under = mesh("Under", bpy.ops.mesh.primitive_cube_add, size=1.0)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.subdivide(number_cuts=6)
    bpy.ops.object.mode_set(mode='OBJECT')
    wheel_hi = mesh("WheelHi", bpy.ops.mesh.primitive_cylinder_add, vertices=128, radius=0.3,
                    depth=0.2, location=(1.0, 0, 0), rotation=(0, 1.5708, 0))
    low.ppd.original = under
    ok(idn.original_problem(low) == "", "a Source Mesh in the scene is fine")

    share = bake.coverage(bpy.context, low, under)
    ok(share < 0.95, f"a Source Mesh without the wheel is caught ({share:.0%} reached)")

    # join Under into WheelHi: Under leaves the scene, our pointer keeps it alive
    for o in sc.objects:
        o.select_set(o in (under, wheel_hi))
    bpy.context.view_layer.objects.active = wheel_hi
    bpy.ops.object.join()
    ok(low.ppd.original is not None and idn.original_gone(low),
       "joined away: the Source Mesh is flagged as gone")
    ok("gone" in bake.problem(low), f"bake refuses it: {bake.problem(low)}")
    ok(any("gone" in t for _n, t in links.problems()), "Check All Links lists it")
    ok(idn.find_original(low, sc) == wheel_hi, "the joined mesh is found")
    ok(not idn._poll_original(low.ppd, under), "the gone mesh is no longer offered")

    bpy.ops.ppd.fetch_original(object_name=low.name)
    ok(low.ppd.original == wheel_hi, "Find Source Mesh picks it")
    ok(idn.original_problem(low) == "", "and the warning is gone")
    share = bake.coverage(bpy.context, low, wheel_hi)
    ok(share >= 0.95, f"the joined mesh covers the object ({share:.0%})")

    # empty: Check All Links fills it in
    low.ppd.original = None
    ok(idn.original_problem(low) == "No Source Mesh picked", "empty is flagged")
    links.check_and_fix()
    ok(low.ppd.original == wheel_hi, "Check All Links fills an empty Source Mesh")

    # a lone low-poly with nothing around: nothing is guessed
    low.ppd.original = None
    wheel_hi.location.z = 50
    bpy.context.view_layer.update()
    ok(idn.find_original(low, sc) is None, "nothing nearby: no guess")
    print("ALL PASSED")


try:
    run()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
