"""LiveLink for Pink Punk Delta: pipekit's device link (texsheet.link.Hub - the page, the
watched PPD_Procreate folder, the inbox) set up for set-up objects. What is the add-on's own:
which object a file is for (Router), putting textures in place (psdsheet.deliver), the page's
state, the per-PC settings (Send Size, PSD Layers, Auto Receive) and the iPad account."""
import os
import secrets
import socket

import bpy

from ... import identity as idn
from ... import links, psdsheet
from ...pipeline import FOLDER, STACK
from ...pipekit.core import files, hooks
from ...pipekit.devicelink import pc, server as srv, watch
from ...pipekit.texsheet import link

PORT = 8770
OUTBOX = "To iPad"
WEB_DIR = os.path.join(os.path.dirname(__file__), "web")

monitor = pc.Monitor()


def watch_folder():
    """PPD_Procreate on this PC (the tests put their own here)."""
    return watch.folder(FOLDER)


def _config_path():
    return os.path.join(bpy.utils.user_resource('CONFIG', create=True), "ppd_livelink.json")


_settings = files.Settings(_config_path)


def config():
    """This computer's LiveLink settings (Blender's config folder, never in a .blend)."""
    return _settings.all()


def save_config(**values):
    _settings.set(**values)


# ------------------------------------------------------------------ which object
class Router(link.Router):
    """Set-up objects answer to their name, the canvas name Procreate gave them, and their key
    (in a project: their sheet's key)."""

    def targets(self):
        return idn.objects()

    def key(self, o):
        return o.ppd.key

    def aliases(self, o):
        return (o.ppd.canvas,) if o.ppd.canvas else ()

    def key_in(self, text):
        return idn.key_in(text)

    def by_key(self, short):
        return idn.by_key(short)

    def problem(self, o):
        return idn.sheet_problem(o)


router = Router()


def _blocked():
    if not bpy.data.filepath:
        return "Save the .blend in Blender first"
    if links.locked():
        return links.LOCK_MESSAGE
    return ""


def deliver(obj, item, kind=""):
    msg = psdsheet.deliver(obj, item, kind)
    drop(item)
    log(msg)
    return msg


def _state():
    objs, files_ = [], {}
    for o in sorted(idn.objects(), key=lambda o: o.name):
        p = sent(o)
        ready = bool(p)
        if ready:
            files_[o.name] = p
        objs.append({"name": o.name, "psd": ready,
                     "size": os.path.getsize(p) if ready else 0,
                     "kinds": [k for k in idn.KINDS if idn.image(o, k)]})
    name, password = account()
    info = {"ready": monitor.ready, "smb": smb_address(), "user": name, "password": password,
            "pcname": host().removesuffix(".local"),
            "smbnumber": smb_address(number()),
            "checks": [{"ok": ok, "text": text} for _k, ok, text in monitor.checks]}
    state = {"pc": info, "blend": os.path.basename(bpy.data.filepath) or "(unsaved .blend)",
             "objects": objs}
    return state, files_


def _record():
    return os.path.join(bpy.utils.user_resource('CONFIG', create=True), "ppd_watch.json")


hub = link.Hub(
    STACK, router, deliver, port=lambda: PORT, web_dir=WEB_DIR, token=lambda: token(),
    folder=lambda: watch_folder(), record=_record, state=_state, name="LiveLink",
    hint="Scan the QR code in Blender (PPD > 03.LiveLink) again",
    pick_hint="pick its object in Blender (03.LiveLink)", noun="object",
    prefix="ppd_livelink_", auto=lambda: auto_receive(),
    busy=lambda: hooks.call("bake.busy", default=False), blocked=_blocked,
    received=lambda msg: links.undo_push("PPD: textures from the iPad"),
    on_start=lambda: check_pc(), log_prefix="PPD LiveLink")

inbox = hub.inbox               # dicts: id, stem, psd, files {kind or '': path}
log_lines = hub.log_lines
log = hub.log
drop = hub.drop
norm = link.norm
split_kind = hub.split_kind
receive = hub.receive
redraw = link.redraw
publish = hub.publish


def __getattr__(name):
    """core.server / core.watcher: the hub's, None while the link is off."""
    if name in ("server", "watcher"):
        return getattr(hub, name)
    raise AttributeError(name)


def find_object(name, key=""):
    """The object a file is for: the key in its name (or `key`, from its UV layer), else its
    name. A key of another .blend finds nothing here."""
    return router.find(name, key)


def match(_link, stem, key=""):
    return hub.match(stem, key)


def newest_psd(obj, fresh=False):
    """The newest PSD in the PPD_Procreate folder that is obj's (by the key or the name in its
    file name, as the watcher finds it), '' when none. Looked up at most once a second."""
    return hub.newest_file(obj, fresh)


def receive_file(obj, path):
    """Unpack the PSD at path into obj (None: the object its name or UV layer is for), now, in
    Blender's thread - the Receive button, for when LiveLink did not. Returns the message."""
    return hub.receive_file(obj, path)


def put(obj, kind, path):
    return psdsheet.put(obj, kind, path)


def tick():
    return hub.tick()


def start():
    hub.start()


def stop():
    hub.stop()


# ------------------------------------------------------------------ this PC
def token():
    """One per computer, kept, so the iPad's bookmark of the page keeps working."""
    t = config().get("token")
    if not t:
        t = secrets.token_urlsafe(9)
        save_config(token=t)
    return t


def account():
    """(name, password) of the iPad account; password '' until one was set here. Kept in
    plain text in Blender's config folder: it only opens PPD_Procreate."""
    d = config()
    return d.get("ipad_user") or pc.ACCOUNT, d.get("ipad_password", "")


def pc_name():
    """This PC by name: it stays when the number changes."""
    name = socket.gethostname()
    return name if name.lower().endswith(".local") else name + ".local"


def host():
    """The one address the iPad uses, for the page and the shared folder alike: typed, else the
    PC's name."""
    return bpy.context.window_manager.ppd_link_host.strip() or pc_name()


def number():
    """The same PC as a number, for a network that does not know its name."""
    return monitor.ip or srv.local_ips()[0]


def address(path=""):
    return f"http://{host()}:{PORT}/{path}?t={token()}"


def smb_address(name=""):
    return f"smb://{name or host()}/{pc.SHARE}"


def check_pc(follow=0.0):
    monitor.account = account()[0]
    monitor.start(watch_folder(), bpy.app.binary_path, PORT,
                  bpy.context.window_manager.ppd_link_host.strip(), follow)
    if not bpy.app.timers.is_registered(_check_tick):
        bpy.app.timers.register(_check_tick, first_interval=0.5)


def _check_tick():
    """The panel follows the check, link on or off."""
    if monitor.changed:
        monitor.changed = False
        redraw()
    return 0.5 if monitor.busy or monitor.changed else None


def pc_script(script, **extra):
    v = "{}.{}".format(*bpy.app.version[:2])
    return pc.fill(script, FOLDER=watch_folder(), SHARE=pc.SHARE, USER=monitor.user,
                   RULE=pc.rule_name(v), RULE_FILES=pc.RULE_FILES, PORT=str(PORT),
                   PROGRAM=bpy.app.binary_path, ACCOUNT=account()[0], NOTE=pc.ACCOUNT_NOTE,
                   **extra)


# ------------------------------------------------------------------ sending
def outbox():
    """Where Send to iPad puts the PSDs: inside the shared folder, so the iPad opens them."""
    return os.path.join(watch_folder(), OUTBOX)


def outbox_path(obj):
    return os.path.join(outbox(), idn.canvas_name(obj) + ".psd")


def sent(obj):
    """The PSD this object last sent, '' when none waits in the outbox."""
    p = outbox_path(obj)
    return p if bpy.data.filepath and os.path.isfile(p) else ""


SEND_SIZES = (8192, 4096)


def send_size():
    """The PSD canvas for the iPad, per PC (it depends on the iPad's memory): 8K, or 4K for
    an iPad that crashes opening 8K. What comes back is scaled up to 8K."""
    s = config().get("send_size", idn.SIZE)
    return s if s in SEND_SIZES else idn.SIZE


PSD_LAYERS = STACK.order        # UV, SHD, TEX, ALB, BASE, NOR
DETAILS = (1, 2, 4)             # built at Send Size / detail, then scaled up
LAYER_DEFAULTS = {la.name: {"detail": la.detail} for la in STACK.layers if la.detail != 1}


def psd_layers():
    """What goes in the PSD, per PC: {layer: {"on": bool, "detail": 1 | 2 | 4}}. A layer
    that is off is left out (the UV layout stays as an empty layer: it carries the key).
    Detail only makes building and the file lighter - Procreate holds every layer at the
    full canvas, so only fewer layers or a smaller Send Size save memory on the iPad."""
    saved = config().get("psd_layers")
    saved = saved if isinstance(saved, dict) else {}
    out = {}
    for k in PSD_LAYERS:
        d = {"on": True, "detail": 1, **LAYER_DEFAULTS.get(k, {})}
        s = saved.get(k)
        if isinstance(s, dict):
            if isinstance(s.get("on"), bool):
                d["on"] = s["on"]
            if s.get("detail") in DETAILS:
                d["detail"] = s["detail"]
        out[k] = d
    return out


def set_psd_layer(kind, **values):
    d = psd_layers()
    d[kind].update(values)
    save_config(psd_layers=d)


def ipad_memory(size=None, layers=None):
    """(pixel layers, bytes) Procreate holds for the PSD: every layer at the full canvas."""
    size = size or send_size()
    layers = layers or psd_layers()
    n = sum(1 for k, v in layers.items() if v["on"] or STACK[k].carries_key)
    return n, n * size * size * 4


_auto = []         # Auto Receive, read once: the watcher's thread asks every few seconds


def auto_receive():
    """Auto Receive (per PC, on by default): a PSD from the iPad is unpacked as it arrives.
    Off: it waits in PPD_Procreate and the Receive button takes it in."""
    if not _auto:
        _auto.append(bool(config().get("auto_receive", True)))
    return _auto[0]


def set_auto_receive(on):
    save_config(auto_receive=bool(on))
    _auto[:] = [bool(on)]


def packed_psd(obj):
    """The sheet's PSD (Advance Setup) when obj's sheet has one: Send hands that on - the
    layers of every editor in it - instead of building one from the textures. '' when none."""
    sh = idn.sheet_of(obj)
    if sh is None or not idn.owns_sheet(sh):
        return ""
    path = idn.project_abs(sh.psd)
    return path if os.path.isfile(path) else ""


def send(obj):
    """The object's PSD in the outbox: its sheet's packed PSD when it has one (groups turned
    off in PSD Layers left out, at the Send Size), else built from its latest textures, UV
    layout and BASE. Older PSDs of the same object (before a rename) go."""
    if links.locked():
        raise RuntimeError(links.LOCK_MESSAGE)
    why = idn.sheet_problem(obj)
    if why:
        raise RuntimeError(why)
    packed = packed_psd(obj)
    if packed:
        from ...pipekit.psd import edit
        with open(packed, "rb") as f:
            data = f.read()
        drop_ = [k for k, v in psd_layers().items() if not v["on"] and not STACK[k].carries_key]
        path = outbox_path(obj)
        os.makedirs(outbox(), exist_ok=True)
        if not drop_ and edit.size_of(data) == (send_size(), send_size()):
            out = data
        else:
            out = STACK.for_device(data, send_size(), drop_)
        files.write_bytes(path, out)
    else:
        path = psdsheet.prepare(obj, outbox_path(obj), send_size(), psd_layers())
    short = idn.short_key(obj)
    for e in os.scandir(outbox()):
        if e.name.lower().endswith(".psd") and idn.key_in(e.name) == short \
                and not links.same(e.path, path):
            try:
                os.remove(e.path)
            except OSError:
                pass
    log(f"Sent {os.path.basename(path)} ({send_size() // 1024}K, "
        f"{os.path.getsize(path) / 1e6:.0f} MB)")
    return path
