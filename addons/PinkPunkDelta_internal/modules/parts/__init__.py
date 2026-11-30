from . import operators, ui, views


def register():
    operators.register()
    views.register()
    ui.register()


def unregister():
    ui.unregister()
    views.unregister()
    operators.unregister()
