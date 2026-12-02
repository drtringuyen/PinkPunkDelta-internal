"""blender -b --factory-startup -P tools/phase0_convert.py -- <spec.json>

One old production .blend -> a working file of an Advance Setup project. The old file is only
OPENED: it is saved straight to its new place, its textures are copied (never moved), and any
file operation reaching into the old folder stops the script.

spec.json:
  root      the project folder (made a project here if it is none yet)
  name, master, export     for ppd_project.json
  src       the old .blend          dst   the working file (in root/01.Bake)
  old_dir   the old folder: read only
  collections {old: new}            objects {old: new}
  pieces    [{"obj": new name, "sheet": label}]     (set-up objects, after renaming)
  high      [new names]             the high-poly sources -> 00.HighMesh
  psd       {"old file in old_dir": "sheet label"}
  extra     {"old path in old_dir": "path in root"}  reference files, copied

Run again on a newer old file: a piece keeps the key its working file last sent back (by its
new name) and a sheet already in 02.FinalTextures (by label) is taken over, not made anew -
the master replaces those pieces instead of adding them twice. A sheet texture is replaced
only by a newer one (the replaced file goes to the sheet's _previous).
"""
import json
import os
import shutil
import sys

import bpy

ADDONS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "addons")
sys.path.insert(0, ADDONS)
spec = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
ROOT, OLD = os.path.normpath(spec["root"]), os.path.normpath(spec["old_dir"])


def inside(path, folder):
    path, folder = os.path.normcase(os.path.normpath(path)), os.path.normcase(folder)
    return path == folder or path.startswith(folder + os.sep)


def guard(fn, label):
    """Nothing that moves, renames or deletes may touch the old folder."""
    def wrapped(*a, **k):
        for p in a[:2]:
            if isinstance(p, (str, os.PathLike)) and inside(os.fspath(p), OLD):
                raise RuntimeError(f"{label} into the old folder refused: {p}")
        return fn(*a, **k)
    return wrapped


os.replace = guard(os.replace, "os.replace")
os.rename = guard(os.rename, "os.rename")
os.remove = guard(os.remove, "os.remove")
os.unlink = guard(os.unlink, "os.unlink")
shutil.move = guard(shutil.move, "shutil.move")
shutil.rmtree = guard(shutil.rmtree, "shutil.rmtree")

import PinkPunkDelta_internal as addon          # noqa: E402
addon.register()
from PinkPunkDelta_internal import identity as idn, links     # noqa: E402
from PinkPunkDelta_internal.modules.advance_setup import project, transfer   # noqa: E402

if bpy.app.timers.is_registered(links._tick):       # no renaming behind our back
    bpy.app.timers.unregister(links._tick)
_bring = links._bring


def bring(old, new, copy):
    if inside(old, OLD) and not copy:
        raise RuntimeError(f"move out of the old folder refused: {old}")
    return _bring(old, new, copy)


links._bring = bring


def say(*a):
    print("[phase0]", *a, flush=True)


# ---------------------------------------------------------------- the project
os.makedirs(ROOT, exist_ok=True)
project.create(ROOT, spec["name"], spec["master"], spec.get("export", ""))
for rel_old, rel_new in spec.get("extra", {}).items():
    src, dst = os.path.join(OLD, rel_old), os.path.join(ROOT, rel_new)
    if os.path.isdir(src):
        shutil.copytree(src, dst, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("desktop.ini", "_previous"))
    elif os.path.isfile(src):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    say("copied", rel_old, "->", rel_new)

# ---------------------------------------------------------------- an earlier run: keys, sheets
_stem = os.path.splitext(os.path.basename(spec["dst"]))[0]
_back = project.read_json(os.path.join(os.path.dirname(spec["dst"]), "_handoff",
                                       _stem + ".back.json")) or {}
KEYS = {p["name"]: p["key"] for p in _back.get("pieces", []) if p.get("key")}
SHEETS = {}
_final = os.path.join(ROOT, "02.FinalTextures")
for e in (os.scandir(_final) if os.path.isdir(_final) else ()):
    d = project.read_json(os.path.join(e.path, "sheet.json")) if e.is_dir() else None
    if d and d.get("sid") and d.get("label"):
        SHEETS[d["label"]] = d


def newer_textures(obj, sh):
    """obj's textures onto sheet sh where they are newer than the sheet's files."""
    for kind in idn.KINDS:
        img = idn.image(obj, kind)
        src = idn.abspath(img) if img else ""
        dst = idn.sheet_tex_path(sh, kind)
        if not (src and os.path.isfile(src) and os.path.isfile(dst)):
            continue                        # none here yet: assign() copies it
        if os.path.getmtime(src) <= os.path.getmtime(dst):
            continue
        prev = os.path.join(os.path.dirname(dst), "_previous")
        os.makedirs(prev, exist_ok=True)
        shutil.copy2(dst, os.path.join(prev, os.path.basename(dst)))
        shutil.copy2(src, dst)
        say("newer", kind, os.path.basename(src), "->", os.path.relpath(dst, ROOT))


# ---------------------------------------------------------------- the old file, opened only
bpy.ops.wm.open_mainfile(filepath=spec["src"], load_ui=False)
os.makedirs(os.path.dirname(spec["dst"]), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=spec["dst"], relative_remap=True)
idn.forget_projects()
if project.role() != 'WORK':
    raise RuntimeError(f"{spec['dst']} is no working file of {ROOT}")
say("working file", project.this_rel())

sc = idn.scene_data()
sc.central = sc.legacy_central = sc.central_path = sc.keys_seen = ""

for img in bpy.data.images:     # paths of another PC (I:, G:): the same file in the old folder
    if img.source != 'FILE' or img.packed_file is not None or not img.filepath:
        continue
    if os.path.isfile(idn.abspath(img)):
        continue
    base = os.path.basename(img.filepath.replace("\\", "/"))
    hit = next((os.path.join(d, base) for d, _s, files in os.walk(OLD)
                if base in files and "_previous" not in d), None)
    if hit:
        img.filepath = hit
        say("found", base)

for old, new in spec.get("collections", {}).items():
    bpy.data.collections[old].name = new
for old, new in spec.get("objects", {}).items():
    o = bpy.data.objects[old]
    o.name = new
    if o.type == 'MESH' and o.data.users == 1:
        o.data.name = new

# ---------------------------------------------------------------- pieces and sheets
groups = {}
for p in spec["pieces"]:
    o = bpy.data.objects[p["obj"]]
    if not o.ppd.is_setup:
        raise RuntimeError(f"{o.name} is not set up")
    # the old file keeps its keys: LiveLink never mixes them up
    o.ppd.key = KEYS.get(o.name) or idn.new_key()
    say("key", o.name, "kept" if o.name in KEYS else "new")
    groups.setdefault(p["sheet"], []).append(o)
for label, objs in groups.items():
    old_imgs = {(o, k): idn.image(o, k) for o in objs for k in idn.KINDS}
    if label in SHEETS:
        sh = project.take_sheet(SHEETS[label])
        sh.owner = project.this_rel()
        newer_textures(objs[0], sh)
    else:
        sh = project.new_sheet(label)
    project.assign(objs, sh)
    for (o, k), old in old_imgs.items():    # other users of the old texture: the sheet's now
        new = idn.image(o, k)
        if old is not None and new is not None and old != new:
            old.user_remap(new)
            if old.users == 0:
                bpy.data.images.remove(old)
    say("sheet", sh.label, [o.name for o in objs],
        [k for k in idn.KINDS if os.path.isfile(idn.sheet_tex_path(sh, k))])
with links.paused():
    for objs in groups.values():
        for o in objs:
            links.sync_object(o)
for old_psd, label in spec.get("psd", {}).items():
    sh = next(s for s in sc.sheets if s.label == label)
    shutil.copy2(os.path.join(OLD, old_psd), idn.project_abs(sh.psd))
    project.write_sheet(sh)
    say("psd", old_psd, "->", sh.psd)

# ---------------------------------------------------------------- the high-poly out
for name in spec.get("high", []):
    lib, linked = project.externalize(bpy.data.objects[name])
    say("high-poly", name, "->", os.path.relpath(lib, ROOT),
        "used by", [o.name for o in idn.objects() if o.ppd.original == linked])

DRIVE = r"\.shortcut-targets-by-id" + "\\"
here = ROOT.split(DRIVE)[0] if DRIVE in ROOT else ""
for img in bpy.data.images:     # anything else from outside: copied into 01.Bake/textures
    if img.source != 'FILE' or img.packed_file is not None or not img.filepath or not img.users:
        continue
    a = idn.abspath(img)
    if not os.path.isfile(a) and DRIVE in a and here:      # G:/I: of another PC -> this one
        a = here + DRIVE + a.split(DRIVE, 1)[1]
    if inside(a, ROOT) or not os.path.isfile(a):
        if inside(a, ROOT):
            img.filepath = bpy.path.relpath(a)
        continue
    dst = os.path.join(ROOT, project.BAKE, "textures", os.path.basename(a))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if not os.path.isfile(dst):
        shutil.copy2(a, dst)
    img.filepath = bpy.path.relpath(dst)
    say("copied in", os.path.basename(a))

bpy.ops.wm.save_mainfile()
n = transfer.send_back()
bpy.ops.wm.save_mainfile()
say("sent back", n, "pieces")

bad = []
for img in bpy.data.images:
    if img.source == 'FILE' and img.filepath and img.packed_file is None and img.users:
        a = idn.abspath(img)
        if not img.filepath.startswith("//"):
            bad.append(f"image {img.name}: absolute {img.filepath}")
        elif not inside(a, ROOT):
            bad.append(f"image {img.name}: outside the project {a}")
        elif not os.path.isfile(a):
            bad.append(f"image {img.name}: missing {a}")
for lib in bpy.data.libraries:
    if "datafiles" in lib.filepath and "assets" in lib.filepath:
        continue                    # Blender's own essentials: every install has them
    if not lib.filepath.startswith("//") or not inside(bpy.path.abspath(lib.filepath), ROOT):
        bad.append(f"library {lib.filepath}")
say("PATH ISSUES" if bad else "paths: all relative, inside the project")
for b in bad:
    say("   ", b)
say("DONE")
