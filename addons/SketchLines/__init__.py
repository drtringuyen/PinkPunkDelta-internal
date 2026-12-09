bl_info = {
    "name": "SketchLines",
    "version": (0, 0, 1),
    "blender": (5, 0, 0),
    "category": "Render",
    "description": "Hand-drawn sketch strokes on top of Line Art (Grease Pencil) with artist controls",
    "author": "",
    "doc_url": "",
    "tracker_url": "",
}

# Module registry - easily enable/disable modules
MODULES = {
    "sketch_lines": True,      # Enable/disable modules here
}

def register():
    from . import properties, infos, panels
    properties.register()
    infos.register()
    panels.register()

    # Load enabled modules
    if MODULES.get("sketch_lines", True):
        from . import sketch_lines
        sketch_lines.register()

def unregister():
    # Unload modules
    if MODULES.get("sketch_lines", True):
        from . import sketch_lines
        sketch_lines.unregister()

    from . import properties, infos, panels
    panels.unregister()
    infos.unregister()
    properties.unregister()
