import os
import subprocess
import sys

import bpy
from bpy.props import EnumProperty, PointerProperty, StringProperty

from ... import identity as idn
from . import style


class PPD_Style(bpy.types.PropertyGroup):
    psd: StringProperty(name="PSD", subtype='FILE_PATH',
                        description="The Photoshop PSD with the stylized painting")
    group: StringProperty(name="Group", default="WATERCOLOR",
                          description="The layer group (or layer) of the PSD that becomes the "
                                      "ALB, merged as Photoshop shows it")


def _psd(obj):
    p = obj.ppd_style.psd
    return os.path.normpath(bpy.path.abspath(p)) if p else ""


class _Obj:
    object_name: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def target(self, context):
        o = bpy.data.objects.get(self.object_name) if self.object_name else None
        return o if o is not None and o.ppd.is_setup else idn.active(context)


class PPD_OT_stylize_alb(_Obj, bpy.types.Operator):
    """Merge the PSD's group into a new ALB. The ALB from before is kept in
    textures/_original_ALB (stylizing again starts from that same original)"""
    bl_idname = "ppd.stylize_alb"
    bl_label = "Stylize ALB"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if not bpy.data.filepath:
            cls.poll_message_set("Save the .blend first")
            return False
        o = idn.active(context)
        if o is None:
            cls.poll_message_set("Select a set-up object")
            return False
        if not style.current_alb(o):
            cls.poll_message_set("Bake ALB first")
            return False
        if not os.path.isfile(_psd(o)):
            cls.poll_message_set("Pick the PSD")
            return False
        return True

    def execute(self, context):
        o = self.target(context)
        wm = context.window_manager
        wm.progress_begin(0, 100)
        try:
            secs = style.stylize(o, _psd(o), o.ppd_style.group.strip(),
                                 lambda f: wm.progress_update(int(f * 90)))
        except (RuntimeError, ValueError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        finally:
            wm.progress_end()
        self.report({'INFO'}, f"{o.name}: ALB stylized from \"{o.ppd_style.group}\" "
                              f"({secs:.0f} s). Original kept in {style.ORIG_DIR}")
        return {'FINISHED'}


class PPD_OT_restore_alb(_Obj, bpy.types.Operator):
    """Put the kept original ALB back (the stylized one goes to textures/_previous)"""
    bl_idname = "ppd.restore_alb"
    bl_label = "Restore Original"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        o = idn.active(context)
        return o is not None and bool(style.find_original(o))

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        o = self.target(context)
        try:
            style.restore(o)
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{o.name}: original ALB back")
        return {'FINISHED'}


class PPD_OT_open_original(_Obj, bpy.types.Operator):
    """Show the kept original ALB in the file browser"""
    bl_idname = "ppd.open_original_alb"
    bl_label = "Show Original"

    @classmethod
    def poll(cls, context):
        o = idn.active(context)
        return o is not None and bool(style.find_original(o))

    def execute(self, context):
        path = style.find_original(self.target(context))
        if sys.platform == "win32":
            subprocess.Popen(f'explorer /select,"{path}"')
        else:
            bpy.ops.wm.path_open(filepath=os.path.dirname(path))
        return {'FINISHED'}


_names = {"key": None, "items": []}


def _group_items(self, context):
    o = idn.active(context)
    path = _psd(o) if o else ""
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        return [("", "(no PSD)", "")]
    if _names["key"] != key:
        try:
            names = style.psd_groups(path)
        except (ValueError, OSError) as e:
            names = []
            print(f"[PPD] {e}")
        _names["key"] = key
        _names["items"] = [(n, n, "") for n in dict.fromkeys(n for n in names if n)]
    return _names["items"] or [("", "(no layers)", "")]


class PPD_OT_pick_group(bpy.types.Operator):
    """Pick the group from the layers of the PSD"""
    bl_idname = "ppd.style_pick_group"
    bl_label = "Pick Group"
    bl_property = "name"
    bl_options = {'REGISTER', 'UNDO'}

    name: EnumProperty(items=_group_items)

    @classmethod
    def poll(cls, context):
        o = idn.active(context)
        return o is not None and os.path.isfile(_psd(o))

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if self.name:
            idn.active(context).ppd_style.group = self.name
        return {'FINISHED'}


CLASSES = (PPD_Style, PPD_OT_stylize_alb, PPD_OT_restore_alb, PPD_OT_open_original,
           PPD_OT_pick_group)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Object.ppd_style = PointerProperty(type=PPD_Style)


def unregister():
    del bpy.types.Object.ppd_style
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
