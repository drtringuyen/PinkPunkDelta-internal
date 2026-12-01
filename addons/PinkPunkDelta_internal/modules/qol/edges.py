"""Boundary to sharp, from the right-click menu. Sharp edges are where the outline tubes
(GN_SharpTubes) run and where shading breaks.

Edit Mode: the border of the selected faces (edges with one selected face on them).
Object Mode: the open edges (edges with one face) of every selected mesh."""
import bmesh
import bpy
from bpy.props import BoolProperty


def _boundary_edit(bm):
    """Edges with exactly one selected face: between selected and unselected faces, or the
    open edge of a selected face."""
    return [e for e in bm.edges
            if not e.hide and sum(1 for f in e.link_faces if f.select) == 1]


class PPD_OT_boundary_sharp(bpy.types.Operator):
    """Mark the boundary sharp. Edit Mode: the border of the selected faces. Object Mode: the
    open edges of the selected meshes"""
    bl_idname = "ppd.boundary_sharp"
    bl_label = "Mark Boundary Sharp"
    bl_options = {'REGISTER', 'UNDO'}

    clear: BoolProperty(name="Clear", default=False,
                        description="Make the boundary smooth instead")

    @classmethod
    def poll(cls, context):
        if context.mode == 'EDIT_MESH':
            return True
        if context.mode == 'OBJECT' and any(o.type == 'MESH' and o.library is None
                                             for o in context.selected_objects):
            return True
        cls.poll_message_set("Faces selected in Edit Mode, or meshes in Object Mode")
        return False

    def execute(self, context):
        sharp = not self.clear
        n = 0
        if context.mode == 'EDIT_MESH':
            for o in context.objects_in_mode_unique_data:
                if o.type != 'MESH':
                    continue
                bm = bmesh.from_edit_mesh(o.data)
                for e in _boundary_edit(bm):
                    e.smooth = not sharp
                    n += 1
                bmesh.update_edit_mesh(o.data, loop_triangles=False, destructive=False)
        else:
            done = set()
            for o in context.selected_objects:
                if o.type != 'MESH' or o.library is not None or o.data in done:
                    continue
                done.add(o.data)
                bm = bmesh.new()
                bm.from_mesh(o.data)
                for e in bm.edges:
                    if len(e.link_faces) == 1:
                        e.smooth = not sharp
                        n += 1
                bm.to_mesh(o.data)
                bm.free()
                o.data.update()
        self.report({'INFO'}, f"{n} edges {'sharp' if sharp else 'smooth'}")
        return {'FINISHED'}


def _menu(self, context):
    layout = self.layout
    layout.separator()
    layout.operator(PPD_OT_boundary_sharp.bl_idname, icon='MOD_EDGESPLIT')


MENUS = ("VIEW3D_MT_edit_mesh_context_menu", "VIEW3D_MT_object_context_menu")


def register():
    bpy.utils.register_class(PPD_OT_boundary_sharp)
    for m in MENUS:
        getattr(bpy.types, m).append(_menu)


def unregister():
    for m in MENUS:
        getattr(bpy.types, m).remove(_menu)
    bpy.utils.unregister_class(PPD_OT_boundary_sharp)
