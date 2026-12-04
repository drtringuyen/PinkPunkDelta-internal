"""Runs in a background Blender (flow.Handoff.make_work starts it) to make a new working file:
blender -b --factory-startup --python worker.py -- <work .blend> <addons folder> <package> <module>

The master has just written its Send Out for this file: the empty scene is saved at its place,
takes the Send Out (the pieces, their sources linked, the rig linked from the master) and is
saved again. <module> (dotted, below <package>) gives worker_prepare() (optional: before
anything, e.g. stop timers), worker_saved() (optional: after the first save) and
receive_from_master()."""
import importlib
import os
import sys

import bpy

work, addons, pkg, module = sys.argv[sys.argv.index("--") + 1:][:4]
sys.path.insert(0, addons)
addon = importlib.import_module(pkg)
addon.register()
mod = importlib.import_module(f"{pkg}.{module}")
if hasattr(mod, "worker_prepare"):
    mod.worker_prepare()

for o in list(bpy.data.objects):        # the factory scene: cube, light, camera
    bpy.data.objects.remove(o)
os.makedirs(os.path.dirname(work), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=work, relative_remap=True)
if hasattr(mod, "worker_saved"):
    mod.worker_saved()
for line in mod.receive_from_master():
    print("[pipekit]", line)
bpy.ops.wm.save_mainfile(compress=True)
print("PIPEKIT_NEW_WORK_OK", work)
