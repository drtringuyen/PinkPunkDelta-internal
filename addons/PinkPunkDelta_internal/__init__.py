bl_info = {
    "name": "PinkPunkDelta_internal",
    "version": (0, 0, 1),
    "blender": (5, 3, 0),
    "category": "Object",
    "location": "3D View > Sidebar > PPD",
    "description": "Setup, bake and Procreate live link for the Pink Punk Delta production",
    "author": "",
    "license": "GPL-3.0-or-later",
    "doc_url": "",
    "tracker_url": "",
}

SIDEBAR_TAB = "PPD"         # the sidebar tab before any rename (sidebar_tab.py)


def register():
    from . import properties, infos, panels, identity, links, saving, module_manager
    properties.register()
    identity.register()
    links.register()
    saving.register()
    infos.register()
    panels.register()
    module_manager.load_all()
    from . import sidebar_tab
    sidebar_tab.register()          # Tab name field, up / down, the saved tab order


def unregister():
    from . import properties, infos, panels, identity, links, saving, module_manager
    from . import sidebar_tab
    sidebar_tab.unregister()
    module_manager.unload_all()
    panels.unregister()
    infos.unregister()
    saving.unregister()
    links.unregister()
    identity.unregister()
    properties.unregister()
