import os

import bpy

from ... import identity as idn
from ... import module_manager
from . import bake, operators

ICON = {"ALB": 'IMAGE_RGB', "NOR": 'NORMALS_FACE', "SHD": 'SHADING_RENDERED',
        "TEX": 'TEXTURE'}


def draw_busy(layout):
    """While baking: a progress bar, and that Blender is busy (a bake freezes it for a while:
    clicking then only queues up)."""
    if not operators.busy:
        return
    done, total = operators.progress
    box = layout.box()
    box.alert = True
    text = f"{operators.busy}  ({done + 1} of {total})" if total else operators.busy
    try:
        box.progress(factor=done / total if total else 0.0, type='BAR', text=text)
    except AttributeError:
        box.label(text=text, icon='RENDER_STILL')
    box.label(text="Blender is busy: please wait, Esc stops after this one", icon='INFO')


def draw_texture(layout, obj, kind):
    """[name: shows it in the UV editor] [path] [load] [folder] [refresh]"""
    img = idn.image(obj, kind)
    path = idn.abspath(img) if img else ""
    missing = img is not None and not os.path.isfile(path)
    split = layout.split(factor=0.3, align=True)
    left = split.row(align=True)
    left.alignment = 'LEFT'

    def op(row, idname, icon, text="", **kw):
        o = row.operator(idname, text=text, icon=icon, **kw)
        o.object_name, o.kind = obj.name, kind

    if img is not None:
        op(left, "ppd.show_image", ICON[kind], text=kind, emboss=False)
    else:
        left.label(text=kind, icon=ICON[kind])
    row = split.row(align=True)
    name = row.row(align=True)
    name.alert = missing
    if img is None:
        name.active = False
        name.label(text="(none yet)")
    else:
        folder = os.path.basename(os.path.dirname(path))
        name.label(text=f"{folder}/{os.path.basename(path)}" + (" not found" if missing else ""))
    op(row, "ppd.load_texture", 'IMPORT')
    op(row, "ppd.open_folder", 'FILE_FOLDER')
    op(row, "ppd.reload_texture", 'FILE_REFRESH')


def draw_source_warning(layout, o):
    """In red when the Source Mesh is empty or gone (joined / deleted), with the mesh that
    would replace it. Returns that mesh or None."""
    why = idn.original_problem(o)
    if not why:
        return None
    fetch = idn.find_original(o, bpy.context.scene)
    col = layout.column(align=True)
    col.alert = True
    col.label(text=why, icon='ERROR')
    if fetch is not None:
        col.operator("ppd.fetch_original", text=f"Use {fetch.name}",
                     icon='EYEDROPPER').object_name = o.name
    else:
        col.label(text="Pick the high-res mesh to bake from")
    return fetch


def draw_bake(layout, o, send=False):
    """[Source Mesh][picker][cage], then one button: Bake & Send (bake ALB + NOR, then the
    PSD to the iPad) with LiveLink on, else Bake ALB + NOR."""
    sp = layout.split(factor=0.28)
    sp.label(text="Source Mesh")
    row = sp.row(align=True)
    row.prop(o.ppd, "original", text="")
    sub = row.row(align=True)
    sub.ui_units_x = 5
    sub.prop(o.ppd, "cage")
    why = bake.problem(o)
    fetch = draw_source_warning(layout, o)
    if fetch is not None and why == idn.original_problem(o):
        why = ""                # Bake picks `fetch` first
    wm = bpy.context.window_manager
    if send and hasattr(wm, "ppd_send_size"):   # 8K / 4K, kept per PC
        sp = layout.split(factor=0.28)
        sp.label(text="Send Size")
        sp.row(align=True).prop(wm, "ppd_send_size", expand=True)
    row = layout.row(align=True)
    if send:                # [Bake & Send][Receive]: Receive unpacks a PSD LiveLink missed
        row = row.split(factor=0.7, align=True)
    left = row.row(align=True)
    if why and send:        # nothing to bake from: the one button only sends what is there
        left.operator("ppd.prepare_psd", text="Send to iPad", icon='EXPORT').object_name = o.name
    else:
        left.enabled = not why
        op = left.operator("ppd.bake", text=why or ("Bake & Send" if send else "Bake ALB + NOR"),
                           icon='RENDER_STILL')
        op.object_name, op.send = o.name, send
    if send:                # on only when this object's PSD is waiting in PPD_Procreate
        from ..livelink import core as link_core
        sub = row.row(align=True)
        sub.enabled = bool(link_core.newest_psd(o))
        sub.operator("ppd.receive_psd", text="Receive", icon='IMPORT').object_name = o.name


def _object(layout):
    """The active set-up object, or None with a hint in its place."""
    o = idn.active(bpy.context)
    if o is None:
        text = "Select a set-up object" if idn.objects() else "Set up an object in 1.1 first"
        layout.label(text=text, icon='INFO')
    return o


class _Step(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PPD"
    bl_parent_id = "PINKPUNKDELTA_INTERNAL_PT_color"


class PINKPUNKDELTA_INTERNAL_PT_Bakenlink(_Step):
    """1.3: bake ALB + NOR from the Source Mesh, send the PSD to the iPad"""
    bl_label = "1.3 Bake & Send"
    bl_idname = "PINKPUNKDELTA_INTERNAL_PT_bakenlink"
    bl_order = 2

    def draw(self, context):
        layout = self.layout
        draw_busy(layout)
        o = _object(layout)
        if o is None:
            return
        link = module_manager.is_loaded("livelink")
        draw_bake(layout, o, send=link)
        if link:
            from ..livelink import ui as link_ui
            link_ui.draw_sent(layout, o)


class PINKPUNKDELTA_INTERNAL_PT_Textures(_Step):
    """1.4: the object's textures: show, load, open the folder, reload"""
    bl_label = "1.4 Textures"
    bl_idname = "PINKPUNKDELTA_INTERNAL_PT_textures"
    bl_order = 3

    def draw(self, context):
        o = _object(self.layout)
        if o is None:
            return
        col = self.layout.box().column(align=True)
        for k in idn.KINDS:
            draw_texture(col, o, k)


CLASSES = (PINKPUNKDELTA_INTERNAL_PT_Bakenlink, PINKPUNKDELTA_INTERNAL_PT_Textures)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
