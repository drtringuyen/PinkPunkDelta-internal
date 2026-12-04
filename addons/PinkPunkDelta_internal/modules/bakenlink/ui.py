import os

import bpy

from ... import identity as idn
from ... import module_manager
from ...pipekit.core import hooks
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


def elsewhere(o):
    """o is baked and sent in another file: its sheet's owner, or (in the master) the
    working file it went to."""
    return bool(idn.sheet_problem(o) or (o.ppd.work_file and idn.is_master()))


def draw_elsewhere(layout, o):
    """When another file bakes o (the master shows a working file's piece): one line saying
    where it is baked and sent, and a button that opens that file. True when drawn."""
    if not elsewhere(o):
        return False
    sh = idn.sheet_of(o)
    owner = sh.owner if sh is not None and idn.sheet_problem(o) else o.ppd.work_file
    col = layout.column(align=True)
    sub = col.row()
    sub.active = False
    sub.label(text=f"Baked & sent in {os.path.basename(owner) or 'its working file'}",
              icon='LINKED')
    if owner:
        col.operator("ppd.adv_open_work", text=f"Open {os.path.basename(owner)}",
                     icon='FILE_BLEND').work = owner
    return True


def draw_bake(layout, o, send=False):
    """[Source Mesh][picker][cage], then [Bake ALB + NOR], and with LiveLink on also
    [Send] (the PSD to the iPad) and [Receive], each its own button. A piece whose sheet
    another file owns gets only where to go instead."""
    if draw_elsewhere(layout, o):
        return
    sp = layout.split(factor=0.28)
    sp.label(text="Source Mesh")
    row = sp.row(align=True)
    row.prop(o.ppd, "original", text="")
    sub = row.row(align=True)
    sub.ui_units_x = 5
    sub.prop(o.ppd, "cage")
    if idn.is_master():         # the master only binds: baking is the working file's
        r = layout.row()
        r.active = False
        r.label(text="Bound here, baked in its working file: 2. Advance Setup > "
                     "Send to Working File", icon='INFO')
        return
    why = bake.problem(o)
    fetch = draw_source_warning(layout, o)
    if fetch is not None and why == idn.original_problem(o):
        why = ""                # Bake picks `fetch` first
    wm = bpy.context.window_manager
    if send and hasattr(wm, "ppd_send_size"):   # 8K / 4K, kept per PC
        sp = layout.split(factor=0.28)
        sp.label(text="Send Size")
        sp.row(align=True).prop(wm, "ppd_send_size", expand=True)
        hooks.call("livelink.draw_psd_layers", layout, wm, default=None)   # in or out, detail
    row = layout.row(align=True)
    if send:                # [Bake][Send][Receive]
        row = row.split(factor=0.5, align=True)
    left = row.row(align=True)
    left.enabled = not why
    op = left.operator("ppd.bake", text=why or "Bake ALB + NOR", icon='RENDER_STILL')
    op.object_name = o.name
    if send:
        right = row.row(align=True)
        st = _pack_state(o)
        if st is not None:      # a sheet (Advance Setup): Pack before it goes out
            sub = right.row(align=True)
            sub.alert = st["stale"]
            sub.operator("ppd.adv_pack", text="Pack", icon='PACKAGE').object_name = o.name
        # Send works without a Source Mesh: it sends what is already there
        right.operator("ppd.prepare_psd", text="Send", icon='EXPORT').object_name = o.name
        sub = right.row(align=True)     # on only when this object's PSD waits in PPD_Procreate
        waiting = bool(hooks.call("livelink.newest_psd", o, default=""))
        sub.enabled = waiting
        sub.alert = waiting and not hooks.call("livelink.auto_receive", default=True)
        sub.operator("ppd.receive_psd", text="Receive", icon='IMPORT').object_name = o.name
        right.prop(wm, "ppd_auto_receive", text="", icon='TIME')
        if st is not None and st["stale"] and hooks.call("livelink.packed_psd", o, default=""):
            col = layout.column(align=True)
            col.alert = True
            for line in ["Not packed:"] + _stale(st):
                col.label(text=line, icon='ERROR' if line == "Not packed:" else 'BLANK1')


def _pack_state(o):
    """Pack's state for o's sheet when this file paints it, else None."""
    sh = idn.sheet_of(o)
    if sh is None or not idn.owns_sheet(sh):
        return None
    return hooks.call("sheet.pack_state", sh, default=None)


def _stale(st):
    return hooks.call("sheet.stale_lines", st, default=[])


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
    """1.3: bake ALB + NOR from the Source Mesh; send the PSD to the iPad"""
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
        if link and not elsewhere(o) and not idn.is_master():
            hooks.call("livelink.draw_sent", layout, o, default=None)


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


def _classes():
    """The customer's edition: 1.4 Textures only (no 1.3 Bake & Send)."""
    return (PINKPUNKDELTA_INTERNAL_PT_Textures,) if idn.CUSTOMER else CLASSES


def register():
    from ... import sidebar_tab        # in the tab the user named
    for c in _classes():
        sidebar_tab.register_panel(c)


def unregister():
    for c in reversed(_classes()):
        bpy.utils.unregister_class(c)
