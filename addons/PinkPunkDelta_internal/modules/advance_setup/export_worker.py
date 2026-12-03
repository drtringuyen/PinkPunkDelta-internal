"""Runs in a background Blender on a copy of the master (export.py starts it):
blender -b <copy.blend> --factory-startup --python export_worker.py -- <dest folder> <asset> <size> <pack>

Every texture the copy uses gets a clean name (<asset>_<sheet>_<KIND>.png). pack 0: it is copied
to <dest>/Textures and the image points there. pack 1: it is packed into the .blend (Unpack in
Blender writes it to //Textures/ under that name); a Textures folder of an earlier export goes
to _previous. The copy is saved as <dest>/<asset>.blend with relative paths: the folder works
wherever it is put. No .blend1 is written beside it.
The add-on's data (parts, colors) stays on the objects, for the ramp-only add-on; outside a
project folder its sheet links mean nothing."""
import os
import re
import shutil
import sys
import tempfile
import time

import bpy

args = sys.argv[sys.argv.index("--") + 1:]
dest, asset, size = args[:3]
size = int(size)
pack = len(args) > 3 and args[3] == "1"
bpy.context.preferences.filepaths.save_version = 0      # no .blend1 in the delivery
tex = os.path.join(dest, "Textures")
prev = os.path.join(dest, "_previous")
if pack:
    if os.path.isdir(tex):                              # an earlier export's: not shipped
        os.makedirs(prev, exist_ok=True)
        os.replace(tex, os.path.join(prev, time.strftime("Textures_%Y%m%d_%H%M%S")))
    stage = tempfile.mkdtemp(prefix="ppd_pack_")        # each texture passes here to be packed
else:
    os.makedirs(tex, exist_ok=True)
SHEET_RE = re.compile(r"^(ALB|NOR|SHD|TEX)_(.+)\.png$", re.I)


def clean(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f\s]+', "_", name).strip("._") or "Texture"


taken = set()
lines = []
for img in list(bpy.data.images):        # a list: renaming re-sorts bpy.data.images
    if img.source != 'FILE' or not img.filepath or img.library is not None or not img.users:
        continue
    src = os.path.normpath(bpy.path.abspath(img.filepath))
    if not os.path.isfile(src):
        lines.append(f"MISSING {img.name}: {src}")
        continue
    m = SHEET_RE.match(os.path.basename(src))
    if m:
        name = f"{clean(asset)}_{clean(m.group(2))}_{m.group(1).upper()}.png"
    else:
        name = clean(os.path.basename(src))
    stem, ext = os.path.splitext(name)
    n = 2
    while name.casefold() in taken:
        name = f"{stem}_{n}{ext}"
        n += 1
    taken.add(name.casefold())
    dst = os.path.join(stage if pack else tex, name)
    if size and size < img.size[0] and ext.lower() == ".png":
        work = bpy.data.images.load(src, check_existing=False)
        work.colorspace_settings.name = img.colorspace_settings.name
        work.scale(size, size)
        work.filepath_raw, work.file_format = dst, 'PNG'
        work.save()
        bpy.data.images.remove(work)
    else:
        shutil.copyfile(src, dst)
    img.filepath = dst
    img.name = name
    if pack:
        img.pack()
        img.filepath_raw = os.path.join(tex, name)      # where Unpack would write it: made
        #                                                 //Textures/... when saved below
    lines.append(f"{name}")

blend = os.path.join(dest, f"{asset}.blend")
if os.path.isfile(blend):
    os.makedirs(prev, exist_ok=True)
    os.replace(blend, os.path.join(prev, os.path.basename(blend)))
bpy.ops.wm.save_as_mainfile(filepath=blend, relative_remap=True, compress=True)
bpy.ops.file.make_paths_relative()      # the copies were set absolute: //Textures/... now
bpy.ops.wm.save_mainfile(compress=True)
if pack:
    shutil.rmtree(stage, ignore_errors=True)
with open(os.path.join(dest, "export_log.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print("PPD_EXPORT_OK", blend)
