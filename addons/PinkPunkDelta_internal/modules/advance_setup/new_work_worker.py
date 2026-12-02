"""Runs in a background Blender (transfer._make_work starts it) to make a new working file:
blender -b --factory-startup --python new_work_worker.py -- <work .blend> <addons folder> <package>

The master has just written its Send Out for this file: the empty scene is saved at its
place in 01.Bake, takes the Send Out (the pieces, their high-poly linked from 00.HighMesh,
the rig linked from the master) and is saved again."""
import importlib
import os
import sys

import bpy

work, addons, pkg = sys.argv[sys.argv.index("--") + 1:][:3]
sys.path.insert(0, addons)
addon = importlib.import_module(pkg)
addon.register()
idn = importlib.import_module(pkg + ".identity")
links = importlib.import_module(pkg + ".links")
transfer = importlib.import_module(pkg + ".modules.advance_setup.transfer")

if bpy.app.timers.is_registered(links._tick):       # nothing renamed behind our back
    bpy.app.timers.unregister(links._tick)

for o in list(bpy.data.objects):        # the factory scene: cube, light, camera
    bpy.data.objects.remove(o)
os.makedirs(os.path.dirname(work), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=work, relative_remap=True)
idn.forget_projects()
for line in transfer.receive_from_master():
    print("[ppd]", line)
bpy.ops.wm.save_mainfile(compress=True)
print("PPD_NEW_WORK_OK", work)
