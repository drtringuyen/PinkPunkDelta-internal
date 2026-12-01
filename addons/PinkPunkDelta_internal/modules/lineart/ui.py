import bpy

from . import operators as ops


def _gn_prop(layout, mod, sid, text):
    """A GP Taper & Wobble input on the modifier (Blender 5.x keeps them in properties.inputs)."""
    item = getattr(getattr(getattr(mod, "properties", None), "inputs", None), sid, None)
    if item is not None and hasattr(item, "value"):
        layout.prop(item, "value", text=text)
    else:
        layout.prop(mod, f'["{sid}"]', text=text)


class PINKPUNKDELTA_INTERNAL_PT_Lineart(bpy.types.Panel):
    """Step 2: outlines of a collection as a Grease Pencil Line Art object"""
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
        p = context.scene.ppd_lineart
        row = layout.row(align=True)
        row.prop(p, "source", text="")
        row.operator("ppd.lineart_source_from_active", text="", icon='EYEDROPPER')
        layout.operator("ppd.lineart_add", icon='MOD_LINEART')
        if context.scene.camera is None:
            r = layout.row()
            r.alert = True
            r.label(text="No scene camera: Line Art draws nothing", icon='ERROR')

        for o in ops.lineart_objects(context):
            la = ops.lineart_modifier(o)
            gn = ops.gn_modifier(o)
            box = layout.box()
            head = box.row(align=True)
            head.label(text=o.name, icon='OUTLINER_OB_GREASEPENCIL')
            head.prop(la, "show_viewport", text="", emboss=False)
            head.prop(la, "show_render", text="", emboss=False)
            col = box.column(align=True)
            if la.source_type == 'COLLECTION':
                col.prop(la, "source_collection", text="")
                if la.source_collection is None:
                    col.label(text="No source collection", icon='ERROR')
            col.prop(la, "radius", text="Thickness")
            col.prop(la, "crease_threshold", text="Crease")
            if gn is not None:
                col = box.column(align=True)
                _gn_prop(col, gn, "Socket_2", "Taper")
                _gn_prop(col, gn, "Socket_3", "Wobble")
                _gn_prop(col, gn, "Socket_4", "Wobble Scale")


def register():
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_PT_Lineart)


def unregister():
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_PT_Lineart)
