"""Info panel operators: Build popup, Reload, Debug toggle, Console toggle, Clear console."""
import bpy
import os
import json


def _read_build_info():
    build_file = os.path.join(os.path.dirname(__file__), "build_info.json")
    if os.path.exists(build_file):
        try:
            with open(build_file, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return None


class PINKPUNKDELTA_INTERNAL_OT_Build(bpy.types.Operator):
    """Show addon info and last build time"""
    bl_idname = "pinkpunkdelta_internal.build"
    bl_label = "Build"

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=300)

    def draw(self, context):
        layout = self.layout
        layout.label(text="PinkPunkDelta_internal", icon='INFO')
        layout.separator()
        layout.label(text="Setup, bake and Procreate live link for the Pink Punk Delta production")
        layout.separator()
        layout.label(text="Version: 0.0.1")
        layout.label(text="Author: ")
        layout.separator()
        build = _read_build_info()
        if build:
            layout.label(text="Last built: " + build.get("time", "Unknown"), icon='TIME')
        else:
            layout.label(text="Not built yet - run install.py first", icon='ERROR')

    def execute(self, context):
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_Reload(bpy.types.Operator):
    """Reload addon in Blender (disable -> purge modules -> enable).
    Use when you want to apply in-place changes without running install.py."""
    bl_idname = "pinkpunkdelta_internal.reload"
    bl_label = "Reload Addon"

    def execute(self, context):
        import sys
        addon = "PinkPunkDelta_internal"
        bpy.ops.preferences.addon_disable(module=addon)
        mods = [k for k in sys.modules if k == addon or k.startswith(addon + ".")]
        for m in mods:
            del sys.modules[m]
        bpy.ops.preferences.addon_enable(module=addon)
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_ToggleDebug(bpy.types.Operator):
    """Toggle debug mode - show/hide extra-info-label"""
    bl_idname = "pinkpunkdelta_internal.toggle_debug"
    bl_label = "Debug"

    def execute(self, context):
        props = context.scene.pinkpunkdelta_internal_props
        props.debug_mode = not props.debug_mode
        self.report({'INFO'}, "Debug: " + ("ON" if props.debug_mode else "OFF"))
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_ToggleConsole(bpy.types.Operator):
    """Toggle Blender system console"""
    bl_idname = "pinkpunkdelta_internal.toggle_console"
    bl_label = "Console"

    def execute(self, context):
        import sys
        if sys.platform == "win32":
            try:
                bpy.ops.wm.console_toggle()
            except AttributeError:
                import subprocess
                subprocess.Popen(
                    'start cmd',
                    shell=True,
                    creationflags=subprocess.DETACHED_PROCESS
                )
        else:
            self.report({'INFO'}, "Use Window > Toggle System Console")
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_ClearConsole(bpy.types.Operator):
    """Clear the system console output"""
    bl_idname = "pinkpunkdelta_internal.clear_console"
    bl_label = "Clear"

    def execute(self, context):
        import sys
        os.system("cls" if sys.platform == "win32" else "clear")
        return {'FINISHED'}



class PINKPUNKDELTA_INTERNAL_OT_ToggleSetup(bpy.types.Operator):
    """Toggle Setup module on/off"""
    bl_idname = "pinkpunkdelta_internal.toggle_setup"
    bl_label = "Setup"

    def execute(self, context):
        from . import module_manager
        module_manager.toggle("setup")
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_ToggleBakenlink(bpy.types.Operator):
    """Toggle Bakenlink module on/off"""
    bl_idname = "pinkpunkdelta_internal.toggle_bakenlink"
    bl_label = "Bakenlink"

    def execute(self, context):
        from . import module_manager
        module_manager.toggle("bakenlink")
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_ToggleLivelink(bpy.types.Operator):
    """Toggle Livelink module on/off"""
    bl_idname = "pinkpunkdelta_internal.toggle_livelink"
    bl_label = "Livelink"

    def execute(self, context):
        from . import module_manager
        module_manager.toggle("livelink")
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_ToggleParts(bpy.types.Operator):
    """Toggle Parts module on/off"""
    bl_idname = "pinkpunkdelta_internal.toggle_parts"
    bl_label = "Parts"

    def execute(self, context):
        from . import module_manager
        module_manager.toggle("parts")
        return {'FINISHED'}

class PINKPUNKDELTA_INTERNAL_OT_ToggleUnpacking(bpy.types.Operator):
    """Toggle Unpacking module on/off"""
    bl_idname = "pinkpunkdelta_internal.toggle_unpacking"
    bl_label = "Unpacking"

    def execute(self, context):
        from . import module_manager
        module_manager.toggle("unpacking")
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_ToggleQol(bpy.types.Operator):
    """Toggle Quality of Life module on/off"""
    bl_idname = "pinkpunkdelta_internal.toggle_qol"
    bl_label = "Qol"

    def execute(self, context):
        from . import module_manager
        module_manager.toggle("qol")
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_TogglePalette(bpy.types.Operator):
    """Toggle Palette module on/off"""
    bl_idname = "pinkpunkdelta_internal.toggle_palette"
    bl_label = "Palette"

    def execute(self, context):
        from . import module_manager
        module_manager.toggle("palette")
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_ToggleAdvanceSetup(bpy.types.Operator):
    """Toggle Advance Setup module on/off"""
    bl_idname = "pinkpunkdelta_internal.toggle_advance_setup"
    bl_label = "Advance Setup"

    def execute(self, context):
        from . import module_manager
        module_manager.toggle("advance_setup")
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_ToggleLineart(bpy.types.Operator):
    """Toggle Lineart module on/off"""
    bl_idname = "pinkpunkdelta_internal.toggle_lineart"
    bl_label = "Lineart"

    def execute(self, context):
        from . import module_manager
        module_manager.toggle("lineart")
        return {'FINISHED'}


class PINKPUNKDELTA_INTERNAL_OT_ToggleStylization(bpy.types.Operator):
    """Toggle Stylization module on/off"""
    bl_idname = "pinkpunkdelta_internal.toggle_stylization"
    bl_label = "Stylization"

    def execute(self, context):
        from . import module_manager
        module_manager.toggle("stylization")
        return {'FINISHED'}


def register():
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ToggleAdvanceSetup)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_Build)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_Reload)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ToggleDebug)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ToggleConsole)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ClearConsole)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ToggleSetup)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ToggleBakenlink)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ToggleLivelink)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ToggleParts)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ToggleUnpacking)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ToggleQol)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_TogglePalette)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ToggleLineart)
    bpy.utils.register_class(PINKPUNKDELTA_INTERNAL_OT_ToggleStylization)


def unregister():
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ToggleStylization)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ToggleLineart)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_TogglePalette)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ToggleQol)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ToggleUnpacking)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ToggleParts)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ToggleLivelink)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ToggleBakenlink)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ToggleSetup)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ClearConsole)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ToggleConsole)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ToggleDebug)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_Reload)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_Build)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_OT_ToggleAdvanceSetup)
