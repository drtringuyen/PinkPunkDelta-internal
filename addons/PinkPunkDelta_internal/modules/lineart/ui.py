import bpy

from . import nodes
from .operators import PPD_OT_lineart_convert


class PINKPUNKDELTA_INTERNAL_PT_Lineart(bpy.types.Panel):
    """Step 2: the outlines of a collection as hand-drawn lines"""
    bl_label = "2. Line Art"
    bl_idname = "PINKPUNKDELTA_INTERNAL_PT_lineart"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PPD"
    bl_parent_id = "PINKPUNKDELTA_INTERNAL_PT_main"
    bl_order = 2
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        o = nodes.current(context)
        _setup(layout, context, o)
        if o is None:
            return
        mod = nodes.modifier(o)
        _objects(layout, context, o)
        if not nodes.seed_is_automatic(mod.node_group):
            layout.operator("ppd.lineart_update", icon='FILE_REFRESH')
        _settings(layout, o, mod)
        _bake(layout, context, o, mod)


def _setup(layout, context, o):
    header, body = layout.panel("ppd_lineart_setup", default_closed=False)
    header.label(text="Setup")
    if body is None:
        return
    p = context.scene.ppd_lineart
    col = body.column(align=True)
    # the lines follow the scene's camera: this one field switches it for all of them
    col.prop(context.scene, "camera", text="", icon='CAMERA_DATA')
    if context.scene.camera is None:
        col.label(text="No scene camera: nothing is drawn", icon='ERROR')
    row = col.row(align=True)
    row.prop(p, "source", text="")
    row.operator("ppd.lineart_source_from_active", text="", icon='EYEDROPPER')
    col.operator("ppd.lineart_add", icon='MOD_LINEART')
    if PPD_OT_lineart_convert.poll(context):
        body.operator("ppd.lineart_convert", icon='MODIFIER')


def _objects(layout, context, current):
    """One line per object drawn; a click shows its settings below."""
    col = layout.column(align=True)
    for o in nodes.objects(context.scene):
        la, mod = nodes.lineart(o), nodes.modifier(o)
        row = col.row(align=True)
        row.operator("ppd.lineart_pick", text=o.name, icon='OUTLINER_OB_GREASEPENCIL',
                     depress=o == current).object_name = o.name
        row.prop(mod, "show_viewport", text="")
        row.prop(mod, "show_render", text="")
    la = nodes.lineart(current)
    if la is not None and la.source_type == 'COLLECTION':
        sub = col.row(align=True)
        sub.enabled = not nodes.baked(current)
        sub.prop(la, "source_collection", text="Draws")


def _settings(layout, o, mod):
    """Every input of the node group, in the sub-panels it has there."""
    for panel, inputs in nodes.panels(mod.node_group):
        header, body = layout.panel("ppd_lineart_" + panel.name.lower().replace(" ", "_"),
                                    default_closed=panel.default_closed)
        header.label(text=panel.name)
        if body is None:
            continue
        col = body.column(align=True)
        col.enabled = not nodes.baked(o)
        for item in inputs:
            if item.name == nodes.SEED:         # follows Boil Every (after Update Line Nodes)
                continue
            x = nodes.value(mod, item)
            if x is not None:
                col.prop(x, "value", text=item.name)


def _bake(layout, context, o, mod):
    bake = nodes.bake_slot(mod)
    if bake is None:
        return
    header, body = layout.panel("ppd_lineart_bake", default_closed=False)
    header.label(text="Bake")
    if body is None:
        return
    baked = nodes.baked(o)
    col = body.column(align=True)
    col.enabled = not baked
    col.prop(bake, "use_custom_simulation_frame_range", text="Custom Frame Range")
    if bake.use_custom_simulation_frame_range:
        row = col.row(align=True)
        row.prop(bake, "frame_start", text="Start")
        row.prop(bake, "frame_end", text="End")
    else:
        s = context.scene
        col.label(text=f"Scene range {s.frame_start} - {s.frame_end}")
    col.prop(context.scene.ppd_lineart, "pause")
    row = body.row(align=True)
    row.operator("ppd.lineart_bake", icon='RENDER_ANIMATION')
    row.operator("ppd.lineart_bake_delete", text="", icon='TRASH')
    if baked:
        body.label(text="Baked {} - {}: settings frozen".format(*o["sl_baked"]),
                   icon='CHECKMARK')


def register():
    from ... import sidebar_tab        # in the tab the user named
    sidebar_tab.register_panel(PINKPUNKDELTA_INTERNAL_PT_Lineart)


def unregister():
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_PT_Lineart)
