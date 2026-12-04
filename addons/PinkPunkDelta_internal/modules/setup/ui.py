import os

import bpy

from ... import identity as idn
from ... import links
from . import gizmo


class PINKPUNKDELTA_INTERNAL_PT_Setup(bpy.types.Panel):
    bl_label = "1.1 Setup Object"
    bl_idname = "PINKPUNKDELTA_INTERNAL_PT_setup"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PPD"
    bl_parent_id = "PINKPUNKDELTA_INTERNAL_PT_color"
    bl_order = 0

    def draw(self, context):
        layout = self.layout
        objs = sorted(idn.objects(), key=lambda o: o.name)
        # [file name (n objects)][170 cm figure]
        r = layout.row(align=True)
        if not bpy.data.filepath:
            r.alert = True
            r.label(text="Save the .blend: the textures go beside it", icon='ERROR')
        else:
            n = len(objs)
            r.label(text=f"{idn.file_stem()}  ({n} object{'' if n == 1 else 's'})",
                    icon='FILE_BLEND')
        r.alert = False
        r.operator("ppd.gizmo", text="", icon='OUTLINER_OB_ARMATURE', depress=gizmo.is_on())
        if gizmo.is_on():
            layout.row(align=True).prop(context.scene.ppd, "gizmo_offset", text="")
        if links.locked():
            box = layout.box()
            box.alert = True
            col = box.column(align=True)
            col.label(text="Shares its textures with", icon='ERROR')
            col.label(text="    " + os.path.basename(links.home()))
            col.label(text="Bake, LiveLink and renames wait until it is forked")
            box.operator("ppd.fork_save", icon='UNLINKED')
        elif links.legacy():
            box = layout.box()
            box.alert = True
            col = box.column(align=True)
            col.label(text=f"Old names: they start with '{idn.scene_data().central}'",
                      icon='ERROR')
            col.label(text="Check All Links takes it off (textures are copied)")

        if objs:                        # the set-up objects (their count is beside the file)
            col = layout.box().column(align=True)
            for o in objs:
                row = col.row(align=True)
                row.operator("ppd.select", text="", icon='RESTRICT_SELECT_OFF',
                             depress=o == context.active_object).name = o.name
                row.prop(o, "name", text="")
                row.operator("ppd.setup_remove", text="", icon='X').name = o.name
        row = layout.row(align=True)
        row.operator("ppd.setup_current", icon='CHECKMARK')
        row.operator("ppd.check_links", icon='LINKED')
        for m in links.messages[:8]:
            r = layout.row()
            r.alert = True
            r.label(text=m, icon='DOT')


def register():
    from ... import sidebar_tab        # in the tab the user named
    sidebar_tab.register_panel(PINKPUNKDELTA_INTERNAL_PT_Setup)


def unregister():
    bpy.utils.unregister_class(PINKPUNKDELTA_INTERNAL_PT_Setup)
