from ... import identity as idn
from . import edges, operators, tire, ui


def register():
    operators.register()
    if not idn.CUSTOMER:        # edit-mode tools: not in the customer's edition
        tire.register()
        edges.register()
    ui.register()


def unregister():
    ui.unregister()
    if not idn.CUSTOMER:
        edges.unregister()
        tire.unregister()
    operators.unregister()
