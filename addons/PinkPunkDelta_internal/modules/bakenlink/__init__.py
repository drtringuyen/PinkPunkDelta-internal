"""1.3 Bake & Send: bake ALB and NOR from the Source Mesh. Provides the hook bake.busy (other
modules wait while a bake owns Blender)."""
from ...pipekit.core import hooks
from . import operators, ui


def register():
    operators.register()
    ui.register()
    hooks.provide("bake.busy", lambda: bool(operators.busy), owner=__name__)


def unregister():
    hooks.withdraw_owner(__name__)
    ui.unregister()
    operators.unregister()
