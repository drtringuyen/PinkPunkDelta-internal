"""python tests/test_pipekit.py   (plain Python with numpy - no Blender)

The parts of pipekit that never touch bpy: hooks, files, the PSD stack (write, unpack, flat,
for_device, pack), the device link server and the PC setup's names. A new add-on that reuses
pipekit can copy this file as its first test."""
import os
import shutil
import socket
import sys
import tempfile
import threading
import traceback
import urllib.request

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "addons"))
from PinkPunkDelta_internal.pipekit.core import files, hooks           # noqa: E402
from PinkPunkDelta_internal.pipekit.devicelink import pc, server       # noqa: E402
from PinkPunkDelta_internal.pipekit.psd import read, write             # noqa: E402
from PinkPunkDelta_internal.pipekit.texsheet import pack               # noqa: E402
from PinkPunkDelta_internal.pipekit.texsheet.spec import Layer, Stack  # noqa: E402

tmp = tempfile.mkdtemp(prefix="pipekit_test_")
N = 64


def ok(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        raise AssertionError(what)


def stage(ext):
    stage.n = getattr(stage, "n", 0) + 1
    return os.path.join(tmp, f"s{stage.n}{ext}")


STACK = Stack([
    Layer("UV", title="UV layout", returns=False, group=False, opacity=64, carries_key=True),
    Layer("PAINT", keeps_blend=True),
    Layer("MASK", blend="over", fill=(128, 128, 128, 255)),
    Layer("NRM", visible=False, background=(128, 128, 255)),
], key_in=lambda t: t.split(" k")[-1] if " k" in t else "")


def solid(rgba):
    a = np.empty((N, N, 4), np.uint8)
    a[...] = rgba
    return a


def run():
    print("hooks")
    hooks.provide("t.add", lambda a, b: a + b, owner="m")
    ok(hooks.call("t.add", 2, 3) == 5, "a service answers")
    hooks.withdraw_owner("m")
    ok(hooks.call("t.add", 2, 3, default=None) is None, "withdrawn: the default")
    try:
        hooks.call("t.add", 1, 1)
        ok(False, "no default: an error")
    except RuntimeError:
        ok(True, "no default: an error")

    print("files")
    p = os.path.join(tmp, "a", "b.json")
    files.write_json(p, {"x": 1})
    ok(files.read_json(p) == {"x": 1} and not os.path.exists(p + ".part"), "atomic json")
    s = files.Settings(lambda: os.path.join(tmp, "settings.json"))
    s.set(size=4096)
    s.set(auto=False)
    ok(s.all() == {"size": 4096, "auto": False}, "settings keep what was set")

    print("stack: write and read back")
    paint = solid((200, 10, 10, 255))
    paint[:, : N // 2, 3] = 0                       # half transparent
    items = STACK.items({"PAINT": paint, "UV": None, "NRM": None}, N, key="3f9a2c")
    names = [i["name"] for i in items]
    ok(names == ["UV layout k3f9a2c", "PAINT", "MASK", "NRM"], f"top first {names}")
    ok(items[2]["children"][0]["px"][0, 0].tolist() == [128, 128, 128, 255], "MASK starts as its fill")
    path = os.path.join(tmp, "sheet.psd")
    write.write(path, N, items, paint)
    with open(path, "rb") as f:
        data = f.read()
    ok(STACK.key_of(data) == "3f9a2c", "the key comes back from the layer name")
    item, problem = STACK.unpack("Sheet", data, stage)
    ok(not problem and set(item["files"]) == {"PAINT", "MASK", "NRM"},
       f"textures {item['files']}")
    ok("NRM is empty: unpacked empty" in item["note"], "an empty texture is named, and comes back")
    ok(item["blend"]["PAINT"][0] == "MIX", "PAINT hands its blend mode back")
    flat = STACK.flat(data, "PAINT")
    ok((flat[:, N // 2:] == paint[:, N // 2:]).all(), "PAINT round trip is exact")
    nrm = STACK.flat(data, "NRM")
    ok(nrm[0, 0].tolist() == [128, 128, 255, 255], "an empty NRM reads as the flat normal")
    found, unused, _size = STACK.extract(data, stage)
    ok(unused == [], f"guides are not 'unused' {unused}")

    print("stack: for a device")
    small = STACK.for_device(data, N // 2, drop=["NRM"])
    raw = STACK.raw(small)
    ok((raw.W, raw.H) == (N // 2, N // 2) and raw.group("NRM") is None, "half size, no NRM")
    ok(raw.kinds() == ["PAINT", "MASK"], f"groups in order {raw.kinds()}")

    print("pack: changes on top, missing groups put back")
    raw = STACK.raw(small).scaled(N)
    canon = STACK.raw(data)
    ok(pack.keep_missing(raw, canon) == ["NRM"], "NRM taken from the full PSD")
    ok(raw.kinds() == ["PAINT", "MASK", "NRM"], "where the stack puts it")
    now = paint.copy()
    now[:8, -8:] = (0, 255, 0, 255)
    notes, changed = pack.layer_changes(STACK, raw, ["PAINT"], lambda k: now, "Blender")
    ok(changed and "layer 'Blender' on top" in notes[0], "; ".join(notes))
    out = raw.to_bytes()
    diff = np.abs(STACK.flat(out, "PAINT").astype(int) - now.astype(int))[now[..., 3] > 0]
    ok(diff.max() < pack.TOLERANCE, f"the packed PSD shows Blender's texture (off by {diff.max()})")
    notes, changed = pack.layer_changes(STACK, STACK.raw(out), ["PAINT"], lambda k: now, "B2")
    ok(not changed, "again: nothing to pack")

    print("device link server")
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        port = so.getsockname()[1]
    web = os.path.join(tmp, "web")
    os.makedirs(web)
    with open(os.path.join(web, "index.html"), "w") as f:
        f.write("<h1>page</h1>")
    link = server.LinkServer(port, web, "tok", STACK.unpack, hint="scan again")
    link.start()
    try:
        def get(u, body=None):
            try:
                r = urllib.request.urlopen(urllib.request.Request(u, body), timeout=30)
                return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()
        base = f"http://127.0.0.1:{port}"
        ok(get(base + "/") == (403, b"scan again"), "no token: the hint")
        ok(get(base + "/?t=tok") == (200, b"<h1>page</h1>"), "the page")
        res = {}
        th = threading.Thread(target=lambda: res.update(r=get(base + "/upload?t=tok&name=Sheet.psd",
                                                              data)))
        th.start()
        job = link.jobs.get(timeout=30)
        ok(job.payload["stem"] == "Sheet" and "PAINT" in job.payload["files"], "an upload is a job")
        job.result = "✓ taken"
        job.done.set()
        th.join(30)
        ok(res["r"] == (200, "✓ taken".encode()), "the device sees the main thread's answer")
    finally:
        link.stop()
        link.cleanup()

    print("pc setup names")
    pc.configure(share="My_Share", rule="My Link", account="mydevice", label="My Link",
                 device="tablet", owner="MyAddon")
    scripts = pc._CHECK + pc._SETUP + pc._ACCOUNT + pc._REMOVE
    ok("My Link" in pc._SETUP and "tablet" in pc._SETUP and "My_Share" in pc._ACCOUNT
       and not any(w in scripts for w in ("PPD", "iPad", "Procreate")),
       "the scripts carry the add-on's names, none of PPD's")
    ok(pc.RULE_FILES == "My Link files" and pc.ACCOUNT_NOTE == "tablet access to My_Share",
       "derived names")
    print("ALL OK")


try:
    run()
except Exception:
    traceback.print_exc()
    sys.exit(1)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
