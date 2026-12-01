"""Procedural tire: set or clear the rubber part in Edit Mode. The tire generator ("Procedural
Tire (Base Mesh)") reads a vertex group: its points give the tire's size and axle, faces whose
points are all in it are replaced by the tire, and the rest of the mesh is kept. The rubber
points that touch a kept face are where the tire's inner edge meets the kept mesh.

In the Vertex and Face menus, so F3 finds them."""
import bmesh
import bpy

DEFAULT_GROUP = "rubber"
TIRE_GROUP = "Procedural Tire (Base Mesh)"


def rubber_group_name(obj):
    """The Rubber Group input of the object's tire modifier, else "rubber"."""
    for m in obj.modifiers:
        ng = getattr(m, "node_group", None)
        if m.type != 'NODES' or ng is None or ng.name != TIRE_GROUP:
            continue
        for it in ng.interface.items_tree:
            if it.item_type == 'SOCKET' and it.in_out == 'INPUT' and it.name == "Rubber Group":
                value = None
                try:  # Blender 5.x
                    value = getattr(m.properties.inputs, it.identifier).value
                except AttributeError:
                    try:
                        value = m[it.identifier]
                    except (KeyError, TypeError):
                        pass
                if isinstance(value, str) and value:
                    return value
    return DEFAULT_GROUP


class _RubberBase:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        o = context.edit_object
        if o is None or o.type != 'MESH':
            cls.poll_message_set("Edit Mode on a mesh")
            return False
        return True

    def run(self, context, assign):
        o = context.edit_object
        name = rubber_group_name(o)
        vg = o.vertex_groups.get(name)
        if vg is None:
            if not assign:
                self.report({'INFO'}, f'No "{name}" group')
                return {'CANCELLED'}
            vg = o.vertex_groups.new(name=name)
        bm = bmesh.from_edit_mesh(o.data)
        deform = bm.verts.layers.deform.verify()
        n = 0
        for v in bm.verts:
            if not v.select:
                continue
            dv = v[deform]
            if assign:
                dv[vg.index] = 1.0
                n += 1
            elif vg.index in dv:
                del dv[vg.index]
                n += 1
        bmesh.update_edit_mesh(o.data, loop_triangles=False, destructive=False)
        o.data.update()
        self.report({'INFO'}, f'{n} points {"set to" if assign else "cleared from"} "{name}"')
        return {'FINISHED'}


class PPD_OT_tire_rubber_set(_RubberBase, bpy.types.Operator):
    """Put the selected points in the tire's rubber group: their faces become tire"""
    bl_idname = "ppd.tire_rubber_set"
    bl_label = "Tire: Set Rubber"

    def execute(self, context):
        return self.run(context, True)


class PPD_OT_tire_rubber_clear(_RubberBase, bpy.types.Operator):
    """Take the selected points out of the tire's rubber group: their faces stay as they are"""
    bl_idname = "ppd.tire_rubber_clear"
    bl_label = "Tire: Clear Rubber"

    def execute(self, context):
        return self.run(context, False)


def _menu(self, context):
    layout = self.layout
    layout.separator()
    layout.operator(PPD_OT_tire_rubber_set.bl_idname, icon='MESH_CIRCLE')
    layout.operator(PPD_OT_tire_rubber_clear.bl_idname, icon='X')


CLASSES = (PPD_OT_tire_rubber_set, PPD_OT_tire_rubber_clear)
MENUS = ("VIEW3D_MT_edit_mesh_vertices", "VIEW3D_MT_edit_mesh_faces")


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    for m in MENUS:
        getattr(bpy.types, m).append(_menu)


def unregister():
    for m in MENUS:
        getattr(bpy.types, m).remove(_menu)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
