import bpy

from . import hand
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
            draw_hand(box, o, la)


def _switch(row, o, extra, on, text, icon):
    op = row.operator("ppd.lineart_hand_extra", text=text, icon=icon, depress=on)
    op.object_name, op.extra = o.name, extra


def draw_hand(layout, o, la):
    """[Hand-Drawn] switch; when on, its sliders and the extras."""
    on = hand.is_on(o)
    row = layout.row(align=True)
    op = row.operator("ppd.lineart_hand", text="Hand-Drawn", icon='GREASEPENCIL', depress=on)
    op.object_name = o.name
    if not on:
        return
    col = layout.column(align=True)
    col.prop(la, "split_angle", text="Stroke Breaks")
    sm, ln, nz = (hand.get(o, n) for n in (hand.SMOOTH, hand.LENGTH, hand.NOISE))
    if sm:
        col.prop(sm, "factor", text="Smooth")
    if ln:
        r = col.row(align=True)
        _gn_prop(r, ln, "Socket_2", "Overshoot Start")
        _gn_prop(r, ln, "Socket_3", "End")
        r = col.row(align=True)
        _gn_prop(r, ln, "Socket_4", "Random")
        _gn_prop(r, ln, "Socket_5", "Seed")
    if nz:
        col.prop(nz, "factor", text="Line Wobble")
        col.prop(nz, "noise_scale", text="Wobble Size")

    row = layout.row(align=True)
    boil = hand.boil(o)
    _switch(row, o, 'BOIL', boil, "Boil", 'MOD_TIME')
    _switch(row, o, hand.OVERLAP, hand.has_extra(o, hand.OVERLAP), "Overlap", 'MOD_INSTANCE')
    row = layout.row(align=True)
    _switch(row, o, hand.PRESSURE, hand.has_extra(o, hand.PRESSURE), "Pressure", 'BRUSH_DATA')
    _switch(row, o, hand.INNER, hand.has_extra(o, hand.INNER), "Inner Lines", 'MOD_LINEART')

    col = layout.column(align=True)
    if boil and nz:
        col.prop(nz, "step", text="Boil Every (frames)")
    ov = hand.get(o, hand.OVERLAP)
    if ov:
        r = col.row(align=True)
        _gn_prop(r, ov, "Socket_4", "Overlap")
        _gn_prop(r, ov, "Socket_9", "Drift")
        r = col.row(align=True)
        _gn_prop(r, ov, "Socket_2", "Piece Length")
        _gn_prop(r, ov, "Socket_3", "Max Pieces")
        r = col.row(align=True)
        _gn_prop(r, ov, "Socket_5", "Spread")
        _gn_prop(r, ov, "Socket_6", "Bend")
        r = col.row(align=True)
        _gn_prop(r, ov, "Socket_7", "Fade")
        _gn_prop(r, ov, "Socket_8", "Seed")
    pr = hand.get(o, hand.PRESSURE)
    if pr:
        col.prop(pr, "factor_strength", text="Pressure Strength")
        col.prop(pr, "factor_thickness", text="Pressure Thickness")
    inner = hand.get(o, hand.INNER)
    if inner:
        col.prop(inner, "radius", text="Inner Thickness")


def register():
    from ... import sidebar_tab        # in the tab the user named
    sidebar_tab.register_panel(PINKPUNKDELTA_INTERNAL_PT_Lineart)


def unregister():
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_PT_Lineart)
