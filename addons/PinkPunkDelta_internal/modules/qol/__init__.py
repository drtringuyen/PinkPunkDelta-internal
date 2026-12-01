from . import edges, operators, tire, ui


def register():
    operators.register()
    tire.register()
    edges.register()
    ui.register()


def unregister():
    ui.unregister()
    edges.unregister()
    tire.unregister()
    operators.unregister()
