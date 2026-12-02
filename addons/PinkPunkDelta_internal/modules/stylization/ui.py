import os

import bpy

from ... import identity as idn
from . import operators, style


class PINKPUNKDELTA_INTERNAL_PT_Stylization(bpy.types.Panel):
    """1.6: a group of a Photoshop PSD merged into a new ALB, the original kept"""
    bl_label = "1.6 Stylization"
    bl_idname = "PINKPUNKDELTA_INTERNAL_PT_stylization"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PPD"
    bl_parent_id = "PINKPUNKDELTA_INTERNAL_PT_color"
    bl_order = 5
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        o = idn.active(context)
        if o is None:
            layout.label(text="Select a set-up object", icon='INFO')
            return
        s = o.ppd_style
        psd = operators._psd(o)

        sp = layout.split(factor=0.28)
        sp.label(text="PSD")
        r = sp.row()
        r.alert = bool(s.psd) and not os.path.isfile(psd)
        r.prop(s, "psd", text="")
        sp = layout.split(factor=0.28)
        sp.label(text="Group")
        r = sp.row(align=True)
        r.prop(s, "group", text="")
        r.operator("ppd.style_pick_group", text="", icon='VIEWZOOM')

        cur = style.current_alb(o)
        orig = style.find_original(o)
        box = layout.box()
        col = box.column(align=True)
        if not cur:
            col.alert = True
            col.label(text="No ALB yet: bake it in 1.3", icon='ERROR')
        elif style.looks_stylized(o):
            meta = style.read_meta(orig)
            col.label(text=f"ALB is stylized: \"{meta.get('group', '?')}\"", icon='BRUSH_DATA')
            sub = col.row()
            sub.active = False
            sub.label(text=f"from {os.path.basename(meta.get('psd', ''))}, "
                           f"{meta.get('stylized', '')}")
        else:
            col.label(text="ALB is the baked one", icon='IMAGE_RGB')
        r = col.row(align=True)
        r.active = bool(orig)
        r.label(text=f"Original: {style.ORIG_DIR}/{os.path.basename(orig)}" if orig
                else "Original: kept on the first Stylize", icon='FILE_IMAGE')
        if orig:
            r.operator("ppd.open_original_alb", text="", icon='FILE_FOLDER', emboss=False)

        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("ppd.stylize_alb", icon='BRUSH_DATA').object_name = o.name
        row.operator("ppd.restore_alb", icon='LOOP_BACK').object_name = o.name


def register():
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_PT_Stylization)


def unregister():
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_PT_Stylization)
