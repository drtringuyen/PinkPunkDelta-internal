"""Line Art: a Grease Pencil object that draws the outlines of a collection by hand - Blender's
Line Art modifier finds them, the line nodes (nodes.py) turn them into sketched strokes."""
import bpy
from bpy.props import BoolProperty, PointerProperty, StringProperty

from ... import identity as idn
from . import nodes

PREFIX = "SL_"
LAYER = "Lines"
COLLECTION = "Scene Setup"      # where a new one goes, when the scene has it


def _poll_collection(self, col):
    return bool(col.all_objects)


class PPD_LINEART(bpy.types.PropertyGroup):
    source: PointerProperty(
        type=bpy.types.Collection, name="Source", poll=_poll_collection,
        description="The collection whose outlines are drawn: the whole asset, so its parts "
                    "hide each other's lines")
    pause: BoolProperty(
        name="Pause Line Art While Baked", default=True,
        description="Line Art is off while there is a bake, which no longer needs it: playback "
                    "gets faster. It comes back when the bake is deleted")


def _target_collection(context):
    col = bpy.data.collections.get(COLLECTION)
    if col is not None and context.scene.user_of_id(col):
        return col
    return context.scene.collection


def _activate(context, o):
    if context.view_layer.objects.get(o.name) != o:     # its collection is switched off
        return
    for other in context.selected_objects:
        other.select_set(False)
    o.select_set(True)
    context.view_layer.objects.active = o


def create(context, source):
    """A new object drawing `source` (a collection)."""
    name = PREFIX + source.name
    gp = bpy.data.grease_pencils.new(name)
    layer = gp.layers.new(LAYER)
    mat = nodes.ink()
    gp.materials.append(mat)
    o = bpy.data.objects.new(name, gp)
    _target_collection(context).objects.link(o)

    la = o.modifiers.new("Line Art", 'LINEART')
    la.source_type = 'COLLECTION'
    la.source_collection = source
    la.target_layer = layer.name
    la.target_material = mat
    la.use_contour = la.use_crease = True
    la.silhouette_filtering = 'GROUP'
    nodes.add(o)
    return o


class PPD_OT_lineart_add(bpy.types.Operator):
    """Draw the outlines of the Source collection as hand-drawn lines, seen from the scene's camera"""
    bl_idname = "ppd.lineart_add"
    bl_label = "Create Line Art"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.mode != 'OBJECT':
            cls.poll_message_set("Object mode only")
            return False
        if context.scene.ppd_lineart.source is None:
            cls.poll_message_set("Pick a Source collection first")
            return False
        if context.scene.camera is None:
            cls.poll_message_set("The scene has no camera")
            return False
        return True

    def execute(self, context):
        src = context.scene.ppd_lineart.source
        o = create(context, src)
        _activate(context, o)
        self.report({'INFO'}, f"{o.name} draws {src.name}")
        return {'FINISHED'}


class PPD_OT_lineart_source_from_active(bpy.types.Operator):
    """Use the collection of the active object as the Source"""
    bl_idname = "ppd.lineart_source_from_active"
    bl_label = "From Active"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        o = context.active_object
        return o is not None and o.type == 'MESH' and bool(o.users_collection)

    def execute(self, context):
        context.scene.ppd_lineart.source = context.active_object.users_collection[0]
        return {'FINISHED'}


class PPD_OT_lineart_convert(bpy.types.Operator):
    """Add the line nodes to the active Grease Pencil object, after its Line Art"""
    bl_idname = "ppd.lineart_convert"
    bl_label = "Add to Active"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        o = context.active_object
        return nodes.lineart(o) is not None and nodes.modifier(o) is None and o.is_editable

    def execute(self, context):
        nodes.add(context.active_object)
        return {'FINISHED'}


class PPD_OT_lineart_pick(bpy.types.Operator):
    """Show this one's settings"""
    bl_idname = "ppd.lineart_pick"
    bl_label = "Pick Line Art"
    bl_options = {'REGISTER', 'UNDO'}

    object_name: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        o = context.scene.objects.get(self.object_name)
        if o is None:
            return {'CANCELLED'}
        _activate(context, o)
        return {'FINISHED'}


class PPD_OT_lineart_update(bpy.types.Operator):
    """These lines were made before the seed followed Boil Every: update their nodes. Their settings stay"""
    bl_idname = "ppd.lineart_update"
    bl_label = "Update Line Nodes"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        o = nodes.current(context)
        if o is None:
            return False
        if nodes.baked(o):
            cls.poll_message_set("Delete the bake first")
            return False
        return nodes.modifier(o).node_group.is_editable

    def execute(self, context):
        if not nodes.make_seed_automatic(nodes.modifier(nodes.current(context)).node_group):
            self.report({'ERROR'}, "These nodes were changed by hand: the seed stays as it is")
            return {'CANCELLED'}
        return {'FINISHED'}


class _Bake:
    @classmethod
    def poll(cls, context):
        o = nodes.current(context)
        if o is None or nodes.bake_slot(nodes.modifier(o)) is None:
            cls.poll_message_set("No lines with a Bake node")
            return False
        return True

    @staticmethod
    def run(context, op, o):
        mod = nodes.modifier(o)
        with context.temp_override(object=o, active_object=o):
            return op(session_uid=o.session_uid, modifier_name=mod.name,
                      bake_id=nodes.bake_slot(mod).bake_id)


class PPD_OT_lineart_bake(_Bake, bpy.types.Operator):
    """Bake the lines over the frame range, so playback is fast. The settings are frozen until the bake is deleted"""
    bl_idname = "ppd.lineart_bake"
    bl_label = "Bake"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        o = nodes.current(context)
        bake = nodes.bake_slot(nodes.modifier(o))
        bake.bake_mode = 'ANIMATION'
        if 'FINISHED' not in self.run(context, bpy.ops.object.geometry_node_bake_single, o):
            self.report({'ERROR'}, "Bake failed")
            return {'CANCELLED'}
        frames = (bake.frame_start, bake.frame_end) if bake.use_custom_simulation_frame_range \
            else (context.scene.frame_start, context.scene.frame_end)
        o["sl_baked"] = list(frames)
        la = nodes.lineart(o)
        if la and context.scene.ppd_lineart.pause:
            if "sl_lineart_vis" not in o:       # baked again: the first one's still counts
                o["sl_lineart_vis"] = [la.show_viewport, la.show_render]
            la.show_viewport = la.show_render = False
        self.report({'INFO'}, "Baked frames {}-{}".format(*frames))
        return {'FINISHED'}


class PPD_OT_lineart_bake_delete(_Bake, bpy.types.Operator):
    """Delete the bake: the lines are live and their settings can be changed again"""
    bl_idname = "ppd.lineart_bake_delete"
    bl_label = "Delete Bake"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        o = nodes.current(context)
        self.run(context, bpy.ops.object.geometry_node_bake_delete_single, o)
        la, vis = nodes.lineart(o), o.get("sl_lineart_vis")
        if la and vis is not None:
            la.show_viewport, la.show_render = bool(vis[0]), bool(vis[1])
        for key in ("sl_baked", "sl_lineart_vis"):
            if key in o:
                del o[key]
        return {'FINISHED'}


CLASSES = (PPD_LINEART, PPD_OT_lineart_add, PPD_OT_lineart_source_from_active,
           PPD_OT_lineart_convert, PPD_OT_lineart_pick, PPD_OT_lineart_update,
           PPD_OT_lineart_bake, PPD_OT_lineart_bake_delete)


def claim():
    idn.claim(bpy.types.Scene, "ppd_lineart", PPD_LINEART)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    claim()     # shared with the other edition (identity.claim)


def unregister():
    idn.release(bpy.types.Scene, "ppd_lineart", PPD_LINEART)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    other = idn.other_edition("modules.lineart.operators")
    if other is not None:
        other.claim()
