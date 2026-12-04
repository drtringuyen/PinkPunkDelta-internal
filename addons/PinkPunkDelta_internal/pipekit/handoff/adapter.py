"""What handoff needs to know about the add-on's pieces. Subclass PieceAdapter and give it to
handoff.flow; everything else (files, rig, weights, layout) is handoff's.

A piece carries hand-off state, read and written through state(o) - any object with these
attributes, usually the add-on's PropertyGroup on the object (STATE_FIELDS lists them):

    key           str     finds the piece in every file (never its name)
    work_file     str     project-relative working file the piece lives in ('' = none yet)
    received      str     time stamp of the hand-off this file last took for the piece
    base_weights  str     fingerprint of the weights the working file got (conflicts)
    sent          str     fingerprint of the mesh when last sent back (changed since?)
    original      Object  the source it bakes from (high-poly), or None
"""
import contextlib

STATE_FIELDS = ("key", "work_file", "received", "base_weights", "sent", "original")


def state_props():
    """The STATE_FIELDS as bpy properties, to put in the add-on's PropertyGroup:
    `__annotations__.update(adapter.state_props())`."""
    import bpy
    from bpy.props import PointerProperty, StringProperty
    return {"key": StringProperty(), "work_file": StringProperty(),
            "received": StringProperty(), "base_weights": StringProperty(),
            "sent": StringProperty(), "original": PointerProperty(type=bpy.types.Object)}


class PieceAdapter:
    # -------------------------------------------------------------- which objects
    def pieces(self):
        """Every piece of this file (local set-up meshes)."""
        raise NotImplementedError

    def state(self, o):
        """o's hand-off state (see the module's doc)."""
        raise NotImplementedError

    def new_key(self):
        import uuid
        return uuid.uuid4().hex

    # -------------------------------------------------------------- travelling
    def info(self, o):
        """Extra fields for o's entry in the hand-off json (its sheet, ...)."""
        return {}

    def clean_copy(self, c):
        """A copy about to be written: forget what only makes sense here."""
        self.state(c).original = None

    def is_piece(self, o):
        return o in self.pieces()

    def copy_extra(self, src, dst):
        """The add-on's own data of src (just received) onto dst, which keeps its identity."""

    def before_take(self, m):
        """m is about to take a received mesh and shading: returns what after_take needs."""

    def after_take(self, m, token):
        """m took them (its old mesh and materials are gone): tidy up (token: before_take's)."""

    def keep_old(self, old):
        """An old version kept beside a piece that took a new mesh: no piece any more."""

    # -------------------------------------------------------------- arriving
    def paused(self):
        """A context in which the add-on's own watchers (rename, duplicate) keep still."""
        return contextlib.nullcontext()

    def back_extra(self):
        """Extra fields for a Send Back json (written after the pieces): sheets, ..."""
        return {}

    def took_back(self, data):
        """The master read a Send Back json (before its pieces are taken)."""

    def received(self, o):
        """o took new data (mesh, shading) from a hand-off: refresh what depends on it."""
