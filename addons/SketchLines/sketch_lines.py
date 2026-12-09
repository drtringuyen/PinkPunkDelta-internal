"""Sketch Lines: hand-drawn strokes on top of Line Art.

Line Art (Grease Pencil modifier) finds the lines; the node group
"GP Sketch Lines v2" (shipped in assets/SketchLines_nodes.blend) breaks,
overlaps, wobbles and tapers them. This module only adds a clean UI.
"""
import os

import bpy
from bpy.props import BoolProperty, PointerProperty

GROUP_NAME = "GP Sketch Lines v2"
ASSET_FILE = os.path.join(os.path.dirname(__file__), "assets", "SketchLines_nodes.blend")
MOD_NAME = "Sketch Lines"
# The node group's own default (0.005) is about one pixel from a camera 25-30 m away
THICKNESS = 0.012


# ---------------------------------------------------------------- helpers

def sketch_modifier(obj):
    """The Sketch Lines modifier on obj, or None."""
    if obj is None or obj.type != 'GREASEPENCIL':
        return None
    for mod in obj.modifiers:
        if mod.type == 'NODES' and mod.node_group and mod.node_group.name.startswith(GROUP_NAME):
            return mod
    return None


def lineart_modifier(obj):
    if obj is None or obj.type != 'GREASEPENCIL':
        return None
    for mod in obj.modifiers:
        if mod.type == 'LINEART':
            return mod
    return None


def ensure_node_group():
    """Return the Sketch Lines node group, appending it from the add-on assets if needed."""
    group = bpy.data.node_groups.get(GROUP_NAME)
    if group:
        return group
    if not os.path.exists(ASSET_FILE):
        raise RuntimeError("Missing asset file: " + ASSET_FILE)
    with bpy.data.libraries.load(ASSET_FILE, link=False) as (src, dst):
        dst.node_groups = [GROUP_NAME]
    return bpy.data.node_groups.get(GROUP_NAME)


def socket_value(mod, name):
    """The modifier input struct for the socket called name (draw it with .prop(x, 'value'))."""
    for item in mod.node_group.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == name:
            return getattr(mod.properties.inputs, item.identifier, None)
    return None


def draw_input(layout, mod, name, text=None):
    sock = socket_value(mod, name)
    if sock is None:
        layout.label(text=name + ": not in this node group", icon='ERROR')
    else:
        layout.prop(sock, "value", text=text or name)


def add_sketch_modifier(obj):
    """Add the Sketch Lines modifier at the end of obj's stack, using Line Art's material."""
    mod = sketch_modifier(obj)
    if mod:
        return mod
    group = ensure_node_group()
    mod = obj.modifiers.new(MOD_NAME, 'NODES')
    mod.node_group = group
    thick = socket_value(mod, "Thickness")
    if thick is not None:
        thick.value = THICKNESS
    la = lineart_modifier(obj)
    mat_sock = socket_value(mod, "Material")
    if mat_sock is not None:
        mat = la.target_material if la and la.target_material else (obj.material_slots[0].material if obj.material_slots else None)
        if mat:
            mat_sock.value = mat
    return mod


def sketch_bake(mod):
    """The bake slot of the Bake node at the end of the Sketch Lines tree, or None."""
    for bake in mod.bakes:
        if bake.node and bake.node.bl_idname == 'GeometryNodeBake':
            return bake
    return None


def is_baked(obj):
    return obj is not None and "sl_baked" in obj


def ink_material():
    mat = bpy.data.materials.get("SL_Ink")
    if mat is None:
        mat = bpy.data.materials.new("SL_Ink")
        bpy.data.materials.create_gpencil_data(mat)
        mat.grease_pencil.color = (0.02, 0.02, 0.02, 1.0)
    if mat.grease_pencil is not None:
        mat.grease_pencil.show_stroke = True    # a new GP material starts with it off: no lines
    return mat


# ---------------------------------------------------------------- properties

class SKETCHLINES_SetupProps(bpy.types.PropertyGroup):
    pause_lineart: BoolProperty(
        name="Pause Line Art While Baked",
        description="Switch Line Art off while a bake exists: the bake no longer needs it, so playback gets faster. Restored when the bake is deleted",
        default=True,
    )
    source: PointerProperty(
        name="Source",
        type=bpy.types.Collection,
        description="Collection Line Art draws (the whole asset, so its parts hide each other)",
    )


# ---------------------------------------------------------------- operators

class SKETCHLINES_OT_create(bpy.types.Operator):
    """Create a Grease Pencil object with Line Art (source collection, scene camera) and Sketch Lines"""
    bl_idname = "sketchlines.create"
    bl_label = "Create Sketch Lines"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        setup = context.scene.sketchlines_setup
        if not setup.source:
            cls.poll_message_set("Pick a source collection first")
            return False
        if not context.scene.camera:
            cls.poll_message_set("The scene has no camera")
            return False
        return True

    def execute(self, context):
        setup = context.scene.sketchlines_setup
        name = "SL_" + setup.source.name
        gp = bpy.data.grease_pencils.new(name)
        layer = gp.layers.new("Lines")
        obj = bpy.data.objects.new(name, gp)
        context.collection.objects.link(obj)
        mat = ink_material()
        gp.materials.append(mat)

        la = obj.modifiers.new("Line Art", 'LINEART')
        la.source_type = 'COLLECTION'
        la.source_collection = setup.source
        la.target_layer = layer.name
        la.target_material = mat
        la.use_contour = True
        la.use_crease = True
        la.silhouette_filtering = 'GROUP'

        add_sketch_modifier(obj)
        for o in context.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        self.report({'INFO'}, "Created " + obj.name)
        return {'FINISHED'}


class SKETCHLINES_OT_add_to_active(bpy.types.Operator):
    """Add Sketch Lines to the active Grease Pencil object, after its Line Art"""
    bl_idname = "sketchlines.add_to_active"
    bl_label = "Add to Active"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        if obj is None or obj.type != 'GREASEPENCIL':
            cls.poll_message_set("Select a Grease Pencil object with Line Art")
            return False
        if sketch_modifier(obj):
            cls.poll_message_set("It already has Sketch Lines")
            return False
        return True

    def execute(self, context):
        add_sketch_modifier(context.active_object)
        return {'FINISHED'}


class SKETCHLINES_OT_bake(bpy.types.Operator):
    """Bake the sketch lines over the frame range. Playback then reads the bake; settings are frozen until the bake is deleted"""
    bl_idname = "sketchlines.bake"
    bl_label = "Bake"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        mod = sketch_modifier(context.active_object)
        if not mod or not sketch_bake(mod):
            cls.poll_message_set("No Sketch Lines with a Bake node on the active object")
            return False
        return True

    def execute(self, context):
        obj = context.active_object
        mod = sketch_modifier(obj)
        bake = sketch_bake(mod)
        bake.bake_mode = 'ANIMATION'
        with context.temp_override(object=obj, active_object=obj):
            result = bpy.ops.object.geometry_node_bake_single(
                session_uid=obj.session_uid, modifier_name=mod.name, bake_id=bake.bake_id)
        if 'FINISHED' not in result:
            self.report({'ERROR'}, "Bake failed")
            return {'CANCELLED'}
        if bake.use_custom_simulation_frame_range:
            rng = (bake.frame_start, bake.frame_end)
        else:
            rng = (context.scene.frame_start, context.scene.frame_end)
        obj["sl_baked"] = list(rng)
        la = lineart_modifier(obj)
        if la and context.scene.sketchlines_setup.pause_lineart:
            obj["sl_lineart_vis"] = [la.show_viewport, la.show_render]
            la.show_viewport = False
            la.show_render = False
        self.report({'INFO'}, "Baked frames {}-{}".format(*rng))
        return {'FINISHED'}


class SKETCHLINES_OT_bake_delete(bpy.types.Operator):
    """Delete the bake so the lines are live again and the settings can be changed"""
    bl_idname = "sketchlines.bake_delete"
    bl_label = "Delete Bake"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        mod = sketch_modifier(context.active_object)
        return mod is not None and sketch_bake(mod) is not None

    def execute(self, context):
        obj = context.active_object
        mod = sketch_modifier(obj)
        bake = sketch_bake(mod)
        with context.temp_override(object=obj, active_object=obj):
            bpy.ops.object.geometry_node_bake_delete_single(
                session_uid=obj.session_uid, modifier_name=mod.name, bake_id=bake.bake_id)
        la = lineart_modifier(obj)
        vis = obj.get("sl_lineart_vis")
        if la and vis is not None:
            la.show_viewport, la.show_render = bool(vis[0]), bool(vis[1])
        for key in ("sl_baked", "sl_lineart_vis"):
            if key in obj:
                del obj[key]
        return {'FINISHED'}


# ---------------------------------------------------------------- panels

class _SubPanel:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Sketch Lines"
    bl_parent_id = "SKETCHLINES_PT_main"


class SKETCHLINES_PT_setup(_SubPanel, bpy.types.Panel):
    bl_label = "Setup"
    bl_idname = "SKETCHLINES_PT_setup"
    bl_order = 0

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        mod = sketch_modifier(obj)
        # Line Art and Sketch Lines both follow the scene camera, so this one
        # field switches the camera for every Sketch Lines object at once.
        col = layout.column(align=True)
        col.prop(context.scene, "camera", text="Camera", icon='CAMERA_DATA')
        if not context.scene.camera:
            col.label(text="Pick a camera: lines are drawn for it", icon='ERROR')

        if mod:
            row = layout.row(align=True)
            row.label(text=obj.name, icon='OUTLINER_OB_GREASEPENCIL')
            row.prop(mod, "show_viewport", text="")
            row.prop(mod, "show_render", text="")
            return

        col = layout.column(align=True)
        col.prop(context.scene.sketchlines_setup, "source")
        col.operator("sketchlines.create", icon='ADD')
        if obj and obj.type == 'GREASEPENCIL':
            layout.operator("sketchlines.add_to_active", icon='MODIFIER')


class _ParamPanel(_SubPanel):
    @classmethod
    def poll(cls, context):
        return sketch_modifier(context.active_object) is not None


class SKETCHLINES_PT_line(_ParamPanel, bpy.types.Panel):
    bl_label = "Line"
    bl_idname = "SKETCHLINES_PT_line"
    bl_order = 1

    def draw(self, context):
        mod = sketch_modifier(context.active_object)
        col = self.layout.column(align=True)
        col.enabled = not is_baked(context.active_object)
        draw_input(col, mod, "Thickness")
        draw_input(col, mod, "Taper")
        draw_input(col, mod, "Gap", "Overlap / Gap")


class SKETCHLINES_PT_wobble(_ParamPanel, bpy.types.Panel):
    bl_label = "Line Wobble"
    bl_idname = "SKETCHLINES_PT_wobble"
    bl_order = 3

    def draw(self, context):
        mod = sketch_modifier(context.active_object)
        col = self.layout.column(align=True)
        col.enabled = not is_baked(context.active_object)
        draw_input(col, mod, "Distortion")
        draw_input(col, mod, "Distortion Scale")


class SKETCHLINES_PT_animation(_ParamPanel, bpy.types.Panel):
    bl_label = "Animation"
    bl_idname = "SKETCHLINES_PT_animation"
    bl_order = 4

    def draw(self, context):
        mod = sketch_modifier(context.active_object)
        col = self.layout.column(align=True)
        col.enabled = not is_baked(context.active_object)
        draw_input(col, mod, "Seed")
        draw_input(col, mod, "Boil Every")


class SKETCHLINES_PT_bake(_ParamPanel, bpy.types.Panel):
    bl_label = "Bake"
    bl_idname = "SKETCHLINES_PT_bake"
    bl_order = 9

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        mod = sketch_modifier(obj)
        bake = sketch_bake(mod)
        if bake is None:
            layout.label(text="This node group has no Bake node", icon='ERROR')
            return
        baked = is_baked(obj)
        col = layout.column(align=True)
        col.enabled = not baked
        col.prop(bake, "use_custom_simulation_frame_range", text="Custom Frame Range")
        if bake.use_custom_simulation_frame_range:
            row = col.row(align=True)
            row.prop(bake, "frame_start", text="Start")
            row.prop(bake, "frame_end", text="End")
        else:
            col.label(text="Scene range {} - {}".format(context.scene.frame_start, context.scene.frame_end))
        col.prop(context.scene.sketchlines_setup, "pause_lineart")

        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("sketchlines.bake", icon='RENDER_ANIMATION')
        row.operator("sketchlines.bake_delete", text="", icon='TRASH')
        if baked:
            rng = obj["sl_baked"]
            layout.label(text="Baked {} - {}: settings frozen".format(rng[0], rng[1]), icon='CHECKMARK')
        else:
            layout.label(text="Live", icon='PLAY')


classes = (
    SKETCHLINES_SetupProps,
    SKETCHLINES_OT_create,
    SKETCHLINES_OT_add_to_active,
    SKETCHLINES_OT_bake,
    SKETCHLINES_OT_bake_delete,
    SKETCHLINES_PT_setup,
    SKETCHLINES_PT_line,
    SKETCHLINES_PT_wobble,
    SKETCHLINES_PT_animation,
    SKETCHLINES_PT_bake,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.sketchlines_setup = PointerProperty(type=SKETCHLINES_SetupProps)


def unregister():
    del bpy.types.Scene.sketchlines_setup
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
