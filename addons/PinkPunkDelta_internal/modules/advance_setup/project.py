"""Advance Setup: the project folder and its sheets.

<project>/                      ppd_project.json, the master .blend (the rig), the sheets' PSDs
  00.HighMesh/                  high-poly sources and their textures, linked by working files
  01.Bake/                      working files; _handoff/ is what they and the master hand over
  02.FinalTextures/<sheet>/     ALB_ / NOR_ / SHD_ / TEX_<sheet>.png and sheet.json

The folder, the roles and the hand-off paths are pipekit's (pipeline.LAYOUT, a handoff
Layout); packing a PSD is pipekit.texsheet's. What is Pink Punk Delta's own: the sheets.

A sheet is one PSD and one texture set, painted by one working file (its owner). sheet.json
beside the textures says which pieces are on it and where its PSD is: the working file writes
it, the master reads it and keeps a copy (scene ppd.sheets) - also for Relink. Every path is
relative to the project folder, so the project works from any drive letter."""
import os
import re
import shutil
import time
import uuid

import bpy

from ... import identity as idn
from ... import material
from ...pipeline import LAYOUT, STACK
from ...pipekit.core import hooks
from ...pipekit.core.files import read_json, write_json, who        # noqa: F401 (used here)
from ...pipekit.handoff import blendio, sources
from ...pipekit.texsheet import pack as tpack

HIGH = LAYOUT.high
BAKE = LAYOUT.work
FINAL = idn.FINAL_TEXTURES
HANDOFF = LAYOUT.handoff
SHEET_JSON = "sheet.json"
rel_to_project = LAYOUT.rel_any


# ------------------------------------------------------------------ the project
config = LAYOUT.config
master_path = LAYOUT.master_path
role = LAYOUT.role
this_rel = LAYOUT.this_rel
work_files = LAYOUT.work_files
handoff_dir = LAYOUT.handoff_dir
back_paths = LAYOUT.back_paths
out_paths = LAYOUT.out_paths
_stem = LAYOUT.stem


def create(root, name, master, export=""):
    """Make `root` a project: its folders and ppd_project.json. `master`: the master .blend's
    file name; `export`: where Export writes, relative to root."""
    os.makedirs(os.path.join(root, FINAL), exist_ok=True)
    old = read_json(os.path.join(root, idn.PROJECT_FILE))
    return LAYOUT.create(root, name, master, export=export or old.get("export", ""))


def asset_name():
    c = config()
    return c.get("name") or os.path.splitext(c.get("master", "Asset"))[0]


# ------------------------------------------------------------------ sheets
def _label_taken(label):
    if any(s.label.casefold() == label.casefold() for s in idn.scene_data().sheets):
        return True
    js = os.path.join(idn.project_abs(f"{FINAL}/{label}"), SHEET_JSON)
    return os.path.isfile(js)       # another working file's sheet already lives there


def unique_label(label):
    base = idn.safe_part(label)
    out, n = base, 2
    while _label_taken(out):
        out = f"{base}_{n}"
        n += 1
    return out


def new_sheet(label, owner=None):
    """A new sheet in this file's list, owned by `owner` (default: this file)."""
    label = unique_label(label)
    sh = idn.scene_data().sheets.add()
    sh.sid = uuid.uuid4().hex
    sh.label = label
    sh.folder = f"{FINAL}/{label}"
    sh.psd = f"{label}.psd"
    sh.owner = this_rel() if owner is None else owner
    os.makedirs(idn.project_abs(sh.folder), exist_ok=True)
    return sh


def sheet_json_path(sh):
    return os.path.join(idn.project_abs(sh.folder), SHEET_JSON)


def sheet_dict(sh):
    return {"sid": sh.sid, "label": sh.label, "folder": sh.folder, "psd": sh.psd,
            "owner": sh.owner,
            "pieces": [{"key": o.ppd.key, "name": o.name}
                       for o in idn.objects() if o.ppd.sheet == sh.sid]}


def read_sheet(sh):
    return read_json(sheet_json_path(sh))


def write_sheet(sh, **extra):
    """sheet.json from this file's view of the sheet. What only the json holds (who checked
    the PSD out, when it was last unpacked) stays; a master's empty piece list never
    replaces the owner's."""
    path = sheet_json_path(sh)
    data = read_json(path)
    new = sheet_dict(sh)
    if not idn.owns_sheet(sh) and data.get("pieces"):
        new.pop("pieces")
    data.update(new)
    data.update(extra)
    data["updated"] = time.time()
    write_json(path, data)
    _cache.pop(sh.sid, None)
    return data


def take_sheet(d):
    """A sheet's record (sheet.json or a Send Back) into this file's list. Returns it."""
    sh = idn.sheet_by_id(d.get("sid", ""))
    if sh is None:
        sh = idn.scene_data().sheets.add()
        sh.sid = d["sid"]
    for k in ("label", "folder", "psd", "owner"):
        if d.get(k) and getattr(sh, k) != d[k]:
            setattr(sh, k, d[k])
    return sh


def scan_sheets():
    """Every sheet.json in 02.FinalTextures into this file's list. Returns how many."""
    d = idn.project_abs(FINAL)
    n = 0
    if not d or not os.path.isdir(d):
        return 0
    for e in os.scandir(d):
        js = os.path.join(e.path, SHEET_JSON)
        if e.is_dir() and os.path.isfile(js):
            data = read_json(js)
            if data.get("sid"):
                data["folder"] = rel_to_project(e.path) or data.get("folder", "")
                take_sheet(data)
                n += 1
    return n


def remove_sheet(sh):
    s = idn.scene_data()
    for i, x in enumerate(s.sheets):
        if x.sid == sh.sid:
            s.sheets.remove(i)
            return


_cache = {}         # sid -> (time read, sheet.json): the panel draws often


def sheet_info(sh, ttl=2.0):
    hit = _cache.get(sh.sid)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    data = read_sheet(sh)
    _cache[sh.sid] = (time.time(), data)
    return data


def forget_cache():
    _cache.clear()


# ------------------------------------------------------------------ pieces and their images
def show_sheet(obj):
    """obj's four images: the sheet's files (one image per file, shared by the pieces)."""
    sh = idn.sheet_of(obj)
    if sh is None:
        return
    for kind in idn.KINDS:
        path = idn.sheet_tex_path(sh, kind)
        if not os.path.isfile(path):
            continue
        img = None
        for i in bpy.data.images:
            if i.source == 'FILE' and i.library is None and idn.abspath(i) and \
                    os.path.normcase(idn.abspath(i)) == os.path.normcase(os.path.normpath(path)):
                img = i
                break
        if img is None:
            img = bpy.data.images.load(path, check_existing=True)
        img.filepath = idn.relpath(path)
        img.name = os.path.basename(path)
        img.colorspace_settings.name = idn.colorspace(kind)
        idn.set_image(obj, kind, img)
    material.ensure(obj)
    material.show_images(obj)


def assign(objs, sh, take_textures=True):
    """objs onto sheet sh. With take_textures, a sheet without files yet takes the first
    object's current textures (copied, never moved: another .blend may use them)."""
    folder = idn.project_abs(sh.folder)
    os.makedirs(folder, exist_ok=True)
    if take_textures and objs:
        for kind in idn.KINDS:
            dst = idn.sheet_tex_path(sh, kind)
            img = idn.image(objs[0], kind)
            src = idn.abspath(img) if img else ""
            if not os.path.isfile(dst) and src and os.path.isfile(src):
                shutil.copy2(src, dst)
    for o in objs:
        o.ppd.sheet = sh.sid
        if not o.ppd.key:
            o.ppd.key = idn.new_key()
    for o in objs:
        show_sheet(o)
    write_sheet(sh)


# ------------------------------------------------------------------ the sheet's PSD
CONFLICT_RE = r"^{stem}\s*(\(\d+\)|-\s*conflict.*|\s+\d+)$"


def psd_conflicts(sh):
    """Copies Google Drive (or a second save) made beside the PSD: 'Box (1).psd'."""
    path = idn.project_abs(sh.psd)
    d, stem = os.path.dirname(path), os.path.splitext(os.path.basename(path))[0]
    if not os.path.isdir(d):
        return []
    rx = re.compile(CONFLICT_RE.format(stem=re.escape(stem)), re.I)
    return [e.name for e in os.scandir(d) if e.name.lower().endswith(".psd")
            and rx.match(os.path.splitext(e.name)[0])]


def psd_state(sh):
    """(exists, changed since its last unpack, checked out by or '')."""
    path = idn.project_abs(sh.psd)
    info = sheet_info(sh)
    out = info.get("checked_out") or {}
    if not os.path.isfile(path):
        return False, False, out.get("by", "")
    mtime = os.path.getmtime(path)
    changed = mtime > float(info.get("unpacked", 0)) + 1.0 and \
        time.time() - mtime > 2.0            # Photoshop may still be writing it
    return True, changed, out.get("by", "")


def check_out(sh):
    write_sheet(sh, checked_out={"by": who(), "time": time.time()})


def release(sh):
    data = read_sheet(sh)
    data.pop("checked_out", None)
    write_json(sheet_json_path(sh), data)
    _cache.pop(sh.sid, None)


def mark_unpacked(sh):
    path = idn.project_abs(sh.psd)
    stamp = os.path.getmtime(path) if os.path.isfile(path) else time.time()
    write_sheet(sh, unpacked=stamp)


def unpack_psd(path, sh):
    """The PSD at `path` onto sheet sh (its first piece in this file). Returns the message."""
    from ... import psdsheet
    pieces = [o for o in idn.objects() if o.ppd.sheet == sh.sid]
    if not pieces:
        raise RuntimeError(f"No piece of sheet '{sh.label}' in this file")
    obj = sorted(pieces, key=lambda o: o.name)[0]
    why = idn.sheet_problem(obj)
    if why:
        raise RuntimeError(why)
    with open(path, "rb") as f:
        data = f.read()
    stage = os.path.join(bpy.app.tempdir or os.environ.get("TEMP", "."), "ppd_unpack")
    os.makedirs(stage, exist_ok=True)
    try:
        item, problem = STACK.unpack(os.path.splitext(os.path.basename(path))[0], data,
                                     lambda ext: os.path.join(stage, uuid.uuid4().hex + ext),
                                     visible_only=not idn.scene_data().unpack_all_layers)
        if problem:
            raise RuntimeError(problem)
        msg = psdsheet.deliver(obj, item)
        hooks.call("livelink.log", msg, default=None)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    if os.path.normcase(os.path.abspath(path)) == os.path.normcase(idn.project_abs(sh.psd)):
        mark_unpacked(sh)
    return msg


def psd_key(path):
    """The key in a PSD's UV layer name ('' when none)."""
    try:
        with open(path, "rb") as f:
            return STACK.key_of(f.read())
    except OSError:
        return ""


def guess_sheet(path):
    """The sheet a PSD is for: its UV layer's key, else its file name."""
    key = psd_key(path)
    sheets = list(idn.scene_data().sheets)
    if key:
        for sh in sheets:
            if sh.sid.startswith(key):
                return sh, "its UV layer"
    stem = idn.key_in(os.path.basename(path))
    name = re.sub(r"_k[0-9a-f]{6,}$", "", os.path.splitext(os.path.basename(path))[0], flags=re.I)
    for sh in sheets:
        if (stem and sh.sid.startswith(stem)) or sh.label.casefold() == name.casefold():
            return sh, "its file name"
    return None, ""


def build_psd(sh, size=idn.SIZE):
    """The sheet's PSD from its textures now (every layer, full detail), for Photoshop."""
    from ... import psdsheet as prepare
    pieces = [o for o in idn.objects() if o.ppd.sheet == sh.sid]
    if not pieces:
        raise RuntimeError(f"No piece of sheet '{sh.label}' in this file")
    path = idn.project_abs(sh.psd)
    prepare.prepare(sorted(pieces, key=lambda o: o.name)[0], path, size, None)
    mark_unpacked(sh)       # nothing to unpack from a PSD made from the textures
    _stamp_packed(sh)       # nor anything to pack
    return path


# ------------------------------------------------------------------ Pack
# Pack brings the sheet's PSD up to date before it goes out (Send, Open PSD), by hand only:
# the newest PSD from Procreate becomes the base when there is one, and what Blender painted
# or baked since goes on top of each group as a layer of the changed pixels. Layers are
# copied byte for byte (pipekit.psd.edit), so Photoshop's and Affinity's extras stay.
#
# sheet.json remembers, as file times: 'packed' (the PSD, each texture and the Procreate PSD
# at the last Pack) and 'unpacked_png' (each texture when a PSD was last unpacked into it),
# so the panel only compares a few file times to say 'not packed'.
PACK_TOLERANCE = tpack.TOLERANCE
_pack_cache = {}            # sid -> (time, state)


def _size(px):
    return f"{px // 1024}K" if px >= 1024 else f"{px} px"


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _sheet_pieces(sh):
    return sorted((o for o in idn.objects() if o.ppd.sheet == sh.sid), key=lambda o: o.name)


def procreate_psds(sh):
    """[(time, path)] of the sheet's PSDs saved by Procreate: waiting in PPD_Procreate or
    kept in its Received folder. Matched by file name, as the watcher does."""
    from ...pipekit.devicelink import watch
    names = {o.name for o in _sheet_pieces(sh)}
    try:
        root = hooks.call("livelink.folder", default="")
    except OSError:
        return []
    if not root:
        return []
    out = []
    for d in (root, os.path.join(root, watch.RECEIVED)):
        if not os.path.isdir(d):
            continue
        for e in os.scandir(d):
            if not e.is_file() or not e.name.lower().endswith(".psd") or \
                    e.name.startswith((".", "~")):
                continue
            stem = os.path.splitext(e.name)[0]
            for n in watch.names_of(stem):
                o = hooks.call("livelink.find", n)
                if o is not None and o.name in names:
                    out.append((e.stat().st_mtime, e.path))
                    break
    return out


def dirty_kinds(sh):
    """Textures painted in Blender and not saved yet (Pack saves them first)."""
    pieces = _sheet_pieces(sh)
    if not pieces:
        return []
    return [k for k in idn.KINDS if (img := idn.image(pieces[0], k)) is not None
            and img.is_dirty]


def pack_state(sh, fresh=False):
    """What changed since the last Pack - only file times, looked up at most every 2 s:
    blender   textures changed in Blender (painted and saved, or baked), not from a PSD
    procreate (time, path) of a newer PSD from Procreate, or None
    psd_new   the sheet's PSD was saved (Photoshop / Affinity) since the last Pack
    dirty     textures painted and not saved yet
    stale     any of these"""
    hit = _pack_cache.get(sh.sid)
    if not fresh and hit and time.time() - hit[0] < 2.0:
        st = dict(hit[1])
    else:
        info = read_sheet(sh)
        packed = info.get("packed") or {}
        unpacked = info.get("unpacked_png") or {}
        psd = idn.project_abs(sh.psd)
        pm = _mtime(psd)
        blender = []
        for k in idn.KINDS:
            m = _mtime(idn.sheet_tex_path(sh, k))
            if m and m > max(packed.get("png", {}).get(k, 0), unpacked.get(k, 0)):
                blender.append(k)
        procs = [p for p in procreate_psds(sh) if time.time() - p[0] > 2.0]
        newest = max(procs) if procs else None
        seen = packed.get("procreate", 0) if packed else pm
        st = {"blender": blender, "packed": bool(packed), "psd_time": pm,
              "procreate": newest if newest and newest[0] > seen else None,
              "psd_new": bool(pm) and pm > (packed.get("psd") or info.get("unpacked", 0)) + 1}
        _pack_cache[sh.sid] = (time.time(), dict(st))
    st["dirty"] = dirty_kinds(sh)
    st["stale"] = bool(st["blender"] or st["procreate"] or st["dirty"])
    return st


def stale_lines(st):
    """What changed since the last Pack, in short lines for a dialog or the panel."""
    out = []
    if st["dirty"]:
        out.append("Painted in Blender, not saved: " + ", ".join(st["dirty"]))
    if st["blender"]:
        out.append("Changed in Blender: " + ", ".join(st["blender"]))
    if st["procreate"]:
        out.append(f"Newer from Procreate: {os.path.basename(st['procreate'][1])} "
                   f"({time.strftime('%H:%M', time.localtime(st['procreate'][0]))})")
    return out


def _stamp_packed(sh, procreate=None, **extra):
    info = read_sheet(sh)
    old = (info.get("packed") or {}).get("procreate", 0)
    newest = max(procreate_psds(sh), default=(0, ""))[0]
    write_sheet(sh, packed={
        "psd": _mtime(idn.project_abs(sh.psd)),
        "png": {k: _mtime(idn.sheet_tex_path(sh, k)) for k in idn.KINDS},
        "procreate": max(old, newest, procreate or 0)}, **extra)
    _pack_cache.pop(sh.sid, None)


def record_unpacked(sh, kinds):
    """These textures were just written from a PSD: not Blender's changes, for Pack."""
    d = dict(read_sheet(sh).get("unpacked_png") or {})
    for k in kinds:
        d[k] = _mtime(idn.sheet_tex_path(sh, k))
    write_sheet(sh, unpacked_png=d)
    _pack_cache.pop(sh.sid, None)


def pack(sh, base="AUTO"):
    """Packs the sheet's PSD (see above). base: AUTO (the newest), PROCREATE or PSD when both
    changed. Returns the notes, one per thing done."""
    from ... import links
    from ... import psdsheet as prepare
    from ...pipekit.devicelink import watch
    pieces = _sheet_pieces(sh)
    if not pieces:
        raise RuntimeError(f"No piece of sheet '{sh.label}' in this file")
    why = idn.sheet_problem(pieces[0])
    if why:
        raise RuntimeError(why)
    notes = []
    for k in dirty_kinds(sh):
        idn.image(pieces[0], k).save()
        notes.append(f"{k}: the painting saved")
    st = pack_state(sh, fresh=True)
    path = idn.project_abs(sh.psd)
    proc = st["procreate"]
    if proc is not None:
        if base == "PSD":
            proc = None
        elif base == "AUTO" and st["psd_new"] and st["psd_time"] > proc[0]:
            proc = None
            notes.append("Procreate's PSD is older than the PSD: the PSD kept")
    if proc is None and not os.path.isfile(path):
        build_psd(sh)
        return notes + [f"{sh.psd} made from the textures"]
    was_unpacked = not psd_state(sh)[1]
    canon = None
    if os.path.isfile(path):
        with open(path, "rb") as f:
            canon = STACK.raw(f.read())
        if canon.W != idn.SIZE:
            canon = canon.scaled(idn.SIZE)
    if proc is not None:
        with open(proc[1], "rb") as f:
            raw = STACK.raw(f.read())
        notes.append(f"Base: {os.path.basename(proc[1])} from Procreate "
                     f"({time.strftime('%H:%M', time.localtime(proc[0]))})")
        if raw.W != idn.SIZE:
            notes.append(f"Scaled from {_size(raw.W)} to {_size(idn.SIZE)}")
            raw = raw.scaled(idn.SIZE)
        for k in tpack.keep_missing(raw, canon):     # groups the iPad did not get (PSD Layers off)
            notes.append(f"{k}: kept from {sh.psd} (not sent to the iPad)")
        changed = True
        in_blender = os.path.basename(os.path.dirname(proc[1])) == watch.RECEIVED or \
            watch.received(proc[1])
    else:
        raw, changed, in_blender = canon, False, was_unpacked
    kinds = [k for k in st["blender"] if os.path.isfile(idn.sheet_tex_path(sh, k))]
    if kinds:
        more, did = tpack.layer_changes(
            STACK, raw, kinds,
            lambda k: prepare.pixels_of(idn.sheet_tex_path(sh, k), idn.colorspace(k), raw.W),
            "Blender " + time.strftime("%d.%m %H:%M"), PACK_TOLERANCE,
            visible_only=not idn.scene_data().unpack_all_layers)
        notes += more
        changed = changed or did
    if changed:
        out = raw.to_bytes()
        links.set_aside(path)
        with open(path + ".part", "wb") as f:
            f.write(out)
        os.replace(path + ".part", path)
        notes.append(f"{sh.psd} packed, the one before in _previous")
    else:
        notes.append("Up to date: nothing to pack")
    extra = {"unpacked": _mtime(path)} if in_blender else {}
    _stamp_packed(sh, proc[0] if proc else None, **extra)
    _cache.pop(sh.sid, None)
    return notes


# ------------------------------------------------------------------ high-poly sources
# pipekit.handoff.sources: a source in its own .blend in 00.HighMesh, linked back. The pieces
# baking from it (their Original) follow it.
def _followers(obj):
    return [o for o in idn.objects() if o.ppd.original == obj]


def _retarget(o, new):
    o.ppd.original = new


def write_high(obj):
    """A high-poly source written to 00.HighMesh/<name>.blend, its textures to
    00.HighMesh/textures (obj's images point there now). Returns the .blend."""
    from .transfer import FLOW
    return FLOW.write_high(obj)


def externalize(obj):
    """Move a high-poly source to 00.HighMesh/<name>.blend (with its textures in
    00.HighMesh/textures) and link it back: the working file gets light, the bake appends
    it for as long as it runs. Pieces baking from it keep it as their Original."""
    root = idn.project_root()
    if not root or obj.library is not None or obj.type != 'MESH':
        raise RuntimeError("Only a local mesh of a project file")
    lib = os.path.join(root, HIGH, idn.safe_part(obj.name) + ".blend")
    linked = sources.externalize(obj, lib, os.path.join(root, HIGH, "textures"),
                                 _followers, _retarget)
    return lib, linked


def high_lib(obj):
    """The 00.HighMesh .blend obj is linked from, '' when it is local or linked from elsewhere."""
    root = idn.project_root()
    return sources.library_in(obj, os.path.join(root, HIGH) if root else "")


def bring_back(obj):
    """The opposite of externalize: a high-poly source linked from 00.HighMesh becomes a local
    object again (appended), to edit or sculpt here. Pieces baking from it follow it; the
    library goes when nothing else uses it. 00.HighMesh/<name>.blend stays on disk (other
    files may link it): Move to 00.HighMesh again writes the edits back there."""
    path = high_lib(obj)
    if not path:
        raise RuntimeError("Only a high-poly source linked from 00.HighMesh")
    if not os.path.isfile(path):
        raise RuntimeError(f"{rel_to_project(path)} is missing")
    return sources.bring_back(obj, _followers, _retarget)


_id_collections = blendio.id_collections
