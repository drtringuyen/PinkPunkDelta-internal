"""How Pink Punk Delta uses pipekit: the layers of its PSD, its project folder and the names
its device link uses on a PC. Everything else of the hand-off and the PSD sheet is pipekit's;
the adapters that need bpy data live with their modules (advance_setup/transfer.py: pieces,
livelink/core.py: the link)."""
import os

from .pipekit.devicelink import pc
from .pipekit.handoff.layout import Layout
from .pipekit.psd.read import FLAT_NORMAL
from .pipekit.texsheet.spec import Layer, Stack

KINDS = ("ALB", "NOR", "SHD", "TEX")        # the textures of an object, as identity has them

LAYOUT = Layout("ppd_project.json", high="00.HighMesh", work="01.Bake", handoff="_handoff")


def _layer_key(text):
    from . import identity
    return identity.key_in(text, layer=True)


# The PSD, top first: UV layout (25 %, carries the key), then a group per texture in the order
# the shader stacks them - SHD (50 % gray, shown Overlay), TEX, ALB, BASE (the parts' Mid, a
# guide), NOR (hidden). ALB and TEX hand their group's blend mode back to the shader.
STACK = Stack([
    Layer("UV", title="UV layout", returns=False, group=False, opacity=64, carries_key=True,
          detail=4),
    Layer("SHD", blend="over", fill=(128, 128, 128, 255)),
    Layer("TEX", keeps_blend=True),
    Layer("ALB", keeps_blend=True),
    Layer("BASE", returns=False, detail=4),
    Layer("NOR", visible=False, background=FLAT_NORMAL, colorspace="Non-Color"),
], kinds=("ALB", "NOR", "TEX", "SHD"), key_in=_layer_key)

FOLDER = "PPD_Procreate"            # the shared folder on the PC (and its share's name)
OUTBOX = "To iPad"                  # inside it: the PSDs waiting for the iPad


def outbox():
    """Where Send to iPad puts the PSDs (LiveLink's, when it is on: the tests move it)."""
    from .pipekit.core import hooks
    from .pipekit.devicelink import watch
    return hooks.call("livelink.outbox", default=None) or \
        os.path.join(watch.folder(FOLDER), OUTBOX)


pc.configure(share=FOLDER, rule="PPD LiveLink", account="ppdipad", label="PPD LiveLink",
             device="iPad", owner="PPD", note="iPad access to PPD_Procreate",
             rule_files="PPD LiveLink files")
