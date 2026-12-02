"""Advance Setup: a project folder with working files, sheets and a master that holds the rig.
See project.py (folders, sheets), transfer.py (Send Back / Receive / Send Out) and export.py."""
from . import operators, ui


def register():
    operators.register()
    ui.register()


def unregister():
    ui.unregister()
    operators.unregister()
