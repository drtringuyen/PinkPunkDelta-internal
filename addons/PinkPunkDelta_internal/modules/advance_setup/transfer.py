"""Advance Setup: working files and the master hand pieces to each other - pipekit.handoff's
flow (Send to Working File, Send Back, Receive, Send Out, Receive from Master; see
pipekit/handoff/flow.py), through files in 01.Bake/_handoff, matched by the piece's key.

What is Pink Punk Delta's own is the adapter: its pieces are the set-up objects, their
hand-off state lives in obj.ppd, a received piece takes the add-on's data (colors, parts,
sheet, material) and shows its sheet's textures, and a Send Back carries the sheets this
working file owns. The names below keep the files made before pipekit working."""
import bpy

from ... import identity as idn
from ... import links
from ...pipeline import LAYOUT
from ...pipekit.handoff import adapter, flow, pieces, rig
from . import project


def copy_ppd(src, dst):
    """Everything the add-on keeps on src (colors, parts, sheet, material, images) onto dst -
    but dst's key, Original and working file."""
    pieces.copy_props(src.ppd, dst.ppd, skip=("key", "original", "work_file", "received",
                                              "base_weights", "sent"))


class PPDPieces(adapter.PieceAdapter):
    def pieces(self):
        return idn.objects()

    def state(self, o):
        return o.ppd

    def is_piece(self, o):
        return o.ppd.is_setup

    def new_key(self):
        return idn.new_key()

    def info(self, o):
        return {"sheet": o.ppd.sheet}

    def copy_extra(self, src, dst):
        copy_ppd(src, dst)

    def before_take(self, m):
        return m.ppd.bands

    def after_take(self, m, old_tree):
        if old_tree is not None and old_tree.users == 0 and old_tree != m.ppd.bands:
            bpy.data.node_groups.remove(old_tree)

    def keep_old(self, old):
        old.ppd.is_setup = False

    def paused(self):
        return links.paused()

    def back_extra(self):
        owned = [sh for sh in idn.scene_data().sheets if idn.owns_sheet(sh)]
        for sh in owned:
            project.write_sheet(sh)
        return {"sheets": [project.sheet_dict(sh) for sh in owned]}

    def took_back(self, data):
        for d in data.get("sheets", []):
            project.take_sheet(d)

    def received(self, o):
        project.show_sheet(o)
        links.sync_object(o)


FLOW = flow.Handoff(LAYOUT, PPDPieces(), worker_module="modules.advance_setup.transfer",
                    space_key="ppd_layout", taken_key="ppd_out_taken")
ADAPTER = FLOW.ad

OLD_COLLECTION = FLOW.old_collection
RIG_COLLECTION = FLOW.rig_collection
HIGH_COLLECTION = FLOW.high_collection
PIECES_COLLECTION = FLOW.pieces_collection
TAKEN = FLOW.taken_key

# ------------------------------------------------------------------ the add-on's names for them
layout = FLOW.space
set_layout = FLOW.set_space
rest_pose = rig.rest_pose
transfer_weights = pieces.transfer_weights
weights_print = pieces.weights_print
mesh_print = pieces.mesh_print
rig_of = rig.rig_of
rig_name = rig.rig_name
place_armature = rig.place_armature
bind = rig.bind
find_rig = FLOW.find_rig
link_rig = FLOW.link_rig
reload_rigs = rig.reload_rigs
link_high = FLOW.link_high
unsaved_rig = rig.unsaved
pieces_here = FLOW.pieces_here
send_back = FLOW.send_back
back_waiting = FLOW.back_waiting
weight_conflict = FLOW.weight_conflict
receive_conflicts = FLOW.receive_conflicts
receive = FLOW.receive
work_rel = FLOW.work_rel
send_new = FLOW.send_new
send_out = FLOW.send_out
out_waiting = FLOW.out_waiting
out_summary = FLOW.out_summary
receive_from_master = FLOW.receive_from_master
_make_work = FLOW.make_work


def no_sheet():
    return [o for o in pieces_here() if not o.ppd.sheet]


# ------------------------------------------------------------------ the background worker
def worker_prepare():
    """A new working file is being made: nothing renamed behind its back."""
    if bpy.app.timers.is_registered(links._tick):
        bpy.app.timers.unregister(links._tick)


def worker_saved():
    idn.forget_projects()
