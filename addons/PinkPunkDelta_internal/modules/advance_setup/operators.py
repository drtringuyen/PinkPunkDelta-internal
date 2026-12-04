"""Advance Setup operators. Everything that changes the .blend has UNDO (never from a timer)."""
import os
import subprocess
import time

import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty
from bpy_extras.io_utils import ImportHelper

from ... import identity as idn
from ...pipekit.core import hooks
from ...pipekit.devicelink import watch
from . import export, project, transfer


def _sheet(context, index=-1):
    s = idn.scene_data()
    i = s.active_sheet if index < 0 else index
    return s.sheets[i] if 0 <= i < len(s.sheets) else None


def _need(cls, ok, why):
    if not ok:
        cls.poll_message_set(why)
    return ok


# ------------------------------------------------------------------ the project
class PPD_OT_adv_new_project(bpy.types.Operator):
    """Make this .blend's folder a project with this file as its master (the rig): 00.HighMesh, 01.Bake and 02.FinalTextures are made beside it"""
    bl_idname = "ppd.adv_new_project"
    bl_label = "Make Project Here"

    @classmethod
    def poll(cls, context):
        return _need(cls, bool(bpy.data.filepath) and not idn.in_project(),
                     "Save the .blend first (outside any project)")

    def execute(self, context):
        root = os.path.dirname(bpy.data.filepath)
        project.create(root, idn.file_stem(), os.path.basename(bpy.data.filepath))
        self.report({'INFO'}, f"{root} is a project now")
        return {'FINISHED'}


class PPD_OT_adv_set_export(bpy.types.Operator):
    """Pick the folder Export writes the customer's .blend and Textures to (kept relative to the project)"""
    bl_idname = "ppd.adv_set_export"
    bl_label = "Export Folder"

    directory: StringProperty(subtype='DIR_PATH')

    def invoke(self, context, event):
        self.directory = export.destination() or idn.project_root()
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        rel = project.rel_to_project(self.directory)
        if not rel:
            self.report({'ERROR'}, "Pick a folder on the project's drive")
            return {'CANCELLED'}
        path = os.path.join(idn.project_root(), idn.PROJECT_FILE)
        data = project.read_json(path)
        data["export"] = rel
        project.write_json(path, data)
        return {'FINISHED'}


# ------------------------------------------------------------------ sheets
class PPD_OT_adv_new_sheet(bpy.types.Operator):
    """A new sheet for the selected set-up objects, painted in this working file. Its textures start as the active object's"""
    bl_idname = "ppd.adv_new_sheet"
    bl_label = "New Sheet"
    bl_options = {'REGISTER', 'UNDO'}

    label: StringProperty(name="Name")

    @classmethod
    def poll(cls, context):
        return _need(cls, project.role() == 'WORK' and any(
            o.type == 'MESH' and o.ppd.is_setup for o in context.selected_objects),
            "In a working file: select set-up objects")

    def invoke(self, context, event):
        o = context.active_object
        self.label = o.name if o else "Sheet"
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == 'MESH' and o.ppd.is_setup]
        a = context.active_object
        if a in objs:
            objs.remove(a)
            objs.insert(0, a)
        sh = project.new_sheet(self.label or objs[0].name)
        project.assign(objs, sh)
        s = idn.scene_data()
        s.active_sheet = len(s.sheets) - 1
        self.report({'INFO'}, f"Sheet {sh.label}: {len(objs)} piece(s)")
        return {'FINISHED'}


class PPD_OT_adv_assign(bpy.types.Operator):
    """Put the selected set-up objects on the highlighted sheet (they share its PSD and textures; their UVs must not overlap)"""
    bl_idname = "ppd.adv_assign"
    bl_label = "Assign"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        sh = _sheet(context)
        return _need(cls, sh is not None and idn.owns_sheet(sh) and any(
            o.type == 'MESH' and o.ppd.is_setup for o in context.selected_objects),
            "Highlight a sheet of this working file and select set-up objects")

    def execute(self, context):
        sh = _sheet(context)
        objs = [o for o in context.selected_objects if o.type == 'MESH' and o.ppd.is_setup]
        project.assign(objs, sh, take_textures=False)
        return {'FINISHED'}


class PPD_OT_adv_unassign(bpy.types.Operator):
    """Take the selected objects off their sheet (their textures stay where they are)"""
    bl_idname = "ppd.adv_unassign"
    bl_label = "Off Sheet"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _need(cls, project.role() == 'WORK' and any(
            o.type == 'MESH' and o.ppd.sheet for o in context.selected_objects),
            "Select pieces on a sheet")

    def execute(self, context):
        changed = {o.ppd.sheet for o in context.selected_objects if o.type == 'MESH'}
        for o in context.selected_objects:
            if o.type == 'MESH':
                o.ppd.sheet = ""
        for sid in changed:
            sh = idn.sheet_by_id(sid)
            if sh is not None and idn.owns_sheet(sh):
                project.write_sheet(sh)
        return {'FINISHED'}


class PPD_OT_adv_scan(bpy.types.Operator):
    """Read every sheet.json of 02.FinalTextures into this file and show each piece's sheet textures again"""
    bl_idname = "ppd.adv_scan"
    bl_label = "Refresh Sheets"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return idn.in_project()

    def execute(self, context):
        project.forget_cache()
        n = project.scan_sheets()
        for o in idn.objects():
            if o.ppd.sheet:
                project.show_sheet(o)
        self.report({'INFO'}, f"{n} sheets")
        return {'FINISHED'}


class PPD_OT_adv_relink_psd(bpy.types.Operator, ImportHelper):
    """Point the highlighted sheet at another PSD. From then on Open, Unpack and the watcher use it"""
    bl_idname = "ppd.adv_relink_psd"
    bl_label = "Relink PSD"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".psd"
    filter_glob: StringProperty(default="*.psd", options={'HIDDEN'})
    index: IntProperty(default=-1, options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return _sheet(context) is not None

    def execute(self, context):
        sh = _sheet(context, self.index)
        rel = project.rel_to_project(self.filepath)
        if not rel:
            self.report({'ERROR'}, "Pick a PSD on the project's drive")
            return {'CANCELLED'}
        sh.psd = rel
        project.write_sheet(sh)
        self.report({'INFO'}, f"{sh.label}: PSD {rel}")
        return {'FINISHED'}


class PPD_OT_adv_relink_folder(bpy.types.Operator):
    """Point the highlighted sheet at another texture folder (its ALB_ / NOR_ / SHD_ / TEX_<sheet>.png)"""
    bl_idname = "ppd.adv_relink_folder"
    bl_label = "Relink Folder"
    bl_options = {'REGISTER', 'UNDO'}

    directory: StringProperty(subtype='DIR_PATH')
    index: IntProperty(default=-1, options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return _sheet(context) is not None

    def invoke(self, context, event):
        sh = _sheet(context, self.index)
        self.directory = idn.project_abs(sh.folder)
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        sh = _sheet(context, self.index)
        rel = project.rel_to_project(self.directory)
        if not rel:
            self.report({'ERROR'}, "Pick a folder on the project's drive")
            return {'CANCELLED'}
        sh.folder = rel.rstrip("/")
        for o in idn.objects():
            if o.ppd.sheet == sh.sid:
                project.show_sheet(o)
        project.write_sheet(sh)
        return {'FINISHED'}


def _sheet_items(self, context):
    items = [('AUTO', "From the PSD", "The sheet whose key is in the PSD's UV layer, "
                                      "else the one named like the file")]
    for sh in idn.scene_data().sheets:
        items.append((sh.sid, sh.label, f"Painted in {sh.owner}"))
    return items


class PPD_OT_adv_unpack_file(bpy.types.Operator, ImportHelper):
    """Unpack any PSD onto a sheet: the one its UV layer names, or the one you pick. The old textures go to _previous"""
    bl_idname = "ppd.adv_unpack_file"
    bl_label = "Unpack from File"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".psd"
    filter_glob: StringProperty(default="*.psd", options={'HIDDEN'})
    sheet: EnumProperty(name="Sheet", items=_sheet_items)

    @classmethod
    def poll(cls, context):
        return _need(cls, project.role() == 'WORK', "Unpack in the working file that paints it")

    def execute(self, context):
        if self.sheet == 'AUTO':
            sh, how = project.guess_sheet(self.filepath)
            if sh is None:
                self.report({'ERROR'}, "This PSD names no sheet: pick its sheet in the "
                                       "file browser's options")
                return {'CANCELLED'}
        else:
            sh, how = idn.sheet_by_id(self.sheet), "your pick"
        try:
            msg = project.unpack_psd(self.filepath, sh)
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{sh.label} (by {how}): {msg}")
        return {'FINISHED'}


class PPD_OT_adv_unpack_sheet(bpy.types.Operator):
    """Unpack the sheet's own PSD (the one Photoshop saves) into its textures"""
    bl_idname = "ppd.adv_unpack_sheet"
    bl_label = "Unpack PSD"
    bl_options = {'REGISTER', 'UNDO'}

    index: IntProperty(default=-1, options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        sh = _sheet(context)
        return _need(cls, sh is not None and idn.owns_sheet(sh) and
                     os.path.isfile(idn.project_abs(sh.psd)),
                     "Its working file unpacks it, once the PSD is there")

    def execute(self, context):
        sh = _sheet(context, self.index)
        try:
            msg = project.unpack_psd(idn.project_abs(sh.psd), sh)
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class PPD_OT_adv_open_psd(bpy.types.Operator):
    """Open the sheet's PSD in Photoshop (made from the textures when there is none) and check it out: the others see who works on it"""
    bl_idname = "ppd.adv_open_psd"
    bl_label = "Open PSD"

    index: IntProperty(default=-1, options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        sh = _sheet(context)
        return _need(cls, sh is not None and idn.owns_sheet(sh),
                     "Open it from the working file that paints it")

    def invoke(self, context, event):
        sh = _sheet(context, self.index)
        if sh is not None and os.path.isfile(idn.project_abs(sh.psd)):
            st = project.pack_state(sh, fresh=True)
            if st["stale"]:
                return context.window_manager.invoke_confirm(
                    self, event, title=f"{sh.label} is not packed",
                    message="\n".join(project.stale_lines(st) +
                                      ["Pack first to get these into the PSD."]),
                    confirm_text="Open Anyway", icon='WARNING')
        return self.execute(context)

    def execute(self, context):
        sh = _sheet(context, self.index)
        path = idn.project_abs(sh.psd)
        by = project.psd_state(sh)[2]
        if by and by != project.who():
            self.report({'WARNING'}, f"{sh.label} is checked out by {by}")
        try:
            if not os.path.isfile(path):
                project.build_psd(sh)
            project.check_out(sh)
            if hasattr(os, "startfile"):
                os.startfile(path)
            else:
                subprocess.Popen(["open", path])
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        return {'FINISHED'}


_pack_shown = {}    # sid -> pack_state at the dialog: draw() shows it, execute() packs


def _wrap(layout, text, width=62, **kw):
    words, line = text.split(), ""
    for w in words:
        if line and len(line) + len(w) + 1 > width:
            layout.label(text=line, **kw)
            line, kw = w, {}
        else:
            line = f"{line} {w}".strip()
    if line:
        layout.label(text=line, **kw)


def _pack_sheet(context, index=-1, object_name=""):
    if object_name:
        o = bpy.data.objects.get(object_name)
        return idn.sheet_of(o) if o is not None else None
    return _sheet(context, index)


class PPD_OT_adv_pack(bpy.types.Operator):
    """Bring the sheet's PSD up to date before it goes out (Send, Open PSD): Procreate's newest PSD, and what Blender painted or baked since as a layer on top of each group. Shows what it will do first"""
    bl_idname = "ppd.adv_pack"
    bl_label = "Pack"

    index: IntProperty(default=-1, options={'HIDDEN'})
    object_name: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    base: EnumProperty(
        name="Keep", items=[
            ('AUTO', "Newest", "The one saved last"),
            ('PROCREATE', "Procreate's", "Procreate's PSD becomes the base"),
            ('PSD', "The PSD's", "The PSD (Photoshop / Affinity) stays the base")],
        options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return _need(cls, project.role() != "", "Only in a project file (2. Advance Setup)")

    def invoke(self, context, event):
        sh = _pack_sheet(context, self.index, self.object_name)
        if sh is None or not idn.owns_sheet(sh):
            self.report({'WARNING'}, "Pack it in the working file that paints its sheet")
            return {'CANCELLED'}
        _pack_shown[sh.sid] = project.pack_state(sh, fresh=True)
        return context.window_manager.invoke_props_dialog(
            self, width=460, title=f"Pack {sh.label}", confirm_text="Pack")

    def draw(self, context):
        sh = _pack_sheet(context, self.index, self.object_name)
        st = _pack_shown.get(sh.sid) if sh is not None else None
        if st is None:
            return
        col = self.layout.column(align=True)
        psd = idn.project_abs(sh.psd)
        proc = st["procreate"]
        if proc and st["psd_new"]:
            box = col.box()
            box.alert = True
            _wrap(box, f"Both changed since the last Pack: Procreate's "
                       f"{os.path.basename(proc[1])} and {sh.psd} (Photoshop / Affinity). "
                       f"Keep which one as the base?", icon='ERROR')
            box.row().prop(self, "base", expand=True)
            col.separator()
        if proc:
            _wrap(col, f"Base: {os.path.basename(proc[1])}, saved by Procreate at "
                       f"{time.strftime('%H:%M', time.localtime(proc[0]))}", icon='IMPORT')
            if os.path.dirname(proc[1]) == core_watch_folder() and not \
                    watch_received(proc[1]):
                _wrap(col, "It is not in Blender yet: Unpack PSD afterwards to see it",
                      icon='INFO')
        elif os.path.isfile(psd):
            _wrap(col, f"Base: {sh.psd}", icon='FILE_IMAGE')
        else:
            _wrap(col, f"No PSD yet: {sh.psd} is made from the textures", icon='FILE_NEW')
        if st["dirty"]:
            _wrap(col, "Painted, not saved yet: " + ", ".join(st["dirty"]) +
                  " - saved first", icon='FILE_TICK')
        if st["blender"] and (os.path.isfile(psd) or proc):
            _wrap(col, "Changed in Blender: " + ", ".join(st["blender"]) + ". Each gets a "
                  "layer 'Blender <date>' on top of its group, with only the pixels that "
                  "changed", icon='BLENDER')
            if not st["packed"]:
                _wrap(col, "First Pack: every texture is compared with the PSD", icon='INFO')
        if not (proc or st["blender"] or st["dirty"]) and os.path.isfile(psd):
            _wrap(col, "Up to date: nothing to pack", icon='CHECKMARK')
        by = project.psd_state(sh)[2]
        if by:
            sub = col.column(align=True)
            sub.alert = True
            _wrap(sub, f"Checked out by {by}: if Photoshop or Affinity has it open, close it "
                       f"there without saving, or it saves over the Pack", icon='LOCKED')
        for name in project.psd_conflicts(sh):
            _wrap(col, f"Conflict copy {name} is left alone", icon='ERROR')
        if os.path.isfile(psd):
            r = col.row()
            r.active = False
            r.label(text=f"The PSD before goes to _previous", icon='FILE_BACKUP')

    def execute(self, context):
        sh = _pack_sheet(context, self.index, self.object_name)
        if sh is None:
            return {'CANCELLED'}
        if context.window:
            context.window.cursor_set('WAIT')
        try:
            notes = project.pack(sh, self.base)
        except (RuntimeError, OSError, ValueError, MemoryError) as e:
            self.report({'ERROR'}, str(e) or "Out of memory")
            return {'CANCELLED'}
        finally:
            if context.window:
                context.window.cursor_set('DEFAULT')
            _pack_shown.pop(sh.sid, None)
        for n in notes:
            print("[PPD Pack]", n)
        self.report({'INFO'}, f"{sh.label}: " + "; ".join(notes))
        return {'FINISHED'}


def core_watch_folder():
    try:
        return hooks.call("livelink.folder", default="")
    except OSError:
        return ""


def watch_received(path):
    return watch.received(path)


class PPD_OT_adv_release(bpy.types.Operator):
    """Done with the PSD: the others may open it"""
    bl_idname = "ppd.adv_release"
    bl_label = "Release"

    index: IntProperty(default=-1, options={'HIDDEN'})

    def execute(self, context):
        sh = _sheet(context, self.index)
        if sh is not None:
            project.release(sh)
        return {'FINISHED'}


# ------------------------------------------------------------------ working file <-> master
def _names(layout, title, names, icon='DOT', alert=False, most=8):
    if not names:
        return
    col = layout.column(align=True)
    col.alert = alert
    col.label(text=title, icon=icon)
    for n in names[:most]:
        col.label(text="    " + n)
    if len(names) > most:
        col.label(text=f"    ... and {len(names) - most} more")


class PPD_OT_adv_send_back(bpy.types.Operator):
    """Send every set-up piece of this working file (mesh, weights, shading, sheet) to the master: it Receives it there. The rig never goes back"""
    bl_idname = "ppd.adv_send_back"
    bl_label = "Send Back to Master"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _need(cls, project.role() == 'WORK' and bool(transfer.pieces_here()),
                     "A working file with set-up pieces")

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        loose = [o.name for o in transfer.no_sheet()]
        try:
            n = transfer.send_back()
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        if loose:
            self.report({'WARNING'}, "On no sheet yet (sent, without textures): "
                        + ", ".join(loose))
        self.report({'INFO'}, f"{n} pieces sent - Receive them in the master")
        return {'FINISHED'}


class PPD_OT_adv_receive(bpy.types.Operator):
    """Take what the working file sent back: new mesh, weights and shading for its pieces (the rig and parenting stay), new pieces added and rigged when their weights fit"""
    bl_idname = "ppd.adv_receive"
    bl_label = "Receive"
    bl_options = {'REGISTER', 'UNDO'}

    work: StringProperty()
    weights: EnumProperty(
        name="Weights", default='WORK',
        items=(('WORK', "Working File's", "The weights painted in the working file win"),
               ('MASTER', "Master's", "The weights painted here since win: the working "
                                      "file's are dropped for these pieces")))

    @classmethod
    def poll(cls, context):
        return project.role() == 'MASTER'

    def invoke(self, context, event):
        self._clash = transfer.receive_conflicts(self.work)
        if not self._clash:
            return self.execute(context)
        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context):
        layout = self.layout
        _names(layout, "Weights changed on both sides since the working file got them:",
               getattr(self, "_clash", []), icon='ERROR', alert=True)
        layout.prop(self, "weights", expand=True)

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        try:
            lines = transfer.receive(self.work, self.weights)
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        for ln in lines[1:]:
            self.report({'WARNING'}, ln)
        self.report({'INFO'}, lines[0])
        return {'FINISHED'}


def _placeholders(context):
    return [o for o in context.selected_objects if o.type == 'MESH' and o.library is None
            and o.ppd.is_setup and not o.ppd.work_file]


class PPD_OT_adv_send_new(bpy.types.Operator):
    """Send the selected placeholders to a working file (made when there is none). Each one's Source Mesh goes to 00.HighMesh, is linked there, and leaves the master"""
    bl_idname = "ppd.adv_send_new"
    bl_label = "Send to Working File"
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(name="Working File", description="Its name in 01.Bake")
    open_file: BoolProperty(name="Open it", default=True)

    @classmethod
    def poll(cls, context):
        return _need(cls, project.role() == 'MASTER' and bool(_placeholders(context)),
                     "In the master: select set-up placeholders not in a working file yet")

    def invoke(self, context, event):
        objs = _placeholders(context)
        a = context.active_object
        if not self.name:
            self.name = (a if a in objs else objs[0]).name
        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "name")
        rel = transfer.work_rel(self.name or "Work")
        exists = os.path.isfile(idn.project_abs(rel))
        layout.label(text=f"{rel}: " + ("there already - it gets these pieces" if exists
                                        else "a new working file"),
                     icon='FILE_BLEND')
        objs = _placeholders(context)
        _names(layout, "Pieces:", [o.name for o in objs], icon='MESH_DATA')
        highs = sorted({o.ppd.original.name for o in objs if o.ppd.original is not None})
        _names(layout, "To 00.HighMesh, then gone from the master:", highs, icon='TRASH')
        none = [o.name for o in objs if o.ppd.original is None]
        _names(layout, "No Source Mesh (pick it there):", none, icon='ERROR', alert=True)
        layout.prop(self, "open_file")

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        if not self.name.strip():
            self.report({'ERROR'}, "Name the working file")
            return {'CANCELLED'}
        objs = _placeholders(context)
        if transfer.unsaved_rig(objs):
            bpy.ops.wm.save_mainfile()
        if context.window is not None:
            context.window.cursor_set('WAIT')
        try:
            _rel, lines = transfer.send_new(objs, self.name, self.open_file)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        for ln in lines[1:]:
            self.report({'INFO'}, ln)
        self.report({'INFO'}, lines[0])
        return {'FINISHED'}


class PPD_OT_adv_send_out(bpy.types.Operator):
    """Send the master's mesh and weights of the selected pieces to their working files and open them. Rigged pieces: the master is saved first, the working file links the rig from it"""
    bl_idname = "ppd.adv_send_out"
    bl_label = "Send Out"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _need(cls, project.role() == 'MASTER' and any(
            o.type == 'MESH' and o.ppd.work_file for o in context.selected_objects),
            "In the master: select pieces")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context):
        layout = self.layout
        objs = [o for o in context.selected_objects if o.type == 'MESH' and o.ppd.work_file]
        files = sorted({os.path.basename(o.ppd.work_file) for o in objs})
        _names(layout, "Sent to " + ", ".join(files) + ":", [o.name for o in objs],
               icon='EXPORT')
        layout.label(text="There they replace the working file's mesh (it asks first)",
                     icon='INFO')
        if transfer.unsaved_rig(objs):
            layout.label(text="The master is saved first: the rig is linked from it",
                         icon='FILE_TICK')

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        objs = [o for o in context.selected_objects if o.type == 'MESH']
        if transfer.unsaved_rig(objs):
            bpy.ops.wm.save_mainfile()
        try:
            files = transfer.send_out(objs)
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        self.report({'INFO'}, "Sent to " + ", ".join(files))
        return {'FINISHED'}


class PPD_OT_adv_receive_master(bpy.types.Operator):
    """Take what the master sent: its mesh replaces the working file's (the old one is kept in 'old version'), new pieces arrive, the rig is linked from the master"""
    bl_idname = "ppd.adv_receive_master"
    bl_label = "Receive from Master"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return project.role() == 'WORK'

    def invoke(self, context, event):
        if transfer.out_waiting() is None:
            self.report({'INFO'}, "Nothing new from the master")
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=440,
                                                          confirm_text="Overwrite")

    def draw(self, context):
        layout = self.layout
        s = transfer.out_summary()
        layout.label(text=f"From the master, sent by {s['by']}", icon='IMPORT')
        _names(layout, "Overwritten by the master's version:", s["replace"], icon='FILE_REFRESH')
        _names(layout, "Changed here since the last Send Back - those changes are lost "
                       "(kept in 'old version'):", s["changed"], icon='ERROR', alert=True)
        _names(layout, "New pieces:", s["new"], icon='ADD')
        _names(layout, "Rig, linked from the master (not editable here):", s["rigs"],
               icon='ARMATURE_DATA')

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        try:
            lines = transfer.receive_from_master()
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        self.report({'INFO'}, "; ".join(lines))
        return {'FINISHED'}


class PPD_OT_adv_reload_rig(bpy.types.Operator):
    """Read the master's rig again, as it is saved now"""
    bl_idname = "ppd.adv_reload_rig"
    bl_label = "Reload Rig"

    @classmethod
    def poll(cls, context):
        return project.role() == 'WORK'

    def execute(self, context):
        n = transfer.reload_rigs()
        self.report({'INFO'}, f"{n} rig(s) reloaded" if n else "No rig linked from the master")
        return {'FINISHED'}


class PPD_OT_adv_open_work(bpy.types.Operator):
    """Open the active piece's working file in a new Blender"""
    bl_idname = "ppd.adv_open_work"
    bl_label = "Open Working File"

    work: StringProperty()

    @classmethod
    def poll(cls, context):
        return idn.in_project()

    def execute(self, context):
        rel = self.work
        if not rel:
            o = context.active_object
            rel = o.ppd.work_file if o is not None else ""
        path = idn.project_abs(rel)
        if not os.path.isfile(path):
            self.report({'ERROR'}, f"No working file {rel}")
            return {'CANCELLED'}
        subprocess.Popen([bpy.app.binary_path, path])
        return {'FINISHED'}


def _make_active(context, o):
    for x in context.selected_objects:
        x.select_set(False)
    if o.name in context.view_layer.objects:
        o.select_set(True)
        context.view_layer.objects.active = o


class PPD_OT_adv_externalize(bpy.types.Operator):
    """Offload the active high-poly source to 00.HighMesh/<name>.blend and link it back: this file gets light, a bake appends it for as long as it runs. Bring Back makes it local again"""
    bl_idname = "ppd.adv_externalize"
    bl_label = "Offload High-Poly"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        o = context.active_object
        return _need(cls, project.role() in ('WORK', 'MASTER') and o is not None
                     and o.type == 'MESH' and o.library is None and not o.ppd.is_setup,
                     "In a project file: make a local high-poly source active")

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        try:
            lib, o = project.externalize(context.active_object)
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        _make_active(context, o)
        self.report({'INFO'}, f"Offloaded: linked from {project.rel_to_project(lib)}")
        return {'FINISHED'}


class PPD_OT_adv_bring_back(bpy.types.Operator):
    """Bring the active high-poly source back from 00.HighMesh as a local object, to edit or sculpt it here. Offload sends the edits back to 00.HighMesh"""
    bl_idname = "ppd.adv_bring_back"
    bl_label = "Bring Back High-Poly"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        o = context.active_object
        return _need(cls, project.role() in ('WORK', 'MASTER') and o is not None
                     and o.type == 'MESH' and bool(project.high_lib(o)),
                     "Make a high-poly source linked from 00.HighMesh active")

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        try:
            o = project.bring_back(context.active_object)
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        _make_active(context, o)
        self.report({'INFO'}, f"{o.name} is local again")
        return {'FINISHED'}


# ------------------------------------------------------------------ export, checks
class PPD_OT_adv_export(bpy.types.Operator):
    """Pack the master for the customer: a copy of it in the export folder, every texture with a clean name, packed into the .blend or in Textures/ beside it (relative paths). The master is not changed"""
    bl_idname = "ppd.adv_export"
    bl_label = "Export"

    size: EnumProperty(name="Textures", items=(('0', "As they are (8K)", ""),
                                               ('4096', "4K", "Scaled down: a lighter file")))

    @classmethod
    def poll(cls, context):
        return _need(cls, project.role() == 'MASTER' and bool(export.destination()),
                     "In the master, with an export folder")

    def execute(self, context):
        if context.window is not None:
            context.window.cursor_set('WAIT')
        try:
            pack = idn.scene_data().export_pack
            blend, lines = export.export(export.destination(), int(self.size), pack)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        missing = [ln for ln in lines if ln.startswith("MISSING")]
        for ln in missing:
            self.report({'WARNING'}, ln)
        size = os.path.getsize(blend) / 1e6 if os.path.isfile(blend) else 0
        self.report({'INFO'}, f"Exported {blend} ({len(lines) - len(missing)} textures"
                              f"{', packed' if pack else ''}, {size:.0f} MB)")
        return {'FINISHED'}


def path_problems():
    """Absolute or missing paths of this file's images and libraries."""
    out = []
    for kind, coll in (("Image", bpy.data.images), ("Library", bpy.data.libraries)):
        for i in coll:
            fp = getattr(i, "filepath", "")
            if not fp or (kind == "Image" and (i.source not in {'FILE', 'SEQUENCE', 'TILED'}
                                               or i.packed_file or i.library)):
                continue
            if kind == "Library" and fp.startswith(bpy.utils.resource_path('LOCAL')):
                continue            # Blender's own essentials (node assets): every install has them
            if not fp.startswith("//"):
                out.append(f"{kind} {i.name}: not relative ({fp})")
            elif not os.path.exists(bpy.path.abspath(fp)):
                out.append(f"{kind} {i.name}: missing ({fp})")
    return out


class PPD_OT_adv_check(bpy.types.Operator):
    """List every image and library path of this file that is absolute or missing: in a project all must be relative"""
    bl_idname = "ppd.adv_check"
    bl_label = "Check Paths"

    def execute(self, context):
        probs = path_problems()
        for p in probs:
            self.report({'WARNING'}, p)
        self.report({'INFO'} if not probs else {'WARNING'},
                    "All paths relative and found" if not probs else f"{len(probs)} problems")
        return {'FINISHED'}


CLASSES = (PPD_OT_adv_new_project, PPD_OT_adv_set_export, PPD_OT_adv_new_sheet,
           PPD_OT_adv_assign, PPD_OT_adv_unassign, PPD_OT_adv_scan, PPD_OT_adv_relink_psd,
           PPD_OT_adv_relink_folder, PPD_OT_adv_unpack_file, PPD_OT_adv_unpack_sheet,
           PPD_OT_adv_open_psd, PPD_OT_adv_pack, PPD_OT_adv_release, PPD_OT_adv_send_back, PPD_OT_adv_receive,
           PPD_OT_adv_send_new, PPD_OT_adv_send_out, PPD_OT_adv_receive_master,
           PPD_OT_adv_reload_rig, PPD_OT_adv_open_work,
           PPD_OT_adv_externalize, PPD_OT_adv_bring_back, PPD_OT_adv_export, PPD_OT_adv_check)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
