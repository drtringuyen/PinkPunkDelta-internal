"""blender -b --factory-startup -P tests/test_uv_tube.py   (uvTube: edges to a tube in the mesh)"""
import os
import sys
import traceback

import bmesh
import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "addons"))
import PinkPunkDelta_internal as addon          # noqa: E402

addon.register()
from PinkPunkDelta_internal import bands, identity as idn    # noqa: E402
from PinkPunkDelta_internal.modules.qol import uv_tube       # noqa: E402

UV = idn.UV_BAKE


def ok(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        raise AssertionError(what)


def grid_mesh(name, uv_box, part=0, size=2.0):
    """A 4x4 grid of quads, UVs filling uv_box (x0, y0, x1, y1), every face in `part`, plus a
    loose chain of 6 edges over it."""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=4, y_segments=4, size=size / 2)
    uv = bm.loops.layers.uv.new(UV)
    x0, y0, x1, y1 = uv_box
    for f in bm.faces:
        for lp in f.loops:
            u, v = (lp.vert.co.x / size + 0.5), (lp.vert.co.y / size + 0.5)
            lp[uv].uv = (x0 + u * (x1 - x0), y0 + v * (y1 - y0))
    chain = [bm.verts.new((-0.6 + 0.24 * i, 0.1 * (i % 2), 0.3)) for i in range(7)]
    for a, b in zip(chain, chain[1:]):
        bm.edges.new((a, b))
    bm.to_mesh(me)
    bm.free()
    if part:
        attr = me.attributes.new(bands.ATTR, 'INT', 'FACE')
        attr.data.foreach_set("value", [part] * len(me.polygons))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def select_chain(ob):
    """Edit Mode on ob, edge select, the loose chain selected."""
    for o in bpy.context.view_layer.objects.selected:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.context.tool_settings.mesh_select_mode = (False, True, False)
    bm = bmesh.from_edit_mesh(ob.data)
    for e in bm.edges:
        e.select_set(not e.link_faces)
    bmesh.update_edit_mesh(ob.data)


def new_tris(ob, first_face):
    """UV and 3D triangles of the faces from first_face on."""
    me = ob.data
    uv, co = uv_tube._tris(me, UV)
    me.calc_loop_triangles()
    poly = np.empty(len(me.loop_triangles), np.int32)
    me.loop_triangles.foreach_get("polygon_index", poly)
    keep = poly >= first_face
    return uv[keep], co[keep], uv[~keep]


def run_tube(ob):
    n_faces = len(ob.data.polygons)
    select_chain(ob)
    tube = uv_tube.start(bpy.context, ob)
    ok(tube is not None and uv_tube.TARGET_KEY in tube, "start: a tube curve over the mesh")
    ok(bpy.context.mode == 'EDIT_CURVE', "start: the curve in Edit Mode")
    added, note = uv_tube.confirm(bpy.context, tube)
    ok(not any(uv_tube.TARGET_KEY in o for o in bpy.data.objects), "confirm: the curve is gone")
    ok(bpy.context.mode == 'EDIT_MESH' and bpy.context.active_object == ob,
       "confirm: back in the mesh's Edit Mode")
    bpy.ops.object.mode_set(mode='OBJECT')
    return n_faces, added, note


def run():
    bpy.ops.wm.read_factory_settings(use_empty=True)

    print("== room on the sheet: islands in the free space at the mesh's texel density")
    a = grid_mesh("PieceA", (0.0, 0.0, 0.5, 0.5), part=3)
    b = grid_mesh("PieceB", (0.5, 0.0, 1.0, 0.5))        # another piece on the same sheet
    for o in (a, b):
        o.ppd.is_setup = True
        o.ppd.sheet = "sheets/Body"
    n_faces, added, note = run_tube(a)
    ok(added > 0 and len(a.data.polygons) == n_faces + added, f"{added} faces added")
    ok(note == "", "no note: it fit")
    me = a.data
    in_faces = {k for p in me.polygons for k in p.edge_keys}
    ok(all(e.key in in_faces for e in me.edges), "the loose source edges are gone")
    seams = sum(e.use_seam for e in me.edges)
    ok(seams > 0, f"seams marked ({seams})")
    tuv, tco, old = new_tris(a, n_faces)
    c = tuv.mean(axis=1)
    ok(np.all(c[:, 1] > 0.5), "tube islands above both pieces (out of the taken half)")
    ok(np.all((tuv >= 0) & (tuv <= 1)), "tube UVs inside 0..1")
    want = (0.25 / 4.0) ** .5       # PieceA: 0.5 x 0.5 of UV over 2 x 2 m
    ua, ar = uv_tube._areas(tuv, tco)
    ok(abs((ua / ar) ** .5 / want - 1) < 0.02, f"texel density as the mesh's ({(ua / ar) ** .5:.4f} "
                                               f"vs {want:.4f})")
    parts = np.empty(len(me.polygons), np.int32)
    me.attributes[bands.ATTR].data.foreach_get("value", parts)
    ok(np.all(parts[n_faces:] == 3), "the tube's faces take the part of the faces under it")
    ok(bpy.data.node_groups.get(uv_tube.GROUP) is not None, "the node group was built")

    print("== no room: shrunk into what is left, with a note")
    full = grid_mesh("Full", (0.0, 0.0, 1.0, 0.97))
    n_faces, added, note = run_tube(full)
    ok(added > 0 and "texel density" in note, f"note: {note}")
    tuv, _tco, _old = new_tris(full, n_faces)
    ok(np.all(tuv.mean(axis=1)[:, 1] > 0.97), "the tube in the strip left at the top")

    print("== the operator run as EXEC (as a menu may): the tube still opens")
    e = grid_mesh("Exec", (0, 0, .5, .5))
    select_chain(e)
    ok(bpy.ops.ppd.uv_tube('EXEC_DEFAULT') == {'FINISHED'}, "EXEC finishes")
    tube = uv_tube.open_tube(bpy.context)
    ok(tube is not None, "EXEC opened a tube")
    ok(bpy.ops.ppd.uv_tube_finish(action='CONFIRM') == {'FINISHED'}, "Confirm from the panel's button")
    bpy.ops.object.mode_set(mode='OBJECT')
    ok(len(e.data.polygons) > 16, "its faces are in the mesh")

    print("== Cancel: the mesh as it was")
    c = grid_mesh("Cancel", (0, 0, .5, .5))
    edges = len(c.data.edges)
    select_chain(c)
    tube = uv_tube.start(bpy.context, c)
    uv_tube.cancel(bpy.context, tube)
    bpy.ops.object.mode_set(mode='OBJECT')
    ok(len(c.data.edges) == edges and not any(uv_tube.TARGET_KEY in o for o in bpy.data.objects),
       "cancel keeps the mesh and drops the curve")
    ok(not any(getattr(f, "__module__", "") == uv_tube.__name__ for f in bpy.app.handlers.load_post)
       and not hasattr(uv_tube, "_upgrade"), "uvTube changes no data from a load handler or timer")


try:
    run()
    print("ALL OK")
except Exception:
    traceback.print_exc()
    print("FAILED")
    sys.exit(1)
