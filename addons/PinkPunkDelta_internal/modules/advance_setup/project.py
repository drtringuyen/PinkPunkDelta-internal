"""Advance Setup: the project folder and its sheets.

<project>/                      ppd_project.json, the master .blend (the rig), the sheets' PSDs
  00.HighMesh/                  high-poly sources and their textures, linked by working files
  01.Bake/                      working files; _handoff/ is what they and the master hand over
  02.FinalTextures/<sheet>/     ALB_ / NOR_ / SHD_ / TEX_<sheet>.png and sheet.json

A sheet is one PSD and one texture set, painted by one working file (its owner). sheet.json
beside the textures says which pieces are on it and where its PSD is: the working file writes
it, the master reads it and keeps a copy (scene ppd.sheets) - also for Relink. Every path is
relative to the project folder, so the project works from any drive letter."""
import getpass
import json
import os
import re
import shutil
import socket
import time
import uuid

import bpy

from ... import identity as idn
from ... import material

HIGH = "00.HighMesh"
BAKE = "01.Bake"
FINAL = idn.FINAL_TEXTURES
HANDOFF = "_handoff"
SHEET_JSON = "sheet.json"


# ------------------------------------------------------------------ files
def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {} if default is None else default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def who():
    try:
        user = getpass.getuser()
    except Exception:
        user = "someone"
    return f"{user}@{socket.gethostname()}"


def rel_to_project(path):
    """path relative to the project folder; also outside it (../..), '' on another drive."""
    root = idn.project_root()
    if not root or not path:
        return ""
    try:
        return os.path.relpath(os.path.abspath(path), root).replace("\\", "/")
    except ValueError:
        return ""


# ------------------------------------------------------------------ the project
def config():
    root = idn.project_root()
    return read_json(os.path.join(root, idn.PROJECT_FILE)) if root else {}


def create(root, name, master, export=""):
    """Make `root` a project: its folders and ppd_project.json. `master`: the master .blend's
    file name; `export`: where Export writes, relative to root."""
    for sub in (HIGH, os.path.join(HIGH, "textures"), BAKE, FINAL):
        os.makedirs(os.path.join(root, sub), exist_ok=True)
    path = os.path.join(root, idn.PROJECT_FILE)
    data = read_json(path)
    data.update({"name": name, "master": master, "version": 1})
    if export:
        data["export"] = export
    data.setdefault("export", "")
    write_json(path, data)
    idn.forget_projects()
    return path


def master_path():
    c = config()
    return idn.project_abs(c.get("master", "")) if c.get("master") else ""


def asset_name():
    c = config()
    return c.get("name") or os.path.splitext(c.get("master", "Asset"))[0]


def role():
    """'MASTER', 'WORK' or '' (not in a project)."""
    if not idn.in_project():
        return ""
    return 'MASTER' if idn.is_master() else 'WORK'


def this_rel():
    return idn.project_rel(bpy.data.filepath)


def work_files():
    """The project's working files (project-relative), from 01.Bake."""
    root = idn.project_root()
    d = os.path.join(root, BAKE)
    if not root or not os.path.isdir(d):
        return []
    return sorted(f"{BAKE}/{e.name}" for e in os.scandir(d)
                  if e.is_file() and e.name.lower().endswith(".blend"))


def handoff_dir():
    return os.path.join(idn.project_root(), BAKE, HANDOFF)


def _stem(rel):
    return os.path.splitext(os.path.basename(rel))[0]


def back_paths(work_rel):
    """What a working file sends back to the master: (.blend, .json)."""
    base = os.path.join(handoff_dir(), _stem(work_rel) + ".back")
    return base + ".blend", base + ".json"


def out_paths(work_rel):
    """What the master sends out to a working file: (.blend, .json)."""
    base = os.path.join(handoff_dir(), _stem(work_rel) + ".out")
    return base + ".blend", base + ".json"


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
    from ..livelink import core, server as srv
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
        item, problem = srv.unpack_psd(os.path.splitext(os.path.basename(path))[0], data,
                                       lambda ext: os.path.join(stage, uuid.uuid4().hex + ext),
                                       visible_only=not idn.scene_data().unpack_all_layers)
        if problem:
            raise RuntimeError(problem)
        msg = core.deliver(obj, item)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    if os.path.normcase(os.path.abspath(path)) == os.path.normcase(idn.project_abs(sh.psd)):
        mark_unpacked(sh)
    return msg


def psd_key(path):
    """The key in a PSD's UV layer name ('' when none)."""
    from ..livelink import server as srv
    try:
        with open(path, "rb") as f:
            return srv.uv_key(f.read())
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
    from ..livelink import prepare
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
# copied byte for byte (livelink/psd_edit), so Photoshop's and Affinity's extras stay.
#
# sheet.json remembers, as file times: 'packed' (the PSD, each texture and the Procreate PSD
# at the last Pack) and 'unpacked_png' (each texture when a PSD was last unpacked into it),
# so the panel only compares a few file times to say 'not packed'.
PACK_TOLERANCE = 3          # 0-255: less than this is rounding, not painting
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
    from ..livelink import core, watch
    names = {o.name for o in _sheet_pieces(sh)}
    try:
        root = core.watch_folder()
    except OSError:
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
                o = core.find_object(n)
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
    from ..livelink import prepare, psd_edit, watch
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
            canon = psd_edit.Raw(f.read())
        if canon.W != idn.SIZE:
            canon = canon.scaled(idn.SIZE)
    if proc is not None:
        with open(proc[1], "rb") as f:
            raw = psd_edit.Raw(f.read())
        notes.append(f"Base: {os.path.basename(proc[1])} from Procreate "
                     f"({time.strftime('%H:%M', time.localtime(proc[0]))})")
        if raw.W != idn.SIZE:
            notes.append(f"Scaled from {_size(raw.W)} to {_size(idn.SIZE)}")
            raw = raw.scaled(idn.SIZE)
        if canon is not None:           # groups the iPad did not get (PSD Layers off)
            for k in canon.kinds():
                if raw.group(k) is None:
                    raw.add_group(k, canon.take_group(k))
                    notes.append(f"{k}: kept from {sh.psd} (not sent to the iPad)")
        changed = True
        in_blender = os.path.basename(os.path.dirname(proc[1])) == watch.RECEIVED or \
            watch.received(proc[1])
    else:
        raw, changed, in_blender = canon, False, was_unpacked
    kinds = [k for k in st["blender"] if os.path.isfile(idn.sheet_tex_path(sh, k))]
    if kinds:
        data = raw.to_bytes()
        name = "Blender " + time.strftime("%d.%m %H:%M")
        visible_only = not idn.scene_data().unpack_all_layers
        for k in kinds:
            now = prepare.pixels_of(idn.sheet_tex_path(sh, k), idn.colorspace(k), raw.W)
            before = psd_edit.flat(data, k, visible_only) if raw.group(k) else None
            if before is None:
                layer = psd_edit.pixel_layer(k, now)
                raw.add_group(k, psd_edit.group_records(k, [layer], visible=k != "NOR"))
                notes.append(f"{k}: a new group from Blender's texture")
                changed = True
                continue
            layer, share = psd_edit.changed_layer(name, now, before, PACK_TOLERANCE)
            if layer is None:
                notes.append(f"{k}: same as in the PSD")
            else:
                raw.add_on_top(k, layer)
                notes.append(f"{k}: layer '{name}' on top ({share:.1%} of the pixels)")
                changed = True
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
def write_high(obj):
    """A high-poly source written to 00.HighMesh/<name>.blend, its textures to
    00.HighMesh/textures (obj's images point there now). Returns the .blend."""
    root = idn.project_root()
    if not root or obj.library is not None or obj.type != 'MESH':
        raise RuntimeError("Only a local mesh of a project file")
    lib = os.path.join(root, HIGH, idn.safe_part(obj.name) + ".blend")
    tex = os.path.join(root, HIGH, "textures")
    os.makedirs(tex, exist_ok=True)
    for img in _images(obj):        # the library's textures live beside it
        if img.packed_file is not None:     # packed: written out, the library stays light
            fname = idn.safe_part(os.path.splitext(img.name)[0]) + "." + (
                img.file_format.lower().replace("jpeg", "jpg") or "png")
            dst = os.path.join(tex, fname)
            if not os.path.isfile(dst):
                with open(dst, "wb") as f:
                    f.write(img.packed_file.data)
            img.unpack(method='REMOVE')
            img.filepath = bpy.path.relpath(dst)
            continue
        src = idn.abspath(img)
        if src and os.path.isfile(src):
            dst = os.path.join(tex, os.path.basename(src))
            if not os.path.isfile(dst):
                shutil.copy2(src, dst)
            img.filepath = bpy.path.relpath(dst)
    bpy.data.libraries.write(lib, {obj}, path_remap='RELATIVE_ALL', fake_user=False)
    return lib


def _images(obj):
    return {n.image for s in obj.material_slots if s.material and s.material.node_tree
            for n in s.material.node_tree.nodes
            if n.type == 'TEX_IMAGE' and n.image and n.image.source == 'FILE'}


def externalize(obj):
    """Move a high-poly source to 00.HighMesh/<name>.blend (with its textures in
    00.HighMesh/textures) and link it back: the working file gets light, the bake appends
    it for as long as it runs. Pieces baking from it keep it as their Original."""
    images = _images(obj)
    lib = write_high(obj)
    name = obj.name
    users = [o for o in idn.objects() if o.ppd.original == obj]
    colls = list(obj.users_collection)
    mesh, mats = obj.data, [s.material for s in obj.material_slots if s.material]
    bpy.data.objects.remove(obj)
    if mesh.users == 0:
        bpy.data.meshes.remove(mesh)
    for m in mats:
        if m.users == 0:
            bpy.data.materials.remove(m)
    for img in images:
        if img.users == 0:
            bpy.data.images.remove(img)
    with bpy.data.libraries.load(lib, link=True, relative=True) as (src, dst):
        dst.objects = [name]
    linked = dst.objects[0]
    for c in colls or [bpy.context.scene.collection]:
        c.objects.link(linked)
    for o in users:
        o.ppd.original = linked
    return lib, linked


def high_lib(obj):
    """The 00.HighMesh .blend obj is linked from, '' when it is local or linked from elsewhere."""
    lib = getattr(obj, "library", None)
    root = idn.project_root()
    if lib is None or not root:
        return ""
    path = os.path.normpath(bpy.path.abspath(lib.filepath))
    high = os.path.normcase(os.path.join(root, HIGH))
    return path if os.path.normcase(os.path.dirname(path)) == high else ""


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
    lib = obj.library
    users = [o for o in idn.objects() if o.ppd.original == obj]
    where = {img.name: idn.abspath(img) for img in _images(obj)}   # read beside the library
    local = obj.make_local()
    for o in users:
        o.ppd.original = local
    others = [o for o in bpy.data.objects if o.library == lib]
    if not others:          # the library held only this source: all of it becomes local
        for ids in _id_collections():
            for i in list(ids):
                if i.library == lib:
                    i.make_local()
    else:                   # the library is shared: only what this source uses
        if local.data is not None and local.data.library is not None:
            local.data = local.data.make_local()
        for s in local.material_slots:
            if s.material is not None and s.material.library is not None:
                s.material = s.material.make_local()
        for img in _images(local):
            if img.library is not None:
                img.make_local()
    for img in _images(local):      # a texture keeps pointing where the library had it
        src = where.get(img.name)
        if img.library is None and src and img.packed_file is None:
            img.filepath = idn.relpath(src)
    if not any(i.library == lib for ids in _id_collections() for i in ids):
        bpy.data.libraries.remove(lib)
    return local


def _id_collections():
    for attr in dir(bpy.data):
        ids = getattr(bpy.data, attr, None)
        if isinstance(ids, bpy.types.bpy_prop_collection) and attr not in ("libraries",
                                                                            "window_managers",
                                                                            "screens",
                                                                            "workspaces"):
            if len(ids) and isinstance(ids[0], bpy.types.ID):
                yield ids
