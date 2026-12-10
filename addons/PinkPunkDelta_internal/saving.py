"""Save As and Save Copy ask whether the new .blend gets a new set of textures:
- Use This File's Textures: same keys, nothing copied; it paints into this file's textures
  where they are (from another folder it remembers that folder, links.share).
- Duplicate New Texture Set: new keys and its own copies of every texture and PSD, so it
  never paints into the original's files (links.fork).
Cancel saves nothing.

Ctrl+Shift+S and File > Save As / Save Copy run PPD_OT_save_as. Without set-up objects it is
Blender's own Save As. A .blend that got a new name some other way is locked (links.locked)
and 01.Setup offers Fork Textures for it."""
import os

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty

from . import identity as idn
from . import links


def _gb(n):
    return f"{n / 1e9:.1f} GB" if n >= 1e8 else f"{n / 1e6:.0f} MB"


def _blend(path):
    path = bpy.path.abspath(path)
    return path if path.lower().endswith(".blend") else path + ".blend"


class PPD_OT_save_as(bpy.types.Operator):
    """Save the .blend under a new name. Asks whether the new file keeps painting into this file's textures or gets its own copies"""
    bl_idname = "ppd.save_as"
    bl_label = "Save As"

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_blender: BoolProperty(default=True, options={'HIDDEN'})
    filter_folder: BoolProperty(default=True, options={'HIDDEN'})
    check_existing: BoolProperty(default=True, options={'HIDDEN'})
    copy: BoolProperty(name="Save Copy", options={'HIDDEN', 'SKIP_SAVE'},
                       description="Save a copy: this session stays the original")
    # what the File menu sets on Blender's own operator
    show_save_modified_images_dialog: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, props):
        if props and props.copy:
            return ("Save a copy of the .blend. Asks whether the copy paints into this file's "
                    "textures or gets its own; this file stays as it is")
        return cls.__doc__

    def invoke(self, context, event):
        if not idn.objects() or not bpy.data.filepath or idn.in_project():
            # a project's textures belong to its sheets, not to the .blend: nothing to fork
            return bpy.ops.wm.save_as_mainfile(
                'INVOKE_DEFAULT', copy=self.copy,
                show_save_modified_images_dialog=self.show_save_modified_images_dialog)
        self.filepath = bpy.data.filepath
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if not self.filepath:
            return {'CANCELLED'}
        path = _blend(self.filepath)
        if not idn.objects() or not bpy.data.filepath or idn.in_project():
            return bpy.ops.wm.save_as_mainfile(filepath=path, copy=self.copy,
                                               relative_remap=True)
        if links.same(path, bpy.data.filepath):
            return bpy.ops.wm.save_mainfile()
        bpy.ops.ppd.fork_save('INVOKE_DEFAULT', filepath=path, copy=self.copy)
        return {'FINISHED'}


class PPD_OT_fork_save(bpy.types.Operator):
    """Give every set-up object a new key and its own copies of its textures and PSDs, then save. Nothing of the other .blend is touched"""
    bl_idname = "ppd.fork_save"
    bl_label = "Fork Textures"
    bl_options = {'UNDO'}

    filepath: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})   # empty: fork this .blend
    copy: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})
    # Save As / Save Copy only (Fork Textures in place always duplicates); remembers the last
    textures: EnumProperty(name="Textures", items=[
        ('SHARE', "Use This File's Textures",
         "Nothing is copied: the new .blend paints into this file's textures and PSDs. "
         "Paint in one of the two at a time"),
        ('NEW', "Duplicate New Texture Set",
         "Copy every texture and PSD under new keys: the new .blend paints into its own "
         "files only")], default='NEW')

    @classmethod
    def poll(cls, context):
        if not bpy.data.filepath or not idn.objects():
            cls.poll_message_set("No set-up objects in a saved .blend")
            return False
        return True

    def _target(self):
        return _blend(self.filepath) if self.filepath else bpy.data.filepath

    def _choice(self):
        """Save As / Save Copy into another .blend from an unlocked one: the user chooses."""
        return bool(self.filepath) and not links.locked()

    def invoke(self, context, event):
        plan, _keys = links.fork_plan(self._target())
        self._count = len(plan)
        self._size = links.plan_size(plan)
        title = "Save Copy" if self.copy else "Save As" if self.filepath else "Fork Textures"
        if self._choice():
            return context.window_manager.invoke_props_dialog(
                self, width=480, title=f"{title}: a new set of textures too?",
                confirm_text=title)
        return context.window_manager.invoke_props_dialog(
            self, width=460, title=f"{title} forks the textures",
            confirm_text="Fork & Save")

    def _draw_choice(self, context):
        layout = self.layout
        target = self._target()
        n = len(idn.objects())
        layout.label(text=f"{n} painted object{'' if n == 1 else 's'} in this file. "
                          "Should the new file get its own textures?", icon='QUESTION')
        layout.separator()

        share = layout.box().column(align=True)
        share.prop_enum(self, "textures", 'SHARE', icon='LINKED')
        share.label(text="Nothing is copied. Both .blends paint into the same textures:",
                    icon='BLANK1')
        share.label(text="paint in one of them at a time.", icon='BLANK1')

        new = layout.box().column(align=True)
        new.prop_enum(self, "textures", 'NEW', icon='DUPLICATE')
        new.label(text=f"{getattr(self, '_count', 0)} files, about "
                       f"{_gb(getattr(self, '_size', 0))}, copied to", icon='BLANK1')
        new.label(text="    " + idn.tex_dir(target), icon='BLANK1')
        new.label(text="Its iPad canvases are new - Send to iPad again from it.", icon='BLANK1')

        layout.separator()
        if self.copy:
            layout.label(text="This session stays the original.", icon='INFO')
        layout.label(text="Cancel saves nothing.", icon='CANCEL')

    def draw(self, context):
        if self._choice():
            self._draw_choice(context)
            return
        col = self.layout.column(align=True)
        target = self._target()
        n = len(idn.objects())
        col.label(text=f"{n} object{'' if n == 1 else 's'}: {getattr(self, '_count', 0)} "
                       f"files, about {_gb(getattr(self, '_size', 0))}, copied to", icon='COPYDOWN')
        col.label(text="    " + idn.tex_dir(target))
        col.separator()
        col.label(text=f"{os.path.basename(target)} gets new keys: it paints into its own "
                       "files only.", icon='UNLINKED')
        col.label(text="Its iPad canvases are new - Send to iPad again from it.", icon='BLANK1')
        if self.copy:
            col.label(text="This session stays the original.", icon='INFO')
        elif self.filepath:
            col.label(text=f"{os.path.basename(bpy.data.filepath)} and its textures stay as "
                           "they are.", icon='INFO')
        col.separator()
        col.label(text="Cancel saves nothing.", icon='CANCEL')

    def _save_shared(self, target):
        """Same keys, same texture files: only the .blend is new."""
        with links.paused():
            try:
                undo = links.share(target)
            except OSError as e:
                self.report({'ERROR'}, f"Not saved, the textures folder cannot be written: {e}")
                return {'CANCELLED'}
            try:
                bpy.ops.wm.save_as_mainfile(filepath=target, copy=self.copy,
                                            relative_remap=True)
            except RuntimeError as e:
                links.unshare(undo, failed=True)
                self.report({'ERROR'}, f"Not saved: {e}")
                return {'CANCELLED'}
            if self.copy:
                links.unshare(undo)
        self.report({'INFO'}, f"Saved {os.path.basename(target)}: it paints into the same "
                              "textures as this one")
        return {'FINISHED'}

    def execute(self, context):
        target = self._target()
        in_place = links.same(target, bpy.data.filepath)
        if self._choice() and not in_place and self.textures == 'SHARE':
            return self._save_shared(target)
        if context.window is not None:
            context.window.cursor_set('WAIT')
        with links.paused():
            plan, keys = links.fork_plan(target)
            try:
                undo = links.fork(target, plan, keys)
            except Exception as e:
                self.report({'ERROR'}, f"Nothing saved, a copy failed: {e}")
                return {'CANCELLED'}
            try:
                if in_place:
                    bpy.ops.wm.save_mainfile()
                else:
                    bpy.ops.wm.save_as_mainfile(filepath=target, copy=self.copy,
                                                relative_remap=True)
            except RuntimeError as e:
                links.unfork(undo)
                for *_x, dst in plan:
                    try:
                        os.remove(dst)
                    except OSError:
                        pass
                self.report({'ERROR'}, f"Not saved: {e}")
                return {'CANCELLED'}
            if self.copy:
                links.unfork(undo)
        self.report({'INFO'}, f"Saved {os.path.basename(target)} with its own "
                              f"{len(plan)} texture files")
        return {'FINISHED'}


# ------------------------------------------------------------------ File menu, Ctrl+Shift+S
class _Layout:
    """The File menu's layout, with Save As / Save Copy pointing at ppd.save_as."""
    def __init__(self, layout):
        object.__setattr__(self, "_l", layout)

    def __getattr__(self, name):
        return getattr(self._l, name)

    def __setattr__(self, name, value):
        setattr(self._l, name, value)

    def operator(self, idname, **kw):
        if idname == "wm.save_as_mainfile":
            idname = "ppd.save_as"
        return self._l.operator(idname, **kw)


class _Menu:
    def __init__(self, menu):
        self.layout = _Layout(menu.layout)


_patched = []       # (draw list, index, Blender's draw)


def _patch_menu():
    menu = bpy.types.TOPBAR_MT_file
    funcs = menu._dyn_ui_initialize()
    for i, f in enumerate(funcs):
        if getattr(f, "__qualname__", "") == "TOPBAR_MT_file.draw":
            def draw(self, context, _orig=f):
                _orig(_Menu(self), context)
            draw._ppd = True
            funcs[i] = draw
            _patched.append((funcs, i, f))
            return


def _unpatch_menu():
    while _patched:
        funcs, i, f = _patched.pop()
        if i < len(funcs) and getattr(funcs[i], "_ppd", False):
            funcs[i] = f


_keymaps = []


def register():
    bpy.utils.register_class(PPD_OT_save_as)
    bpy.utils.register_class(PPD_OT_fork_save)
    if idn.CUSTOMER:            # Blender's own Save As: the delivery has no keys to fork
        return
    try:
        _patch_menu()
    except Exception:
        import traceback
        traceback.print_exc()
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is not None:
        km = kc.keymaps.new(name="Window", space_type='EMPTY')
        kmi = km.keymap_items.new(PPD_OT_save_as.bl_idname, 'S', 'PRESS', ctrl=True, shift=True)
        _keymaps.append((km, kmi))


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    _keymaps.clear()
    _unpatch_menu()
    bpy.utils.unregister_class(PPD_OT_fork_save)
    bpy.utils.unregister_class(PPD_OT_save_as)
