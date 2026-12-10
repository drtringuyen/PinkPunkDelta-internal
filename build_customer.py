#!/usr/bin/env python3
"""The ramp-only add-on for customers: PinkPunkDelta_external.zip (Install from Disk in Blender).

It holds the core (shader, colors, parts data) and, of the modules, 1.2 Split Parts, 1.4 Textures,
1.5 Shader Settings and 2. Line Art - the customer recolors the parts' ramps of a delivered
.blend and draws its lines.
customer.json switches off what only the production needs: renaming texture files, the Save As
fork, the face and edit-mode tools, baking (1.3) and Clean Up Files.

It is its own add-on, PinkPunkDelta_external, with its own tab (PPD-external), so it can be
enabled next to the production one (PinkPunkDelta_internal) to test both in one Blender. Every
name Blender registers is renamed here, at build time; the data on the objects (obj.ppd,
scene.ppd, scene.ppd_ramp_view) keeps its name, so both read the same delivered file
(identity.claim shares it between the two)."""
import json
import os
import re
import zipfile

SRC_NAME = "PinkPunkDelta_internal"
ADDON = "PinkPunkDelta_external"
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "addons", SRC_NAME)
OUT = os.path.join(ROOT, f"{ADDON}.zip")
OLD_OUT = os.path.join(ROOT, "PinkPunkDelta_ramp.zip")      # the name before: would confuse
MODULES = ("parts", "bakenlink", "unpacking", "qol", "lineart")   # 1.2, 1.4, 1.5, 2
SKIP_DIRS = {"__pycache__", ".venv", "venv"}
TAB = "PPD-external"

RENAMES = (     # (pattern, replacement), applied in order to every .py
    (re.escape(SRC_NAME), ADDON),                                   # the package
    (r"PINKPUNKDELTA_INTERNAL", "PINKPUNKDELTA_EXTERNAL"),          # panels, operator classes
    (r"pinkpunkdelta_internal", "pinkpunkdelta_external"),          # operators, scene props
    (r"""(["'])ppd\.""", r"\1ppdx."),                               # "ppd.part_add" ...
    (r"bpy\.ops\.ppd\.", "bpy.ops.ppdx."),
    (r"\bPPD_(Part|ObjectData|Sheet|SceneData|RampView|QOL|LINEART)\b", r"PPDX_\1"),   # property types
    (r"""bl_category = "PPD\"""", f'bl_category = "{TAB}"'),
    (r"""SIDEBAR_TAB = "PPD\"""", f'SIDEBAR_TAB = "{TAB}"'),          # sidebar_tab's default
    (r'"location": "3D View > Sidebar > PPD"', f'"location": "3D View > Sidebar > {TAB}"'),
    (r'"description": "[^"]*"',
     '"description": "Pink Punk Delta: recolor the parts\' ramps of a delivered .blend"'),
)


def rename(text):
    for pat, rep in RENAMES:
        text = re.sub(pat, rep, text)
    return text


for old in (OLD_OUT,):
    if os.path.isfile(old):
        os.remove(old)
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk(SRC):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        rel = os.path.relpath(root, SRC).replace("\\", "/")
        parts = rel.split("/")
        if parts[0] == "modules" and len(parts) > 1 and parts[1] not in MODULES:
            continue
        for f in files:
            if f.endswith((".pyc", ".pyo")) or f in ("modules_config.json", "build_info.json"):
                continue
            src = os.path.join(root, f)
            arc = f"{ADDON}/{rel}/{f}" if rel != "." else f"{ADDON}/{f}"
            if f.endswith(".py"):
                with open(src, encoding="utf-8") as fh:
                    zf.writestr(arc, rename(fh.read()))
            else:
                zf.write(src, arc)
    zf.writestr(f"{ADDON}/customer.json", json.dumps({"edition": "ramp"}))
    zf.writestr(f"{ADDON}/modules_config.json", json.dumps({m: True for m in MODULES}))
print(f"[SUCCESS] {OUT}")
