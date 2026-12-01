from . import operators, tire_parts, ui, views


def register():
    operators.register()
    tire_parts.register()
    views.register()
    ui.register()


def unregister():
    ui.unregister()
    views.unregister()
    tire_parts.unregister()
    operators.unregister()
