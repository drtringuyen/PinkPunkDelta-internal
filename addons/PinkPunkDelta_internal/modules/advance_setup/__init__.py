"""Advance Setup: a project folder with working files, sheets and a master that holds the rig.
See project.py (folders, sheets), transfer.py (Send Back / Receive / Send Out, on
pipekit.handoff) and export.py. Provides the hooks sheet.* (Pack's state for other panels)."""
from ...pipekit.core import hooks
from . import operators, project, ui


def register():
    operators.register()
    ui.register()
    hooks.provide("sheet.unpacked", project.record_unpacked, owner=__name__)
    hooks.provide("sheet.pack_state", project.pack_state, owner=__name__)
    hooks.provide("sheet.stale_lines", project.stale_lines, owner=__name__)


def unregister():
    hooks.withdraw_owner(__name__)
    ui.unregister()
    operators.unregister()
