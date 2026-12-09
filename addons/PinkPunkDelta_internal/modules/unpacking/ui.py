import bpy

from ... import identity as idn


def _active(context):
    o = context.active_object
    return o if o is not None and o in idn.objects() else None


class PPD_OT_blend_reset(bpy.types.Operator):
    """ALB and TEX back to Normal at 100 %, taking on the ramp's colors; SHD back to Overlay at 100 %"""
    bl_idname = "ppd.blend_reset"
    bl_label = "Reset Blending"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _active(context) is not None

    def execute(self, context):
        d = _active(context).ppd
        d.alb_blend = d.tex_blend = 'MIX'
        d.shd_blend = 'OVERLAY'
        d.alb_opacity = d.tex_opacity = d.shd_opacity = 1.0
        d.alb_original = d.tex_original = 0.0
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_PT_Unpacking(bpy.types.Panel):
    bl_label = "1.5 Shader Settings"
    bl_idname = "PINKPUNKDELTA_INTERNAL_PT_unpacking"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PPD"
    bl_parent_id = "PINKPUNKDELTA_INTERNAL_PT_color"
    bl_order = 4

    def draw(self, context):
        layout = self.layout
        o = _active(context)
        if o is not None:
            self._blending(layout, o.ppd)
        else:
            layout.label(text="Select a set-up object", icon='INFO')
        from ... import module_manager  # then Quality of Life's settings, in this one panel
        if module_manager.is_loaded("qol"):
            from ..qol import ui as qol_ui
            layout.separator()
            qol_ui.draw_settings(layout, context)

    @staticmethod
    def _blending(layout, d):
        col = layout.column(align=True)
        col.label(text="How the groups blend, as in Procreate:")
        for k in ("alb", "tex", "shd"):
            row = col.row(align=True)
            row.label(text=k.upper())
            row.prop(d, k + "_blend", text="")
            row.prop(d, k + "_opacity", text="")
        col = layout.column(align=True)
        col.label(text="Paint's own color (TEX 0: banded, 1: flat):")
        for k in ("alb", "tex"):
            col.prop(d, k + "_original", text=k.upper() + " Original", slider=True)
        layout.operator("ppd.blend_reset", icon='LOOP_BACK')
        sub = layout.column()
        sub.active = False
        sub.label(text="Inside a group, layers, masks and")
        sub.label(text="clipping are merged when it arrives.")


CLASSES = (PPD_OT_blend_reset, PINKPUNKDELTA_INTERNAL_PT_Unpacking)


def register():
    from ... import sidebar_tab        # in the tab the user named
    for c in CLASSES:
        sidebar_tab.register_panel(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
