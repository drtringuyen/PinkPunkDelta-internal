"""blender -b --factory-startup -P tests/test_sidebar_tab.py

The sidebar tab (sidebar_tab.py): PPD by default, renamed and reset from the Tab name
field, a module turned back on lands in the renamed tab, the order is saved."""
import os
import shutil
import sys
import tempfile
import traceback

import bpy

tmp = tempfile.mkdtemp(prefix="ppd_tab_")
os.environ["SIDEBAR_TABS_FILE"] = os.path.join(tmp, "sidebar_tabs.json")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "addons"))
import PinkPunkDelta_internal as addon          # noqa: E402

addon.register()
from PinkPunkDelta_internal import module_manager, sidebar_tab  # noqa: E402

PROP = sidebar_tab.PROP
_config = module_manager._CONFIG_PATH          # toggling a module writes it: put it back
_saved = open(_config, encoding="utf-8").read() if os.path.exists(_config) else None


def ok(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        raise AssertionError(what)


def tabs():
    """{bl_category} of the add-on's registered sidebar panels (sub-panels inherit theirs)."""
    return {c.bl_category for c in sidebar_tab._our_panels() if not getattr(c, "bl_parent_id", "")}


def run():
    wm = bpy.context.window_manager
    panels = sidebar_tab._our_panels()
    ok(len(panels) > 5, f"{len(panels)} sidebar panels go through sidebar_tab")
    ok(sidebar_tab.default_tab() == "PPD" and tabs() == {"PPD"}, f"tab PPD by default {tabs()}")
    ok(sidebar_tab.default_name() == "PinkPunkDelta_internal", "the header shows the add-on")

    setattr(wm, PROP, "Pink")
    ok(getattr(wm, PROP) == "Pink" and tabs() == {"Pink"}, f"renamed: every panel moves {tabs()}")
    ok(bpy.ops.pinkpunkdelta_internal.toggle_palette() == {'FINISHED'}, "palette off")
    bpy.ops.pinkpunkdelta_internal.toggle_palette()
    ok(module_manager.is_loaded("palette") and tabs() == {"Pink"},
       "a module turned back on lands in the renamed tab")

    ok(bpy.ops.pinkpunkdelta_internal.reset_tab_name() == {'FINISHED'} and tabs() == {"PPD"},
       "reset: back to PPD")
    ok(sidebar_tab._load()["names"] == {}, "nothing kept for the default name")

    moved, failed = sidebar_tab.move(-1)
    ok(not failed, "a move registers every panel again without errors")
    ok(bpy.ops.pinkpunkdelta_internal.move_tab(direction='DOWN') == {'FINISHED'}, "move down")
    print("ALL OK")


try:
    run()
except Exception:
    traceback.print_exc()
    sys.exit(1)
finally:
    if _saved is None:
        if os.path.exists(_config):
            os.remove(_config)
    else:
        with open(_config, "w", encoding="utf-8") as f:
            f.write(_saved)
    shutil.rmtree(tmp, ignore_errors=True)
