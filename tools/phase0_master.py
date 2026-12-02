"""blender -b --factory-startup -P tools/phase0_master.py -- <project root> [export]

The project's master: made empty if it is not there yet, then every working file that sent
something back is received. With 'export' it is exported afterwards (8K)."""
import os
import sys

import bpy

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "addons"))
args = sys.argv[sys.argv.index("--") + 1:]
ROOT = os.path.normpath(args[0])

import PinkPunkDelta_internal as addon          # noqa: E402
addon.register()
from PinkPunkDelta_internal import identity as idn, links       # noqa: E402
from PinkPunkDelta_internal.modules.advance_setup import export, operators, project, transfer  # noqa

if bpy.app.timers.is_registered(links._tick):
    bpy.app.timers.unregister(links._tick)


def say(*a):
    print("[master]", *a, flush=True)


cfg = project.read_json(os.path.join(ROOT, idn.PROJECT_FILE))
master = os.path.join(ROOT, cfg["master"])
if os.path.isfile(master):
    bpy.ops.wm.open_mainfile(filepath=master, load_ui=False)
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.save_as_mainfile(filepath=master)
idn.forget_projects()
if project.role() != 'MASTER':
    raise RuntimeError(f"{master} is not the master of {ROOT}")
for rel, _data, new in transfer.back_waiting():
    if new:
        for line in transfer.receive(rel):
            say(line)
bpy.ops.wm.save_mainfile()
for o in idn.objects():
    say(f"  {o.name:20} sheet {idn.sheet_by_id(o.ppd.sheet).label if idn.sheet_of(o) else '-':16}"
        f" from {o.ppd.work_file}  in {[c.name for c in o.users_collection]}")
bad = operators.path_problems()
say("PATH ISSUES" if bad else "paths: all relative")
for b in bad:
    say("   ", b)
if "export" in args:
    blend, lines = export.export(export.destination(), 0)
    say("exported", blend)
    for line in lines:
        say("   ", line)
say("DONE")
