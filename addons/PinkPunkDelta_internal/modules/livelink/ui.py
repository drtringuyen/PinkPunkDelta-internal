import os
import struct

import bpy

from ... import module_manager
from ...pipekit.devicelink import pc
from . import core, operators, setup_ui


def draw_inbox(layout):
    """Files the iPad sent that no object answers to: assign each one, or drop it."""
    if not core.inbox:
        return
    box = layout.box()
    box.label(text=f"Received, no object yet ({len(core.inbox)})", icon='IMPORT')
    for it in core.inbox:
        row = box.row(align=True)
        row.label(text=it["stem"])
        row.operator("ppd.inbox_assign", text="Assign", icon='LINKED').item_id = it["id"]
        row.operator("ppd.inbox_drop", text="", icon='X').item_id = it["id"]


def _gb(n):
    return f"{n / 2 ** 30:.1f} GB" if n >= 2 ** 30 else f"{n / 2 ** 20:.0f} MB"


def draw_psd_layers(layout, wm):
    """PSD Layers (folded): each layer in or out, and its detail. The header shows what the
    iPad holds: Procreate keeps every layer at the full canvas."""
    if not hasattr(wm, "ppd_psd_uv"):
        return
    n, mem = core.ipad_memory()
    header, body = layout.panel("PPD_PSD_LAYERS", default_closed=True)
    header.label(text=f"PSD Layers: {n}, about {_gb(mem)} on the iPad", icon='RENDERLAYERS')
    if body is None:
        return
    col = body.box().column(align=True)
    for k in core.PSD_LAYERS:
        name = f"ppd_psd_{k.lower()}"
        row = col.row(align=True)
        row.prop(wm, name)
        sub = row.row(align=True)
        sub.enabled = getattr(wm, name)
        sub.prop(wm, name + "_detail", expand=True)


def psd_info(path):
    """'4K, 312 MB' of a PSD file, '' when it cannot be read."""
    try:
        with open(path, "rb") as f:
            head = f.read(22)
        h, w = struct.unpack(">II", head[14:22])
        return f"{w // 1024}K, {os.path.getsize(path) / 1e6:.0f} MB"
    except (OSError, struct.error):
        return ""


def draw_sent(layout, o):
    """Where the last PSD went (its canvas and size) and the linked canvas. Drawn in 1.3 Bake
    & Send under its Bake / Send / Receive buttons."""
    path = core.sent(o)
    if path:
        sub = layout.row()
        sub.active = False
        info = psd_info(path)
        sub.label(text=f"{core.OUTBOX}/{os.path.basename(path)}" + (f" ({info})" if info else ""),
                  icon='CHECKMARK')
    if o.ppd.canvas:
        layout.label(text=f"Canvas: {o.ppd.canvas}", icon='BRUSH_DATA')


class PINKPUNKDELTA_INTERNAL_PT_Livelink(bpy.types.Panel):
    """Step 0: connect the iPad (once per PC)"""
    bl_label = "0. iPad LiveLink"
    bl_idname = "PINKPUNKDELTA_INTERNAL_PT_livelink"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PPD"
    bl_parent_id = "PINKPUNKDELTA_INTERNAL_PT_main"
    bl_order = 0

    def draw(self, context):
        layout = self.layout
        box = layout.box()
        if core.server is None:
            box.operator("ppd.link_start", icon='PLAY')
        else:
            row = box.row()
            row.label(text="Listening", icon='CHECKMARK')
            row.operator("ppd.link_stop", icon='PAUSE')
            row.operator("ppd.link_guide", icon='HELP')
            box.template_icon(icon_value=operators.qr_icon(), scale=9.0)

        # what the iPad connects with, folded away once it is set up
        header, body = layout.panel("PPD_LINK_CONNECTION", default_closed=False)
        header.label(text="Connection Details", icon='LINKED')
        if body is not None:
            box = body.box()
            col = box.column(align=True)    # the lines touch: no gap between them
            # the PC's address for the iPad (typed only if the iPad cannot find it by name -
            # see its tooltip), then the shared folder, a click opens it
            sp = col.split(factor=0.28, align=True)
            sp.label(text="PC Address")
            r = sp.row(align=True)
            try:
                r.prop(context.window_manager, "ppd_link_host", text="",
                       placeholder=core.pc_name())
            except TypeError:           # a Blender without placeholders
                r.prop(context.window_manager, "ppd_link_host", text="")
            r.operator("ppd.open_share", text=core.watch_folder(), icon='FILE_FOLDER')
            if pc.supported():
                setup_ui.draw_account(col, box, context)
            setup_ui.draw_pc_setup(box, context)    # is this PC ready for the iPad
        draw_inbox(layout)              # what came from the iPad without an object yet

        if setup_ui.debug(context):
            col = layout.box().column(align=True)
            col.scale_y = 0.75
            col.label(text="Activity", icon='INFO')
            for m in list(core.log_lines)[:6]:
                col.label(text=m)


def register():
    from ... import sidebar_tab        # in the tab the user named
    sidebar_tab.register_panel(PINKPUNKDELTA_INTERNAL_PT_Livelink)


def unregister():
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_PT_Livelink)
