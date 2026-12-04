"""2. Advance Setup panel: the project, its sheets, and the hand-over between the working files
and the master."""
import os
import time

import bpy

from ... import identity as idn
from . import export, project, transfer

_waiting = {"t": 0.0, "file": "", "back": [], "out": None}


def _hand_over():
    """back_waiting / out_waiting, looked up at most every 2 s (the panel draws often)."""
    if time.time() - _waiting["t"] > 2.0 or _waiting["file"] != bpy.data.filepath:
        role = project.role()
        _waiting["back"] = transfer.back_waiting() if role == 'MASTER' else []
        _waiting["files"] = project.work_files() if role == 'MASTER' else []
        _waiting["out"] = transfer.out_waiting() if role == 'WORK' else None
        _waiting["t"], _waiting["file"] = time.time(), bpy.data.filepath
    return _waiting["back"], _waiting["out"]


class PPD_UL_sheets(bpy.types.UIList):
    def draw_item(self, context, layout, data, sh, icon, active_data, active_prop, index=0):
        row = layout.row(align=True)
        mine = idn.owns_sheet(sh)
        row.label(text=sh.label, icon='TEXTURE' if mine else 'LINKED')
        exists, changed, by = project.psd_state(sh)
        sub = row.row(align=True)
        sub.alignment = 'RIGHT'
        if by:
            sub.label(text="", icon='LOCKED')
        if changed:
            sub.alert = True
            sub.label(text="", icon='IMPORT')
        elif not exists:
            sub.label(text="", icon='DOT')
        sub.label(text=os.path.splitext(os.path.basename(sh.owner))[0] if not mine else "")


def _all_layers_toggle(row):
    """Unpack: every layer on (default), or the PSD's own visibility kept."""
    d = idn.scene_data()
    row.prop(d, "unpack_all_layers", text="",
             icon='HIDE_OFF' if d.unpack_all_layers else 'HIDE_ON')


def _draw_sheet(layout, sh):
    box = layout.box()
    col = box.column(align=True)
    mine = idn.owns_sheet(sh)
    n = sum(1 for o in idn.objects() if o.ppd.sheet == sh.sid)
    col.label(text=f"{sh.label}: {n} piece{'' if n == 1 else 's'} here, painted in "
                   f"{'this file' if mine else sh.owner}",
              icon='TEXTURE' if mine else 'LINKED')
    row = col.row(align=True)
    row.label(text=f"PSD  {sh.psd}", icon='FILE_IMAGE')
    row.operator("ppd.adv_relink_psd", text="", icon='FILEBROWSER')
    row = col.row(align=True)
    row.label(text=f"Textures  {sh.folder}", icon='FILE_FOLDER')
    row.operator("ppd.adv_relink_folder", text="", icon='FILEBROWSER')
    exists, changed, by = project.psd_state(sh)
    st = project.pack_state(sh) if mine else None
    if mine:
        row = box.row(align=True)
        sub = row.row(align=True)
        sub.alert = st["stale"] and exists
        sub.operator("ppd.adv_pack", text="Pack", icon='PACKAGE').index = \
            list(idn.scene_data().sheets).index(sh)
        row.operator("ppd.adv_open_psd", text="Open PSD" if exists else "Make & Open PSD",
                     icon='GREASEPENCIL')
        sub = row.row(align=True)
        sub.alert = changed
        sub.operator("ppd.adv_unpack_sheet", text="Unpack PSD", icon='IMPORT')
        _all_layers_toggle(row)
        if by:
            row.operator("ppd.adv_release", text="", icon='UNLOCKED')
    if by:
        box.label(text=f"Checked out by {by}", icon='LOCKED')
    if changed:
        box.label(text="The PSD was saved since its last unpack", icon='INFO')
    if st is not None and st["stale"] and exists:
        col = box.column(align=True)
        col.alert = True
        for i, line in enumerate(["Not packed:"] + project.stale_lines(st)):
            col.label(text=line, icon='ERROR' if i == 0 else 'BLANK1')
    for name in project.psd_conflicts(sh):
        r = box.row()
        r.alert = True
        r.label(text=f"Conflict copy: {name} - merge it by hand", icon='ERROR')


def _draw_high(layout, context):
    """Offload / Bring Back for the active high-poly source (a piece's Original)."""
    o = context.active_object
    if o is None or o.type != 'MESH' or o.ppd.is_setup or \
            not any(p.ppd.original == o for p in idn.objects()):
        return
    if o.library is None:
        layout.operator("ppd.adv_externalize", icon='LINK_BLEND')
    elif project.high_lib(o):
        r = layout.row(align=True)
        r.label(text=f"{o.name}: linked from {project.HIGH}", icon='LINKED')
        r.operator("ppd.adv_bring_back", text="Bring Back", icon='IMPORT')


class PINKPUNKDELTA_INTERNAL_PT_AdvanceSetup(bpy.types.Panel):
    """Step 2: projects - working files, sheets and the master (the rig)"""
    bl_label = "2. Advance Setup"
    bl_idname = "PINKPUNKDELTA_INTERNAL_PT_advance_setup"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PPD"
    bl_parent_id = "PINKPUNKDELTA_INTERNAL_PT_main"
    bl_order = 2

    def draw(self, context):
        layout = self.layout
        role = project.role()
        if not role:
            layout.label(text="This .blend is not in a project", icon='INFO')
            layout.operator("ppd.adv_new_project", icon='NEWFOLDER')
            return
        s = idn.scene_data()
        name = project.asset_name()
        if role == 'MASTER':
            layout.label(text=f"{name}: master (the rig)", icon='ARMATURE_DATA')
        else:
            layout.label(text=f"{name}: {project.this_rel()}", icon='FILE_BLEND')

        layout.label(text="Sheets")
        row = layout.row()
        row.template_list("PPD_UL_sheets", "", s, "sheets", s, "active_sheet", rows=3)
        col = row.column(align=True)
        if role == 'WORK':
            col.operator("ppd.adv_new_sheet", text="", icon='ADD')
            col.operator("ppd.adv_assign", text="", icon='LINKED')
            col.operator("ppd.adv_unassign", text="", icon='UNLINKED')
        col.operator("ppd.adv_scan", text="", icon='FILE_REFRESH')
        if 0 <= s.active_sheet < len(s.sheets):
            _draw_sheet(layout, s.sheets[s.active_sheet])
        if role == 'WORK':
            row = layout.row(align=True)
            row.operator("ppd.adv_unpack_file", icon='IMPORT')
            _all_layers_toggle(row)

        back, out = _hand_over()
        box = layout.box()
        if role == 'WORK':
            if out is not None:
                col = box.column(align=True)
                col.alert = True
                rigged = any(p.get("rig") for p in out.get("pieces", []))
                col.label(text="The master sent " + (
                    "rigged pieces" if rigged else "pieces") + f" (by {out.get('by', '?')})",
                    icon='ERROR')
                col.operator("ppd.adv_receive_master",
                             text=f"Receive from Master ({len(out.get('pieces', []))})",
                             icon='IMPORT')
            n = len(transfer.pieces_here())
            box.operator("ppd.adv_send_back", text=f"Send Back to Master ({n} pieces)",
                         icon='EXPORT')
            loose = transfer.no_sheet()
            if loose:
                r = box.row()
                r.active = False
                r.label(text=f"{len(loose)} on no sheet yet", icon='INFO')
            rigs = [o for o in bpy.data.objects if o.type == 'ARMATURE'
                    and o.override_library is not None]
            if rigs:
                r = box.row(align=True)
                r.label(text=", ".join(o.name for o in rigs) + ": the master's rig",
                        icon='ARMATURE_DATA')
                r.operator("ppd.adv_reload_rig", text="", icon='FILE_REFRESH')
            _draw_high(box, context)
        else:
            box.operator("ppd.adv_send_new", icon='EXPORT')
            _draw_high(box, context)
            box.label(text="Working files", icon='FILE_BLEND')
            sent = {rel: (data, new) for rel, data, new in back}
            files = _waiting.get("files", [])
            if not files:
                box.label(text="None yet")
            for rel in files:
                r = box.row(align=True)
                data, new = sent.get(rel, ({}, False))
                n_here = sum(1 for o in idn.objects() if o.ppd.work_file == rel)
                text = f"{os.path.basename(rel)}  ({n_here} here"
                text += (f", sent back by {data.get('by', '?')})" if data
                         else ", nothing sent back yet)")
                r.label(text=text)
                sub = r.row(align=True)
                sub.alert = new
                sub.enabled = bool(data)
                sub.operator("ppd.adv_receive", text="Receive", icon='IMPORT').work = rel
                r.operator("ppd.adv_open_work", text="", icon='FILE_BLEND').work = rel
            r = box.row(align=True)
            r.operator("ppd.adv_send_out", icon='EXPORT')
            r.operator("ppd.adv_open_work", text="Open Working File", icon='FILE_BLEND').work = ""
            box = layout.box()
            dest = export.destination()
            r = box.row(align=True)
            r.label(text=project.config().get("export", "") or "No export folder",
                    icon='PACKAGE')
            r.operator("ppd.adv_set_export", text="", icon='FILEBROWSER')
            r = box.row(align=True)
            r.enabled = bool(dest)
            r.operator("ppd.adv_export", text="Export 8K").size = '0'
            r.operator("ppd.adv_export", text="Export 4K").size = '4096'
            r.prop(idn.scene_data(), "export_pack", text="", icon='PACKAGE')
        layout.operator("ppd.adv_check", icon='CHECKMARK')


CLASSES = (PPD_UL_sheets, PINKPUNKDELTA_INTERNAL_PT_AdvanceSetup)


def register():
    from ... import sidebar_tab        # in the tab the user named
    for c in CLASSES:
        sidebar_tab.register_panel(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
