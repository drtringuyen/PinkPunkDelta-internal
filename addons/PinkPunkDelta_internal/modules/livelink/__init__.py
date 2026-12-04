"""0. iPad LiveLink: pipekit's device link for set-up objects (core.py). Provides the hooks
livelink.* to the other modules (send, the folder, the panels' rows)."""
from ...pipekit.core import hooks
from . import core, operators, setup_ui, ui


def _staging():
    return core.server.staging if core.server is not None else ""


def _publish():
    if core.server is not None:
        core.publish()


def register():
    operators.register()
    ui.register()
    setup_ui.register()
    for name, fn in {"send": core.send, "publish": _publish, "log": core.log,
                     "folder": lambda: core.watch_folder(), "outbox": lambda: core.outbox(),
                     "staging": _staging, "find": core.find_object,
                     "newest_psd": core.newest_psd, "auto_receive": core.auto_receive,
                     "packed_psd": core.packed_psd, "draw_psd_layers": ui.draw_psd_layers,
                     "draw_sent": ui.draw_sent}.items():
        hooks.provide("livelink." + name, fn, owner=__name__)


def unregister():
    hooks.withdraw_owner(__name__)
    setup_ui.unregister()
    ui.unregister()
    operators.unregister()
