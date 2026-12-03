"""Advance Setup: Export packs the master for the customer - like MultiCamProject's FBX export it
works on a copy, so the master never changes: the copy is opened in a background Blender
(export_worker.py), its textures go to <dest>/Textures with clean names and it is saved as
<dest>/<asset>.blend with relative paths."""
import os
import subprocess
import tempfile

import bpy

from ... import identity as idn
from . import project

WORKER = os.path.join(os.path.dirname(__file__), "export_worker.py")


def destination():
    """The export folder from ppd_project.json ('export', relative to the project)."""
    rel = project.config().get("export", "")
    return idn.project_abs(rel) if rel else ""


def export(dest, size=0, pack=False):
    """Pack the master (as saved now, with its unsaved changes) into dest. Returns
    (the .blend, the log lines). size: 0 keeps the textures as they are, else e.g. 4096.
    pack: the textures go inside the .blend (else into dest/Textures)."""
    if project.role() != 'MASTER':
        raise RuntimeError("Export is for the master")
    if not dest:
        raise RuntimeError("No export folder: set one in the project")
    os.makedirs(dest, exist_ok=True)
    tmpdir = tempfile.mkdtemp(prefix="ppd_export_")
    copy = os.path.join(tmpdir, os.path.basename(bpy.data.filepath))
    # relative paths are rebased onto the copy's place: they still find the project's files
    bpy.ops.wm.save_as_mainfile(filepath=copy, copy=True, relative_remap=True)
    asset = project.asset_name()
    cmd = [bpy.app.binary_path, "-b", "--factory-startup", copy, "--python", WORKER,
           "--", dest, asset, str(int(size)), "1" if pack else "0"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    blend = os.path.join(dest, f"{asset}.blend")
    if "PPD_EXPORT_OK" not in r.stdout:
        tail = (r.stdout + r.stderr).strip().splitlines()[-8:]
        raise RuntimeError("Export failed: " + " | ".join(tail))
    try:
        os.remove(copy)
        os.rmdir(tmpdir)
    except OSError:
        pass
    log = os.path.join(dest, "export_log.txt")
    lines = open(log, encoding="utf-8").read().splitlines() if os.path.isfile(log) else []
    return blend, lines
