"""Keeps names, files and links together.

A 1 s timer sees F2 renames and Shift+D duplicates. Names carry no file name: the textures
are `KIND_<name>_k<key>.png`, so only the key ties them to one .blend. Save As forks (see
`fork`): new keys, copied textures. A .blend that got a new name some other way (a script,
a copy in Explorer) is locked until it is forked, so it never paints into its original's
files. A file is only ever moved when its name carries the object's own key; nothing on disk
is overwritten by a rename (a file in the way goes to textures/_previous)."""
import json
import os
import re
import shutil
import traceback
import uuid

import bpy
from bpy.app.handlers import persistent

from . import identity as idn
from . import bands, material

INTERVAL = 1.0
_moved = {}             # new path -> old path, this session: an undone F2 finds its file
_paused = 0
messages = []           # last sync's problems, shown by 01.Setup


class paused:
    """with links.paused(): no renaming while a bake or a file swap runs."""
    def __enter__(self):
        global _paused
        _paused += 1

    def __exit__(self, *a):
        global _paused
        _paused -= 1


def same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def set_aside(path):
    """Keep one previous copy before `path` is replaced."""
    if not os.path.isfile(path):
        return
    d = os.path.join(os.path.dirname(path), "_previous")
    os.makedirs(d, exist_ok=True)
    os.replace(path, os.path.join(d, os.path.basename(path)))


# ------------------------------------------------------------------ home and lock
def home():
    """The .blend these keys belong to."""
    return idn.scene_data().central_path


def _base(stem):
    return re.sub(r"[\s_.\-]*\d+$", "", stem).casefold()


def continues(old, new):
    """`new` is a Save Incremental of `old`: same folder, same name, a number at the end."""
    return same(os.path.dirname(old), os.path.dirname(new)) and \
        bool(re.search(r"\d$", idn.file_stem(new))) and \
        _base(idn.file_stem(old)) == _base(idn.file_stem(new))


def locked():
    """Saved under a new name without a fork while the original is still there: both would
    paint into the same files, so nothing here writes textures until it is forked."""
    h, path = home(), bpy.data.filepath
    if idn.in_project():        # a project's sheets have one owner each: no keys to share
        return False
    return bool(path and h and not same(h, path) and os.path.isfile(h)
                and not continues(h, path) and idn.objects())


LOCK_MESSAGE = "This .blend shares its textures with another one: Fork Textures first"


def lock_poll(cls):
    """For polls of everything that writes textures."""
    if locked():
        cls.poll_message_set(LOCK_MESSAGE)
        return False
    return True


def adopt_home():
    """This file is the keys' home: a first save, a moved project, a Save Incremental.
    Call only from an UNDO operator."""
    s = idn.scene_data()
    if bpy.data.filepath and not locked() and not (s.central_path and
                                                   same(s.central_path, bpy.data.filepath)):
        s.central_path = bpy.data.filepath


def legacy():
    """An old file: its names still start with the file name."""
    return bool(idn.scene_data().central)


# ------------------------------------------------------------------ files
def _shared(path, but):
    """Another set-up object's texture uses this file."""
    for o in idn.objects():
        for k in idn.KINDS:
            img = idn.image(o, k)
            if img and (o, k) != but and idn.abspath(img) and same(idn.abspath(img), path):
                return True
    return False


def owns(obj, path):
    """The file's name carries obj's key: no other .blend can use it."""
    k = idn.key_in(os.path.basename(path))
    return bool(k and obj.ppd.key and obj.ppd.key.startswith(k))


# ------------------------------------------------------------------ shared textures
# Save As "Use This File's Textures" leaves two .blends painting into the same files. A record
# in the textures folder says which keys: both .blends see it, so a rename copies (the other
# one still needs the old name) and Clean Up leaves the files alone. It is never taken back
# by itself: a .blend that cannot be seen from here (another PC, another drive) may need them.
SHARED = "_shared.json"


def shared_keys():
    """The keys more than one .blend uses; None when the record cannot be read (treat every
    key as shared then)."""
    path = os.path.join(idn.tex_dir(), SHARED)
    try:
        with open(path, encoding="utf-8") as f:
            return set(json.load(f)["keys"])
    except FileNotFoundError:
        return set()
    except (OSError, ValueError, KeyError, TypeError):
        return None


def key_shared(key):
    """Another .blend uses the files of this key (the whole key, or the start in a name)."""
    if not key:
        return False
    keys = shared_keys()
    return keys is None or any(k.startswith(key) for k in keys)


def _record_shared(blend):
    """Every key this .blend gave out is now `blend`'s too. Returns the record as it was."""
    path = os.path.join(idn.tex_dir(), SHARED)
    before = None
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            before = f.read()
    try:
        old = json.loads(before) if before else {}
        keys, blends = set(old.get("keys", ())), set(old.get("blends", ()))
    except (ValueError, AttributeError, TypeError):
        keys, blends = set(), set()
    keys |= idn.keys_seen()
    blends |= {os.path.basename(bpy.data.filepath), os.path.basename(blend)}
    _write_shared(path, json.dumps({
        "note": "These .blends paint into the same textures: PinkPunkDelta neither moves nor "
                "cleans up the files of these keys.",
        "blends": sorted(blends), "keys": sorted(keys)}, indent=1))
    return path, before


def _write_shared(path, text):
    if text is None:
        if os.path.isfile(path):
            os.remove(path)
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".part", path)


def _bring(old, new, copy):
    """File `old` becomes `new`. A case-only rename works too."""
    if same(old, new):
        if os.path.basename(old) != os.path.basename(new):
            os.rename(old, new)
        return
    os.makedirs(os.path.dirname(new), exist_ok=True)
    set_aside(new)
    if copy:
        shutil.copy2(old, new)
    else:
        shutil.move(old, new)
        _moved[new] = old


def find_file(obj, kind, img):
    """Where the texture's file is now ('' = nowhere): its own path, the place this session
    moved it to before an undo, or the name it should have."""
    cur = idn.abspath(img) if img else ""
    if cur and os.path.isfile(cur):
        return cur
    if cur:
        for new, old in reversed(list(_moved.items())):
            if same(old, cur) and os.path.isfile(new):
                return new
    want = idn.tex_path(obj, kind)
    return want if os.path.isfile(want) else ""


def sync_texture(obj, kind, copy=False):
    img = idn.image(obj, kind)
    want = idn.tex_path(obj, kind)
    src = find_file(obj, kind, img)
    if img is None:
        if not src:             # only a file with exactly this object's name and key
            return
        img = bpy.data.images.load(want, check_existing=True)
        img.colorspace_settings.name = idn.colorspace(kind)
        idn.set_image(obj, kind, img)
    if img.library is not None:
        return
    if src:
        exact = same(src, want) and os.path.basename(src) == os.path.basename(want)
        if not exact and key_shared(obj.ppd.key):
            # another .blend still uses src: a copy under the new name - unless that name is
            # taken (the other one's, or from before): then src stays this object's file
            if same(src, want) or os.path.isfile(want):
                want = src
            else:
                _bring(src, want, True)
        elif not exact:
            _bring(src, want, copy or not owns(obj, src) or _shared(src, (obj, kind)))
        cur = idn.abspath(img)
        if not cur or not same(cur, want) or os.path.basename(cur) != os.path.basename(want):
            img.filepath = idn.relpath(want)
    name = os.path.basename(want)
    if img.name != name:
        img.name = name


def sync_object(obj, copy=False):
    d = obj.ppd
    old = d.synced
    d.part = d.synced = obj.name
    for kind in idn.KINDS:
        try:
            sync_texture(obj, kind, copy)
        except OSError as e:
            messages.append(f"{kind}_{obj.name}: {e}")
    if old and old != obj.name:
        src = idn.psd_path(obj, old)
        if os.path.isfile(src):
            try:
                if not key_shared(d.key):
                    _bring(src, idn.psd_path(obj), copy)
                elif not os.path.isfile(idn.psd_path(obj)):
                    _bring(src, idn.psd_path(obj), True)
            except OSError as e:
                messages.append(f"{obj.name}.psd: {e}")
    mat = material.ensure(obj)
    name = "MAT_" + obj.name
    if mat.name != name and mat.library is None:
        mat.name = name
    bands.sync(obj)


def split_duplicates():
    """A Shift+D copy becomes its own object: new key, own material, no textures yet.
    An Alt+D copy (same mesh) stays a plain instance of the first one."""
    by_key = {}
    for o in idn.objects():
        by_key.setdefault(o.ppd.key, []).append(o)
    for key, objs in by_key.items():
        if len(objs) < 2 and key:
            continue
        objs.sort(key=lambda o: (o.name != o.ppd.synced, o.name))
        first = objs[0]
        if not first.ppd.key:
            first.ppd.key = idn.new_key()
        for o in objs[1:]:
            d = o.ppd
            if o.data == first.data:
                d.is_setup = False
                continue
            d.key = idn.new_key()
            d.synced = d.part = d.canvas = ""
            d.received = ""
            if not idn.sheet_of(o):     # a piece split off stays on its sheet, textures and all
                for k in idn.KINDS:
                    idn.set_image(o, k, None)
            own_material(o)


def own_material(obj):
    """A copy of the material this object shares with another one."""
    old = obj.ppd.material
    if old is None:
        return
    obj.ppd.material = old.copy()
    for s in obj.material_slots:
        if s.material == old:
            s.material = obj.ppd.material
    bands.make_own(obj)


def sync_all(copy=False):
    if not bpy.data.filepath or locked():
        return
    messages.clear()
    split_duplicates()
    for o in idn.objects():
        sync_object(o, copy)


def upgrade():
    """An old file: the file name comes off every name, and its textures and PSDs are copied
    to the new names (`KIND_<name>_k<key>.png`). The old files stay: another .blend may still
    use them; Clean Up offers them once nothing here does. Call only from an UNDO operator."""
    s = idn.scene_data()
    prefix = s.central
    if not prefix:
        return
    for o in idn.objects():
        old = o.name
        o.name = idn.strip_prefix(old, prefix)
        o.ppd.synced = o.name
        # an old Save As kept the keys: the .blend that upgraded first owns these names
        mine = [idn.abspath(idn.image(o, k)) for k in idn.KINDS if idn.image(o, k)]
        taken = [p for p in [idn.tex_path(o, k) for k in idn.KINDS] + [idn.psd_path(o)]
                 if os.path.isfile(p) and not any(m and same(m, p) for m in mine)]
        if taken:
            o.ppd.key, o.ppd.canvas = idn.new_key(), ""
            messages.append(f"{o.name}: another .blend already uses its key - it has a new "
                            "one (Send to iPad again)")
        psd = os.path.join(idn.tex_dir(), old + ".psd")
        if os.path.isfile(psd) and not os.path.isfile(idn.psd_path(o)):
            try:
                shutil.copy2(psd, idn.psd_path(o))
            except OSError as e:
                messages.append(f"{o.name}.psd: {e}")
    s.legacy_central, s.central = prefix, ""
    keep = list(messages)
    sync_all(copy=True)
    messages[:0] = keep


# ------------------------------------------------------------------ fork
def _outbox():
    try:
        from .pipeline import outbox
        return outbox()
    except Exception:
        return ""


def fork_plan(blend):
    """([(object, kind, image or None, src, dst)], {object: new key}) for a fork into .blend
    `blend`. Kind 'PSD' is a PSD beside the textures, 'SENT' one waiting for the iPad."""
    plan, keys = [], {}
    out = _outbox()
    for o in idn.objects():
        key = keys[o] = uuid.uuid4().hex
        for k in idn.KINDS:
            img = idn.image(o, k)
            if img is None or img.library is not None:
                continue
            src = idn.abspath(img)
            if (src and os.path.isfile(src)) or img.is_dirty or img.packed_file:
                plan.append((o, k, img, src, idn.tex_path(o, k, blend, key)))
        psd = idn.psd_path(o) if bpy.data.filepath else ""
        if psd and os.path.isfile(psd):
            plan.append((o, "PSD", None, psd, idn.psd_path(o, blend=blend, key=key)))
        sent = os.path.join(out, idn.canvas_name(o) + ".psd") if out else ""
        if sent and os.path.isfile(sent):
            plan.append((o, "SENT", None, sent, os.path.join(
                out, f"{idn.safe_part(o.name)}_k{key[:idn.KEY_LEN]}.psd")))
    return plan, keys


def plan_size(plan):
    total = 0
    for _o, _k, img, src, _dst in plan:
        if src and os.path.isfile(src):
            total += os.path.getsize(src)
        elif img is not None:
            total += 60_000_000                 # about what an 8K PNG takes
    return total


def fork(blend, plan, keys):
    """Every set-up object gets a new key, and its textures and PSDs are copied to the new
    names beside .blend `blend` - nothing of the original is touched. Returns what `unfork`
    needs to put this session back (for Save Copy). Raises with nothing changed when a copy
    fails. Call only from an UNDO operator, inside `paused()`."""
    done = []
    try:
        for _o, _k, img, src, dst in plan:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if img is not None and (img.is_dirty or img.packed_file or not os.path.isfile(src)):
                img.save(filepath=dst, save_copy=True)     # paint not saved yet goes too
            else:
                shutil.copy2(src, dst)
            done.append(dst)
    except Exception:
        for p in done:
            try:
                os.remove(p)
            except OSError:
                pass
        raise
    s = idn.scene_data()
    undo = {"home": s.central_path, "seen": s.keys_seen, "tex": s.tex_folder,
            "objects": [], "images": []}
    s.tex_folder = ""                           # the copies sit beside the new .blend
    s.keys_seen = " ".join(keys.values())       # the old keys are the original's
    for o, key in keys.items():
        d = o.ppd
        undo["objects"].append((o, d.key, d.canvas))
        d.key, d.canvas = key, ""
    for _o, _k, img, _src, dst in plan:
        if img is None:
            continue
        undo["images"].append((img, img.filepath, img.name))
        if img.packed_file:
            img.unpack(method='REMOVE')
        img.filepath = idn.relpath(dst)     # Save As rebases it next to the new .blend
        img.name = os.path.basename(dst)
    s.central_path = blend
    return undo


def unfork(undo):
    """Save Copy: this session stays the original (the copies on disk belong to the copy)."""
    for o, key, canvas in undo["objects"]:
        o.ppd.key, o.ppd.canvas = key, canvas
    for img, path, name in undo["images"]:
        img.filepath = path
        img.name = name
    s = idn.scene_data()
    s.central_path, s.keys_seen = undo["home"], undo["seen"]
    s.tex_folder = undo.get("tex", s.tex_folder)


def share(blend):
    """Save As "Use This File's Textures": .blend `blend` keeps the keys and paints into this
    file's textures and PSDs where they are - nothing is copied or moved. Saved into another
    folder, it remembers this textures folder relative to its own (so another drive letter
    still finds it). Returns what `unshare` needs (for Save Copy). Raises OSError, nothing
    changed, when the textures folder cannot be written. Call only from an UNDO
    operator, inside `paused()`."""
    s = idn.scene_data()
    undo = {"home": s.central_path, "seen": s.keys_seen, "tex": s.tex_folder,
            "record": _record_shared(blend)}
    folder = idn.tex_dir()
    if same(folder, idn.tex_dir(blend)):
        s.tex_folder = ""
    else:
        try:
            s.tex_folder = os.path.relpath(folder, os.path.dirname(blend))
        except ValueError:                      # another drive
            s.tex_folder = folder
    s.central_path = blend                      # its home: it is not locked
    return undo


def unshare(undo, failed=False):
    """This session stays the original. failed: nothing was saved, so nothing is shared."""
    s = idn.scene_data()
    if failed:
        try:
            _write_shared(*undo["record"])
        except OSError:
            pass                    # left as shared: only means no moving, no cleaning up
    s.central_path, s.keys_seen, s.tex_folder = undo["home"], undo["seen"], undo["tex"]


# ------------------------------------------------------------------ checking
def problems():
    """(object name or '', text) of everything Check All Links corrects or reports."""
    if locked():
        return [("", f"{LOCK_MESSAGE} (the other: {home()})")]
    out = []
    if legacy():
        out.append(("", f"Names start with the file name '{idn.scene_data().central}': "
                        "Check All Links takes it off (the textures are copied)"))
    seen = {}
    for o in idn.objects():
        d = o.ppd
        if d.material is None:
            out.append((o.name, "no material"))
        else:
            if d.material.name != "MAT_" + o.name:
                out.append((o.name, f"material is named {d.material.name}"))
            if d.material in seen:
                out.append((o.name, f"shares its material with {seen[d.material]}"))
            seen[d.material] = o.name
            if d.material not in [s.material for s in o.material_slots]:
                out.append((o.name, "its material is not on the object"))
            n = material.foreign_faces(o)
            if n:
                out.append((o.name, f"{n} faces show another material"))
            for k in idn.KINDS:
                n = d.material.node_tree.nodes.get(material.node_name(k))
                if n is None:
                    out.append((o.name, f"no PPD_{k} node in the material"))
                elif n.image != idn.image(o, k):
                    out.append((o.name, f"{k} is not on its material node"))
        for k in idn.KINDS:
            img = idn.image(o, k)
            if img is None:
                if os.path.isfile(idn.tex_path(o, k)):
                    out.append((o.name, f"{k} file is not linked"))
                continue
            p = idn.abspath(img)
            if not p or not os.path.isfile(p):
                out.append((o.name, f"{k} file is missing"))
            elif not same(p, idn.tex_path(o, k)):
                out.append((o.name, f"{k} file is elsewhere"))
            elif tuple(img.size) != (idn.SIZE, idn.SIZE):
                out.append((o.name, f"{k} is {img.size[0]}x{img.size[1]}, not 8K"))
        out += [(o.name, t) for t in bands.problems(o)]
        why = idn.original_problem(o)
        if why and (d.original is not None or len(o.data.polygons)):
            out.append((o.name, why))
    return out


def check_and_fix():
    """Returns (number corrected, what is left)."""
    before = problems()
    if locked():
        return 0, before
    adopt_home()
    seen = set()
    for o in idn.objects():
        if o.ppd.material in seen:
            own_material(o)
        if o.ppd.material is not None:
            seen.add(o.ppd.material)
    notes = []
    if legacy():
        upgrade()
        notes = [("", m) for m in messages]
    else:
        sync_all()
    for o in idn.objects():
        idn.fetch_original(o, bpy.context.scene)       # empty or gone: the mesh covering it
        material.faces_onto_own(o)      # a face on another material shows none of ours
        try:
            bands.fix(o)
        except RuntimeError as e:
            messages.append(str(e))
        for k in idn.KINDS:
            img = idn.image(o, k)
            if img is not None and os.path.isfile(idn.abspath(img)):
                img.reload()
                if tuple(img.size) != (idn.SIZE, idn.SIZE) and img.size[0]:
                    to_8k(img)
    left = problems()
    return max(0, len(before) - len(left)), left + notes


def to_8k(img):
    """The image and its file, scaled to 8192 x 8192 (one previous copy kept)."""
    path = idn.abspath(img)
    scale_file(path, path + ".part.png", img.colorspace_settings.name)
    set_aside(path)
    os.replace(path + ".part.png", path)
    img.reload()


def scale_file(src, dst, space):
    """`src` as an 8K PNG at `dst`."""
    work = bpy.data.images.load(src, check_existing=False)
    try:
        work.colorspace_settings.name = space
        work.scale(idn.SIZE, idn.SIZE)
        work.filepath_raw, work.file_format = dst, 'PNG'
        work.save()
    finally:
        bpy.data.images.remove(work)


# ------------------------------------------------------------------ watching
def _needs_sync():
    keys = set()
    lost = {os.path.normcase(os.path.abspath(p)) for p in _moved.values()}
    for o in idn.objects():
        d = o.ppd
        if d.synced != o.name or d.key in keys:
            return True
        keys.add(d.key)
        if lost:                # an undo of F2 put the old paths back
            for k in idn.KINDS:
                img = idn.image(o, k)
                p = idn.abspath(img) if img else ""
                if p and os.path.normcase(os.path.abspath(p)) in lost \
                        and not os.path.isfile(p) and find_file(o, k, img):
                    return True
    return False


def undo_push(message):
    """A timer changed the file: record it as an undo step. Data changed outside undo leaves
    Blender's undo history pointing at old data, and Undo / Redo can then crash."""
    if bpy.app.background:
        return
    wm = bpy.context.window_manager
    win = wm.windows[0] if wm is not None and len(wm.windows) else None
    if win is None:
        return
    try:
        with bpy.context.temp_override(window=win, screen=win.screen):
            bpy.ops.ed.undo_push(message=message)
    except Exception:
        traceback.print_exc()


def _busy():
    wm = bpy.context.window_manager
    return wm is None or any(
        m.bl_idname.startswith(("TRANSFORM_OT", "SCULPT_OT", "PAINT_OT", "OBJECT_OT"))
        for w in wm.windows for m in w.modal_operators)


def _tick():
    try:
        if _paused or not bpy.data.filepath or legacy() or locked() or _busy():
            return INTERVAL
        if _needs_sync():
            sync_all()      # renames and copies only: it never deletes data
    except Exception:
        traceback.print_exc()
    return INTERVAL


@persistent
def _on_depsgraph(scene, depsgraph):
    """Lights added, removed or hidden: the shaders' light count follows. Only node values
    change here - nothing is created or deleted."""
    if _paused or not any(u.id.original.bl_rna.identifier in ("Object", "Light")
                          for u in depsgraph.updates if u.id is not None):
        return
    try:
        bands.write_lights(scene)
    except Exception:
        traceback.print_exc()


@persistent
def _on_load(*_):
    _moved.clear()
    messages.clear()
    idn.forget_projects()


def register():
    bpy.app.handlers.load_post.append(_on_load)
    bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph)
    if not idn.CUSTOMER:        # the customer's textures are packed: nothing to rename
        bpy.app.timers.register(_tick, first_interval=INTERVAL, persistent=True)


def unregister():
    for h, f in ((bpy.app.handlers.load_post, _on_load),
                 (bpy.app.handlers.depsgraph_update_post, _on_depsgraph)):
        if f in h:
            h.remove(f)
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
