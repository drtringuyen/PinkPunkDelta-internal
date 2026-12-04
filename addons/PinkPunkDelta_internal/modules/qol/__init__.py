from ... import identity as idn
from . import edges, operators, tire, ui, uv_tube


def register():
    operators.register()
    if not idn.CUSTOMER:        # edit-mode tools: not in the customer's edition
        tire.register()
        edges.register()
        uv_tube.register()
    ui.register()


def unregister():
    ui.unregister()
    if not idn.CUSTOMER:
        uv_tube.unregister()
        edges.unregister()
        tire.unregister()
    operators.unregister()
