#!/usr/bin/env python3
"""The ramp-only add-on for customers: PinkPunkDelta_ramp.zip (Install from Disk in Blender).

It holds the core (shader, colors, parts data) and the Parts module only - the customer recolors
the parts' ramps of a delivered .blend. customer.json switches off what only the production
needs: renaming texture files, the Save As fork, the face tools of Parts. Its add-on name is
the production one, so it reads the same data - the two are not enabled together."""
import json
import os
import zipfile

ADDON = "PinkPunkDelta_internal"
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "addons", ADDON)
OUT = os.path.join(ROOT, "PinkPunkDelta_ramp.zip")
MODULES = ("parts",)
SKIP_DIRS = {"__pycache__", ".venv", "venv"}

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
            zf.write(os.path.join(root, f), os.path.join(ADDON, rel, f))
    zf.writestr(f"{ADDON}/customer.json", json.dumps({"edition": "ramp"}))
    zf.writestr(f"{ADDON}/modules_config.json", json.dumps({m: True for m in MODULES}))
print(f"[SUCCESS] {OUT}")
