"""Tire tags to split parts. The tire generator ("Procedural Tire (Base Mesh)") tags its faces
with BOOLEAN face attributes; after the modifier is applied, this turns each tag into a split
part. A part of that name already there is reused, so running it again only moves faces."""
import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, StringProperty

from ... import bands
from ... import identity as idn
from . import operators as ops

TAGS = (("ppd_tire_lug_top", "top", "Lug Top"),
        ("ppd_tire_lug_side", "side", "Lug Side"),
        ("ppd_tire_rubber", "rubber", "Rubber"),
        ("ppd_tire_original", "original", "Rim"))


def has_tags(obj):
    if obj is None:
        return False
    if obj.mode == 'EDIT':
        lay = bmesh.from_edit_mesh(obj.data).faces.layers.bool
        return any(lay.get(a) is not None for a, _k, _n in TAGS)
    return any(obj.data.attributes.get(a) is not None for a, _k, _n in TAGS)


def _tag_mask_object(me, attr):
    a = me.attributes.get(attr)
    if a is None or a.domain != 'FACE' or a.data_type != 'BOOLEAN':
        return None
    out = np.zeros(len(me.polygons), bool)
    a.data.foreach_get("value", out)
    return out


class PPD_OT_part_from_tire(bpy.types.Operator):
    """Make split parts from the tire's face tags (after applying the tire modifier): lug
    tops, lug sides, the rest of the rubber and, if wanted, the rim. Parts of the same name
    are reused"""
    bl_idname = "ppd.part_from_tire"
    bl_label = "Tire Tags to Parts"
    bl_options = {'REGISTER', 'UNDO'}

    top: BoolProperty(name="Lug Top", default=True)
    top_name: StringProperty(name="Name", default="Lug Top")
    side: BoolProperty(name="Lug Side", default=True)
    side_name: StringProperty(name="Name", default="Lug Side")
    rubber: BoolProperty(name="Rubber", default=True)
    rubber_name: StringProperty(name="Name", default="Rubber")
    original: BoolProperty(name="Rim (not rubber)", default=False,
                           description="Off: the rim's faces keep the parts they are in")
    original_name: StringProperty(name="Name", default="Rim")

    @classmethod
    def poll(cls, context):
        obj = ops.active(context)
        if obj is None:
            cls.poll_message_set("Select a set-up object")
            return False
        if not has_tags(obj):
            cls.poll_message_set("No tire tags: apply the tire modifier first")
            return False
        return True

    def draw(self, context):
        col = self.layout.column()
        for _a, key, _n in TAGS:
            row = col.row(align=True)
            row.prop(self, key)
            sub = row.row(align=True)
            sub.active = getattr(self, key)
            sub.prop(self, key + "_name", text="")

    def _pid(self, obj, name, created):
        d = obj.ppd
        p = next((p for p in d.parts if p.name.casefold() == name.casefold()), None)
        if p is not None:
            return p.pid
        used = {p.pid for p in d.parts} | set((ops.counts(obj) or {}).keys()) | {0}
        pid = max(used) + 1
        p = d.parts.add()
        p.name, p.pid = name, pid
        bands.copy_bands(d.base, p)
        created.append(name)
        return pid

    def execute(self, context):
        obj = ops.active(context)
        wanted = [(a, getattr(self, k + "_name").strip() or n)
                  for a, k, n in TAGS if getattr(self, k)]
        if not wanted:
            return {'CANCELLED'}
        created = []
        pids = [(a, name, self._pid(obj, name, created)) for a, name in wanted]
        try:
            bands.build(obj)
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        done = []
        if obj.mode == 'EDIT':
            bm, lay = ops.layer(obj, create=True)
            bools = bm.faces.layers.bool
            for a, name, pid in pids:
                tag = bools.get(a)
                if tag is None:
                    continue
                n = 0
                for f in bm.faces:
                    if f[tag]:
                        f[lay] = pid
                        n += 1
                done.append(f"{name} {n}")
            bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        else:
            me = obj.data
            if me.attributes.get(bands.ATTR) is None:
                me.attributes.new(bands.ATTR, 'INT', 'FACE')
            v = ops.values(me)
            for a, name, pid in pids:
                mask = _tag_mask_object(me, a)
                if mask is None:
                    continue
                v[mask] = pid
                done.append(f"{name} {int(mask.sum())}")
            me.attributes[bands.ATTR].data.foreach_set("value", v)
            me.update()
        obj.ppd.active_pid = pids[0][2]
        msg = ", ".join(done) + " faces"
        if created:
            msg += f" (new: {', '.join(created)})"
        self.report({'INFO'}, msg)
        return {'FINISHED'}


def _menu(self, context):
    self.layout.operator(PPD_OT_part_from_tire.bl_idname, icon='MESH_CIRCLE')


def register():
    bpy.utils.register_class(PPD_OT_part_from_tire)
    if not idn.CUSTOMER:        # a face tool: not in the customer's edition
        bpy.types.VIEW3D_MT_edit_mesh_faces.append(_menu)


def unregister():
    if not idn.CUSTOMER:
        bpy.types.VIEW3D_MT_edit_mesh_faces.remove(_menu)
    bpy.utils.unregister_class(PPD_OT_part_from_tire)
