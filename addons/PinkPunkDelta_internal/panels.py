import bpy
import os
import json

from . import sidebar_tab


def _build_label():
    """Return 'dd/mm/yy HH:MM' from build_info.json, or 'Build' if not built yet."""
    build_file = os.path.join(os.path.dirname(__file__), "build_info.json")
    if os.path.exists(build_file):
        try:
            with open(build_file, "r") as f:
                data = json.load(f)
            t = data.get("time", "")
            if len(t) >= 16:
                yyyy, mm, dd = t[0:4], t[5:7], t[8:10]
                hhmm = t[11:16]
                return "{}/{}/{} {}".format(dd, mm, yyyy[2:], hhmm)
        except Exception:
            pass
    return "Build"


class PINKPUNKDELTA_INTERNAL_PT_Infos(bpy.types.Panel):
    """Infos panel - build time, debug, console"""
    bl_label = ""                       # drawn by draw_header
    bl_idname = "PINKPUNKDELTA_INTERNAL_PT_infos"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PPD"
    bl_order = 0
    bl_options = {'DEFAULT_CLOSED'}

    def draw_header(self, context):
        # the add-on name tells this Infos apart in a tab shared with other add-ons
        sidebar_tab.draw_header(self.layout, "Infos")

    def draw(self, context):
        layout = self.layout
        props = context.scene.pinkpunkdelta_internal_props

        # Single row: Build info popup + Reload + Debug toggle + Console + Clear
        row = layout.row(align=True)
        row.operator("pinkpunkdelta_internal.build", text=_build_label(), icon='RESTRICT_VIEW_ON')
        row.operator("pinkpunkdelta_internal.reload", text="", icon='FILE_REFRESH')
        sub = row.row(align=True)
        sub.active_default = props.debug_mode
        sub.operator("pinkpunkdelta_internal.toggle_debug", text="", icon='INFO')
        row.operator("pinkpunkdelta_internal.toggle_console", text="", icon='CONSOLE')
        row.operator("pinkpunkdelta_internal.clear_console", text="", icon='TRASH')

        if props.debug_mode:
            sidebar_tab.draw(layout)          # Tab name + up / down
            # Modules row — hidden unless debug mode is on
            from . import module_manager
            row = layout.row(align=True)
            row.label(text="Modules:", text_ctxt="extra-info-label")
            for m in module_manager.ALL_MODULES:
                sub = row.row(align=True)
                sub.active_default = module_manager.is_loaded(m["name"])
                sub.operator(m["op"], text=m["name"].capitalize(), icon=m["icon"])
            
            layout.label(text="Version: " + props.addon_version,
                         text_ctxt="extra-info-label")


class PINKPUNKDELTA_INTERNAL_PT_MainPanel(bpy.types.Panel):
    """Main panel - modules register subpanels here via bl_parent_id"""
    bl_label = "Pink Punk Delta"
    bl_idname = "PINKPUNKDELTA_INTERNAL_PT_main"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PPD"
    bl_order = 1

    def draw(self, context):
        pass


# Pink Punk Delta has two steps:
#   0. iPad LiveLink        (livelink module) connect the iPad once
#   1. Color & Texture      the active object, one sub-step per module:
#        1.1 Setup Object (setup)   1.2 Split Parts (parts)   1.3 Bake & Send (bakenlink)
#        1.4 Textures (bakenlink)   1.5 Receive from iPad (unpacking)
#   2. Line Art             (lineart module) a Grease Pencil LineArt object for a collection
# then Quality of Life (qol). A module switched off in Infos hides its sub-step.
COLOR_PANEL = "PINKPUNKDELTA_INTERNAL_PT_color"


class PINKPUNKDELTA_INTERNAL_PT_Color(bpy.types.Panel):
    """Step 1: everything done to the active object, as sub-steps"""
    bl_label = "1. Color & Texture"
    bl_idname = COLOR_PANEL
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PPD"
    bl_parent_id = "PINKPUNKDELTA_INTERNAL_PT_main"
    bl_order = 1

    def draw(self, context):
        o = context.active_object
        if o is not None and o.type == 'MESH' and o.ppd.is_setup:
            self.layout.label(text=o.name, icon='MESH_DATA')
        else:
            self.layout.label(text="Pick or set up an object in 1.1", icon='INFO')


def register():
    for c in (PINKPUNKDELTA_INTERNAL_PT_Infos, PINKPUNKDELTA_INTERNAL_PT_MainPanel,
              PINKPUNKDELTA_INTERNAL_PT_Color):
        sidebar_tab.register_panel(c)     # in the tab the user named


def unregister():
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_PT_Color)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_PT_MainPanel)
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_PT_Infos)
