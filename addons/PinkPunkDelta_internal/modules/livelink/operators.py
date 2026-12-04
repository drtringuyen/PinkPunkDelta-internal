import os
import tempfile

import bpy
import bpy.utils.previews
from bpy.props import BoolProperty, EnumProperty, StringProperty

from ... import identity as idn
from ... import links
from ...pipekit.core import hooks
from ...pipekit.devicelink import qr
from . import core

_previews = None
_shown = {"url": "", "key": "", "full": ""}


def qr_icon():
    """The preview icon of the QR code for the link's address."""
    url = core.address()
    if _shown["url"] != url:
        d = os.path.join(tempfile.gettempdir(), "ppd_livelink_qr")
        os.makedirs(d, exist_ok=True)
        m = qr.encode(url)
        key = f"qr_{abs(hash(url))}"
        small = os.path.join(d, key + ".png")
        qr.write_png(small, m, scale=max(1, 256 // (len(m) + 4)), border=2)
        full = os.path.join(d, "big.png")
        qr.write_png(full, m, scale=14, border=4)
        if key not in _previews:
            _previews.load(key, small, 'IMAGE')
        _shown.update(url=url, key=key, full=full)
    return _previews[_shown["key"]].icon_id


class PPD_OT_link_start(bpy.types.Operator):
    """Listen on the local Wi-Fi for files from the iPad"""
    bl_idname = "ppd.link_start"
    bl_label = "Start LiveLink"

    def execute(self, context):
        try:
            core.start()
        except OSError as e:
            self.report({'ERROR'}, f"Port {core.PORT} is taken ({e}). "
                                   "Is the link running in another Blender?")
            return {'CANCELLED'}
        return {'FINISHED'}


class PPD_OT_link_stop(bpy.types.Operator):
    """Stop listening"""
    bl_idname = "ppd.link_stop"
    bl_label = "Stop"

    def execute(self, context):
        core.stop()
        return {'FINISHED'}


class PPD_OT_link_qr(bpy.types.Operator):
    """Open the QR code full size"""
    bl_idname = "ppd.link_qr"
    bl_label = "Big QR"

    def execute(self, context):
        qr_icon()
        bpy.ops.wm.path_open(filepath=_shown["full"])
        return {'FINISHED'}


class PPD_OT_link_copy(bpy.types.Operator):
    """Copy the address of the page the QR code opens"""
    bl_idname = "ppd.link_copy"
    bl_label = "Copy Address"

    def execute(self, context):
        context.window_manager.clipboard = core.address()
        self.report({'INFO'}, "Copied")
        return {'FINISHED'}


class PPD_OT_link_guide(bpy.types.Operator):
    """Open the same page the iPad shows after scanning the QR code: setup guide and status"""
    bl_idname = "ppd.link_guide"
    bl_label = "Setup Guide"

    @classmethod
    def poll(cls, context):
        return core.server is not None

    def execute(self, context):
        bpy.ops.wm.url_open(url=core.address())
        return {'FINISHED'}


class PPD_OT_prepare_psd(bpy.types.Operator):
    """Send the PSD (8K or 4K) to the iPad: PPD_Procreate > To iPad (Procreate: Import), also on the LiveLink page. A sheet's packed PSD goes as it is, with every layer in it; else one is built from the latest UV layout, BASE, ALB, TEX, SHD and NOR"""
    bl_idname = "ppd.prepare_psd"
    bl_label = "Send to iPad"

    object_name: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, props):
        if not props.object_name:
            return "Send every selected set-up object to the iPad, one PSD each"
        return cls.__doc__

    @classmethod
    def poll(cls, context):
        return bool(bpy.data.filepath) and not hooks.call("bake.busy", default=False) and \
            links.lock_poll(cls)

    def invoke(self, context, event):
        """A sheet's packed PSD that is behind: say what, before it goes out."""
        o = bpy.data.objects.get(self.object_name) if self.object_name else None
        if o is not None and core.packed_psd(o):
            sh = idn.sheet_of(o)
            st = hooks.call("sheet.pack_state", sh, fresh=True, default=None)
            if st is not None and st["stale"]:
                return context.window_manager.invoke_confirm(
                    self, event, title=f"{sh.label} is not packed",
                    message="\n".join(hooks.call("sheet.stale_lines", st) +
                                      ["Send sends the PSD as it was last packed.",
                                       "Pack first to get these into it."]),
                    confirm_text="Send Anyway", icon='WARNING')
        return self.execute(context)

    def execute(self, context):
        if self.object_name:
            objs = [bpy.data.objects.get(self.object_name)]
        else:
            objs = [o for o in context.selected_objects if o in idn.objects()]
        objs = [o for o in objs if o is not None]
        if not objs:
            self.report({'WARNING'}, "Select a set-up object")
            return {'CANCELLED'}
        if context.window:
            context.window.cursor_set('WAIT')
        done = []
        try:
            for o in objs:
                done.append(core.send(o))
        except (OSError, RuntimeError, MemoryError) as e:
            self.report({'ERROR'}, str(e) or "Out of memory")
            return {'CANCELLED'}
        finally:
            if context.window:
                context.window.cursor_set('DEFAULT')
        if core.server is not None:
            core.publish()
        self.report({'INFO'}, f"{os.path.basename(done[0])}" if len(done) == 1
                    else f"{len(done)} PSDs in {core.OUTBOX}")
        return {'FINISHED'}


_items = []         # Blender needs the strings kept alive


def _object_items(self, context):
    _items[:] = [(o.name, o.name, "") for o in sorted(idn.objects(), key=lambda o: o.name)] \
        or [("", "(no setup objects)", "")]
    return _items


class PPD_OT_inbox_assign(bpy.types.Operator):
    """Pick the object this file belongs to. A PSD's name is remembered"""
    bl_idname = "ppd.inbox_assign"
    bl_label = "Assign"

    item_id: StringProperty(options={'HIDDEN'})
    object_name: EnumProperty(name="Object", items=_object_items)
    kind: EnumProperty(name="Texture", items=[(k, k, "") for k in ("ALB", "TEX", "SHD", "NOR")])

    @classmethod
    def poll(cls, context):
        return links.lock_poll(cls)

    def _item(self):
        return next((i for i in core.inbox if i["id"] == self.item_id), None)

    def invoke(self, context, event):
        item = self._item()
        if item is None:
            return {'CANCELLED'}
        k = core.split_kind(item["stem"])[0]
        if k:
            self.kind = k
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "object_name")
        item = self._item()
        if item is not None and not item["psd"]:
            self.layout.prop(self, "kind")

    def execute(self, context):
        item, o = self._item(), bpy.data.objects.get(self.object_name)
        if item is None or o is None:
            return {'CANCELLED'}
        if item["psd"]:
            for other in idn.objects():
                if other.ppd.canvas == item["stem"]:
                    other.ppd.canvas = ""
            o.ppd.canvas = item["stem"]
        self.report({'INFO'}, core.deliver(o, item, self.kind))
        return {'FINISHED'}


class PPD_OT_inbox_drop(bpy.types.Operator):
    """Throw this received file away"""
    bl_idname = "ppd.inbox_drop"
    bl_label = "Discard"

    item_id: StringProperty(options={'HIDDEN'})

    def execute(self, context):
        for i in [i for i in core.inbox if i["id"] == self.item_id]:
            core.drop(i)
        return {'FINISHED'}


class PPD_OT_receive_psd(bpy.types.Operator):
    """Unpack this object's newest PSD from the PPD_Procreate folder now, when LiveLink did not (stopped, or it failed). Only on when there is one"""
    bl_idname = "ppd.receive_psd"
    bl_label = "Receive"
    bl_options = {'REGISTER', 'UNDO'}

    object_name: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        if not bpy.data.filepath:
            cls.poll_message_set("Save the .blend first")
            return False
        return links.lock_poll(cls)

    def execute(self, context):
        obj = bpy.data.objects.get(self.object_name)
        path = core.newest_psd(obj, fresh=True) if obj is not None else ""
        if not path:
            self.report({'WARNING'}, "No PSD of this object in PPD_Procreate")
            return {'CANCELLED'}
        context.window.cursor_set('WAIT')
        try:
            msg = core.receive_file(obj, path)
        except Exception as e:
            msg = f"⚠ {os.path.basename(path)}: {e}"
            core.log(msg)
        finally:
            context.window.cursor_set('DEFAULT')
        self.report({'INFO'} if msg.startswith("✓") else {'WARNING'}, msg.lstrip("✓⚠ "))
        return {'FINISHED'} if msg.startswith("✓") else {'CANCELLED'}


CLASSES = (PPD_OT_link_start, PPD_OT_link_stop, PPD_OT_link_qr, PPD_OT_link_copy, PPD_OT_link_guide,
           PPD_OT_prepare_psd, PPD_OT_receive_psd, PPD_OT_inbox_assign, PPD_OT_inbox_drop)


SIZE_ITEMS = [("8192", "8K", "8192 x 8192: full size", 8192),
              ("4096", "4K", "4096 x 4096: a quarter of the memory on the iPad", 4096)]


def _get_size(self):
    return core.send_size()


def _set_size(self, value):
    core.save_config(send_size=int(value))


DETAIL_ITEMS = [("1", "Full", "Built at the Send Size", 1),
                ("2", "½", "Built at half the Send Size, scaled up: lighter file", 2),
                ("4", "¼", "Built at a quarter of the Send Size, scaled up: lightest file. "
                           "Fine for guides (UV layout, BASE)", 4)]
LAYER_LABELS = {"UV": "UV layout", "SHD": "SHD", "TEX": "TEX", "ALB": "ALB", "BASE": "BASE",
                "NOR": "NOR"}


def _layer_props(kind):
    """Include + Detail of one PSD layer, kept per PC (core.psd_layers)."""
    on = BoolProperty(
        name=LAYER_LABELS[kind],
        description=("Off: the UV layout is an empty layer (it still carries the key)"
                     if kind == "UV" else
                     f"Off: no {kind} group in the PSD - one layer less for the iPad's "
                     f"memory, and nothing comes back for {kind}"),
        get=lambda self: core.psd_layers()[kind]["on"],
        set=lambda self, v: core.set_psd_layer(kind, on=bool(v)))
    detail = EnumProperty(
        name="Detail", items=DETAIL_ITEMS,
        description="Lower detail: faster to send and a smaller file. Procreate still holds "
                    "the layer at the full canvas, so it does not save memory on the iPad",
        get=lambda self: core.psd_layers()[kind]["detail"],
        set=lambda self, v: core.set_psd_layer(kind, detail=int(v)))
    return on, detail


def register():
    global _previews
    _previews = bpy.utils.previews.new()
    bpy.types.WindowManager.ppd_link_host = StringProperty(
        name="PC Address", description="How the iPad reaches this PC (page, QR code, shared "
                                       "folder). Empty: this PC's name. Type its number, e.g. "
                                       "192.168.178.5, only when the iPad does not find the name")
    bpy.types.WindowManager.ppd_send_size = EnumProperty(
        name="Send Size", items=SIZE_ITEMS, get=_get_size, set=_set_size,
        description="Canvas of the PSD sent to the iPad, kept for this PC. 4K needs a "
                    "quarter of the memory: use it when Procreate crashes opening 8K. "
                    "What comes back is scaled up to 8K")
    bpy.types.WindowManager.ppd_auto_receive = BoolProperty(
        name="Auto Receive",
        description="On: a PSD the iPad saves is unpacked into Blender as it arrives. Off: it "
                    "waits in PPD_Procreate and Receive lights up - you take it in. Kept for "
                    "this PC",
        get=lambda self: core.auto_receive(), set=lambda self, v: core.set_auto_receive(v))
    for k in core.PSD_LAYERS:
        on, detail = _layer_props(k)
        setattr(bpy.types.WindowManager, f"ppd_psd_{k.lower()}", on)
        setattr(bpy.types.WindowManager, f"ppd_psd_{k.lower()}_detail", detail)
    for c in CLASSES:
        bpy.utils.register_class(c)
    # running before the add-on was reloaded (install.py, a module switch): on again. Kept in
    # driver_namespace, which lives as long as Blender does - a new Blender starts it stopped
    if bpy.app.driver_namespace.pop(_RESUME, False):
        bpy.app.timers.register(_resume, first_interval=0.5)


_RESUME = "ppd_livelink_resume"


def _resume():
    """Start LiveLink again after a reload. Starts the server only, changes no data."""
    try:
        core.start()
    except Exception as e:
        core.log(f"LiveLink did not start again: {e}")
    return None


def unregister():
    global _previews
    bpy.app.driver_namespace[_RESUME] = core.server is not None
    if bpy.app.timers.is_registered(_resume):
        bpy.app.timers.unregister(_resume)
    core.stop()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    del bpy.types.WindowManager.ppd_link_host
    del bpy.types.WindowManager.ppd_send_size
    del bpy.types.WindowManager.ppd_auto_receive
    for k in core.PSD_LAYERS:
        delattr(bpy.types.WindowManager, f"ppd_psd_{k.lower()}")
        delattr(bpy.types.WindowManager, f"ppd_psd_{k.lower()}_detail")
    bpy.utils.previews.remove(_previews)
    _previews = None
    _shown.update(url="", key="", full="")
