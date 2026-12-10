"""blender -b --factory-startup -P tests/test_headless.py   (works in a temp folder only)"""
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request

import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "addons"))
import PinkPunkDelta_internal as addon          # noqa: E402

addon.register()
from PinkPunkDelta_internal import identity as idn, links, material     # noqa: E402
from PinkPunkDelta_internal.modules.bakenlink import bake               # noqa: E402
from PinkPunkDelta_internal import psdsheet as prepare                       # noqa: E402
from PinkPunkDelta_internal.modules.livelink import core                     # noqa: E402
from PinkPunkDelta_internal.pipeline import STACK                            # noqa: E402
from PinkPunkDelta_internal.pipekit.devicelink import pc, qr, watch          # noqa: E402
from PinkPunkDelta_internal.pipekit.psd import write as psd                  # noqa: E402
from PinkPunkDelta_internal.modules.qol import cleanup                  # noqa: E402
from PinkPunkDelta_internal.pipekit.psd import read as compose              # noqa: E402

tmp = tempfile.mkdtemp(prefix="ppd_test_")
core.token = lambda: "testtoken"
core.PORT = 8799
drive = os.path.join(tmp, "PPD_Procreate")
os.makedirs(drive)
core.watch_folder = lambda: drive
bpy.utils.user_resource = lambda *a, **k: tmp        # its record stays in the temp folder


def ok(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        raise AssertionError(what)


def names(o):
    ok(o.ppd.material.name == "MAT_" + o.name, "material " + o.ppd.material.name)
    for k in idn.KINDS:
        img = idn.image(o, k)
        if img:
            ok(os.path.isfile(idn.abspath(img)) and links.same(idn.abspath(img),
               idn.tex_path(o, k)), f"{k} file follows")
            ok(o.ppd.material.node_tree.nodes["PPD_" + k].image == img, f"{k} on its node")


def run():
    first = os.path.join(tmp, "VHC_Test.blend")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.save_as_mainfile(filepath=first)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32)
    high = bpy.context.object
    m = bpy.data.materials.new("metal")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0.8, 0.1, 0.1, 1)
    b.inputs["Metallic"].default_value = 1
    high.data.materials.append(m)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8)
    low = bpy.context.object
    low.name = "Wheel"
    print("setup")
    bpy.ops.ppd.setup_current()
    ok(low.name == "Wheel", low.name)
    ok(any(x.type == 'NODES' and x.node_group.name == "GN_SharpTubes" for x in low.modifiers),
       "geometry nodes")
    nt = low.ppd.material.node_tree
    ok(all(n.bl_idname != "NodeUndefined" for n in nt.nodes["NPR"].node_tree.nodes),
       "NPR has no undefined nodes")
    ok(nt.nodes["NPR"].node_tree.name == "NPR_Wheel", "its own shader")
    ok(not nt.nodes["PPD_ALB"].outputs[0].links, "no image yet: not linked (no pink)")

    print("bake 8K")
    low.ppd.original, low.ppd.cage = high, 0.1
    high.hide_set(True)
    for k in idn.BAKED:
        print(f"  {k} {bake.bake_kind(bpy.context, low, k):.1f} s")
    names(low)
    ok({(x.from_socket.name, x.to_socket.name) for x in nt.nodes["PPD_ALB"].outputs[0].links
        + nt.nodes["PPD_ALB"].outputs[1].links} == {("Color", "ALB"), ("Alpha", "ALB Alpha")},
       "ALB linked once baked")
    ok(tuple(low.ppd.alb.size) == (8192, 8192), "8K")
    ok(low.ppd.nor.colorspace_settings.name == 'Non-Color', "NOR is Non-Color")
    ok(high.hide_get() and low.modifiers[-1].show_render, "scene is as before")
    px = prepare.pixels(low.ppd.alb)
    mid = px[4096, 4096]
    ok(abs(int(mid[0]) - 231) < 4 and mid[1] < 100, f"metal is not black {mid}")
    del px

    print("rename")
    low.name = "Tire"
    ok(links._needs_sync(), "F2 is seen")
    old = idn.abspath(low.ppd.alb)
    links.sync_all()
    ok(low.name == "Tire" and not os.path.exists(old), "F2 moves the files")
    names(low)
    # what an undo of F2 leaves behind
    low.name = low.ppd.synced = "Wheel"
    low.ppd.part = "Wheel"
    for k in idn.BAKED:
        idn.image(low, k).filepath = f"//textures/{k}_Wheel_k{idn.short_key(low)}.png"
    ok(links._needs_sync(), "undo is seen")
    links.sync_all()
    names(low)

    print("duplicate")
    dup = low.copy()
    dup.data = low.data.copy()
    bpy.context.collection.objects.link(dup)
    links.sync_all()
    ok(low.name == "Wheel" and low.ppd.alb is not None, "the first one is untouched")
    ok(dup.ppd.key != low.ppd.key and dup.ppd.alb is None, "own key, no textures")
    ok(dup.ppd.material != low.ppd.material, "own material")
    names(dup)
    inst = low.copy()
    bpy.context.collection.objects.link(inst)
    links.sync_all()
    ok(not inst.ppd.is_setup, "Alt+D stays an instance")
    for o in (dup, inst):
        bpy.data.objects.remove(o)

    print("send to iPad")
    t = time.time()
    path = core.send(low)
    print(f"  {time.time() - t:.1f} s, {os.path.getsize(path) / 1e6:.0f} MB")
    okey = idn.short_key(low)
    ok(path == os.path.join(drive, "To iPad", f"Wheel_k{okey}.psd"), path)
    with open(path, "rb") as f:
        data = f.read()
    doc = compose.PSD(data)
    top = [n.name for n in reversed(doc.roots)]
    ok(top == [f"UV layout k{okey}", "SHD", "TEX", "ALB", "BASE", "NOR"], f"order {top}")
    ok(all(n.group for n in doc.roots[:-1]) and not doc.roots[0].visible, "groups; NOR hidden")
    ok(doc.find("SHD").children[0].blend == "over", "SHD shows as Overlay")
    staged = []

    def stage(ext):
        staged.append(os.path.join(tmp, f"st{len(staged)}{ext}"))
        return staged[-1]
    found, unused, size = STACK.extract(data, kinds=("ALB", "BASE", "SHD"), stage=stage)
    shd_gray = prepare.pixels(bpy.data.images.load(found["SHD"]["path"]))
    ok(abs(int(shd_gray[100, 100, 0]) - 128) <= 1 and shd_gray[100, 100, 3] == 255,
       "SHD starts as 50 % gray: changes nothing")
    del shd_gray
    ok(size == (8192, 8192) and
       sorted(unused) == ["NOR", "TEX"], f"layers {unused}")
    src = prepare.pixels(low.ppd.alb)
    back = prepare.pixels(bpy.data.images.load(found["ALB"]["path"]))
    shown = back[:, :, 3] > 0
    ok((back[shown][:, :3] == src[shown][:, :3]).all(), "ALB is exact on the islands")
    base_a = prepare.pixels(bpy.data.images.load(found["BASE"]["path"]))[:, :, 3] > 0
    ok(not (shown & ~prepare.grow(base_a)).any() and shown.sum() >= base_a.sum() * 0.99,
       "ALB is transparent outside the UV islands (and a few pixels around them)")
    del base_a, shown
    base = prepare.pixels(bpy.data.images.load(found["BASE"]["path"]))
    want = np.round(prepare._srgb(low.ppd.base.mid) * 255)
    hit = base[base[:, :, 3] > 0]
    ok(len(hit) > 1e6 and np.abs(hit[:, :3] - want).max() <= 1, f"BASE is Mid, flat {hit[0]}")
    del src, back, base, hit, data, doc
    old_name = path
    low.name = "Rim"
    links.sync_all()
    path = core.send(low)
    ok(not os.path.exists(old_name) and os.path.basename(path).startswith("Rim_k"),
       "after a rename the old PSD goes")
    low.name = "Wheel"
    links.sync_all()
    path = core.send(low)

    print("PSD layer settings")
    ok(core.psd_layers()["UV"]["detail"] == 4 and core.psd_layers()["BASE"]["detail"] == 4
       and core.psd_layers()["ALB"] == {"on": True, "detail": 1}, "UV + BASE default to 1/4")
    ok(core.ipad_memory(8192) == (6, 6 * 8192 * 8192 * 4), "6 layers at 8K")
    full = os.path.getsize(path)
    core.set_psd_layer("NOR", on=False)
    core.set_psd_layer("UV", on=False)
    core.save_config(send_size=4096)
    ok(core.ipad_memory() == (5, 5 * 4096 * 4096 * 4), "NOR off at 4K: 5 layers (UV stays)")
    path = core.send(low)
    with open(path, "rb") as f:
        data = f.read()
    doc = compose.PSD(data)
    top = [n.name for n in reversed(doc.roots)]
    ok(top == [f"UV layout k{okey}", "SHD", "TEX", "ALB", "BASE"], f"NOR left out {top}")
    uv = doc.pixels(doc.roots[-1], 0, doc.H)
    ok(doc.W == 4096 and not (uv[..., 3] > 0).any(), "4K; UV off is empty, still has the key")
    found, unused, size = STACK.extract(data, kinds=("ALB", "BASE"), stage=stage)
    base = prepare.pixels(bpy.data.images.load(found["BASE"]["path"]), 4096)
    blocks = base.reshape(1024, 4, 1024, 4, 4)
    ok((blocks == blocks[:, :1, :, :1]).all(), "BASE at 1/4: 4 x 4 blocks")
    ok(os.path.getsize(path) < full / 3, f"smaller: {os.path.getsize(path) / 1e6:.0f} MB "
                                         f"from {full / 1e6:.0f} MB")
    del data, doc, uv, base, blocks
    core.save_config(psd_layers={}, send_size=8192)     # back to the defaults
    path = core.send(low)

    print("rebake and send")
    before = os.path.getmtime(path)
    bpy.ops.ppd.bake(object_name=low.name, send=True)
    ok(os.path.getmtime(path) > before, "baked, then the PSD is sent again")
    names(low)

    print("pc setup")
    prog = r"C:\Program Files\Blender.exe"
    good = {"nets": [{"ip": "10.8.0.2", "name": "VPN", "hardware": False, "category": "Public"},
                     {"ip": "192.168.1.5", "name": "Ethernet", "hardware": True,
                      "category": "Private"}],
            "share": r"c:\ppd_procreate", "server": "Running", "user": r"PC\me",
            "rules": [{"name": "a", "program": prog, "port": "8799", "profile": "Private"},
                      {"name": "b", "program": "Any", "port": "445", "profile": "Any"}]}
    checks, ip = pc.evaluate(good, r"C:\PPD_Procreate", prog.upper(), 8799)
    ok(ip == "192.168.1.5" and all(c[1] for c in checks), "ready, the VPN is not picked")
    for key, change in (("share", {"share": r"D:\else"}), ("link", {"rules": []}),
                        ("files", {"rules": []}), ("service", {"server": "Stopped"}),
                        ("net", {"nets": []})):
        c = {k: o for k, o, _t in pc.evaluate({**good, **change}, r"C:\PPD_Procreate", prog, 8799)[0]}
        ok(not c[key], f"{key} missing is seen")
    acc = {"name": "ppdipad", "exists": True, "ours": True, "enabled": True, "access": True}
    c = dict((k, (o, t)) for k, o, t in pc.evaluate({**good, "account": acc},
                                                    r"C:\PPD_Procreate", prog, 8799)[0])
    ok(c["account"][0] and "ppdipad" in c["account"][1], "the iPad account is a check")
    for change, word in (({"exists": False}, "not made"), ({"ours": False}, "did not make"),
                         ({"enabled": False}, "switched off"), ({"access": False}, "may not")):
        c = dict((k, (o, t)) for k, o, t in pc.evaluate(
            {**good, "account": {**acc, **change}}, r"C:\PPD_Procreate", prog, 8799)[0])
        ok(not c["account"][0] and word in c["account"][1], c["account"][1])
    ok(pc.NAME_RE.match("ppdipad") and not pc.NAME_RE.match("a b") and
       not pc.NAME_RE.match("x"), "account names")
    pw = pc.new_password()
    ok(len(pw) == 12 and not set(pw) & set("0O1lI"), "a password easy to read back")
    f = pc.password_file(pw)
    ok(open(f, encoding="utf-8").read() == pw, "the password file")
    os.remove(f)
    s = core.pc_script(pc._ACCOUNT, PWFILE=f)
    ok("%" not in s.replace("%COMPUTERNAME", "") and "iPad access to PPD_Procreate" in s,
       "the account script is filled")
    ok("%" not in core.pc_script(pc._ACCOUNT_REMOVE), "and the remove script")
    ok(pc.test_login("ppd_nobody_here", "wrong-password") != 0, "a wrong login is told")
    ok(core.account() == ("ppdipad", ""), "no password until one is set")
    core.save_config(ipad_user="ppdipad", ipad_password="Secret12345")
    ok(core.account() == ("ppdipad", "Secret12345") and core.token(), "kept with the token")
    one = dict(good, rules=good["rules"][0], nets=good["nets"][1])
    ok(pc.evaluate(one, r"C:\PPD_Procreate", prog, 8799)[1] == "192.168.1.5", "a single entry")
    ok(pc.quote("a'; calc") == "'a" + "'" * 2 + "; calc'", "quoted as text")
    core.monitor.user = r"PC\o'hara"
    for s in (pc._SETUP, pc._REMOVE):
        ok("%" not in core.pc_script(s), "every placeholder is filled")
    core.monitor.user = ""
    import socket
    ok(core.host() == socket.gethostname().removesuffix(".local") + ".local", "the PC by name")
    ok(f"//{core.host()}:" in core.address() and
       core.smb_address() == f"smb://{core.host()}/{pc.SHARE}", "page and folder: one address")
    bpy.context.window_manager.ppd_link_host = "192.168.1.5"
    ok("192.168.1.5" in core.address() and "192.168.1.5" in core.smb_address(), "a typed address wins")
    bpy.context.window_manager.ppd_link_host = ""
    core.check_pc = lambda follow=0.0: None

    print("live link")
    core.start()
    url = f"http://127.0.0.1:{core.PORT}"

    def call(u, body=None, headers=None):
        """Request in a thread while this thread plays Blender's timer."""
        res = {}

        def go():
            try:
                r = urllib.request.urlopen(urllib.request.Request(u, body, headers or {}),
                                           timeout=120)
                res.update(code=r.status, body=r.read())
            except urllib.error.HTTPError as e:
                res.update(code=e.code, body=e.read())
        th = threading.Thread(target=go)
        th.start()
        while th.is_alive():
            core.tick()
            time.sleep(0.05)
        return res

    ok(call(url + "/")["code"] == 403, "no token, no entry")
    ok(call(url + "/upload?t=wrong", b"x" * 10)["code"] == 403, "wrong token, no entry")
    ok(b"PPD LiveLink" in call(url + "/?t=testtoken")["body"], "page")
    import json as _json
    st = _json.loads(call(url + "/state?t=testtoken")["body"])
    ok(st["pc"]["user"] == "ppdipad" and st["pc"]["password"] == "Secret12345" and
       st["pc"]["pcname"], "the page shows the iPad account and the PC's name")
    r = call(url + "/psd/Wheel.psd?t=testtoken")
    ok(r["body"][:4] == b"8BPS", "PSD download")

    n = 512
    rng = np.random.default_rng(1)
    shd = np.zeros((n, n, 4), np.uint8)
    shd[100:200, 100:300] = rng.integers(1, 255, (100, 200, 4), np.uint8)
    p = os.path.join(tmp, "x.psd")
    psd.write(p, n, [("SHD", shd, 255, True), ("TEX", None, 255, True), ("Sketch", shd, 255, True)],
              shd)
    with open(p, "rb") as f:
        body = f.read()
    found, _u, _s = STACK.extract(body, kinds=("SHD",), stage=stage)
    ok((prepare.pixels(bpy.data.images.load(found["SHD"]["path"]), n) == shd).all(),
       "PSD round trip is exact")

    def form(name, data):
        sep = b"----XyZ"
        head = f'\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n' \
               "Content-Type: application/octet-stream\r\n\r\n"
        return (b"--" + sep + head.encode() + data + b"\r\n--" + sep + b"--\r\n",
                {"Content-Type": "multipart/form-data; boundary=" + sep.decode()})

    r = call(url + "/upload?t=testtoken", *form("Wheel.psd", body))
    print("  ", r["body"].decode().encode("ascii", "replace").decode())
    ok(low.ppd.shd is not None and low.ppd.tex is not None, "SHD in, the emptied TEX too")
    ok(low.ppd.tex.pixels[3] == 0 and b"TEX is empty" in r["body"], "... transparent, and named")
    ok(tuple(low.ppd.shd.size) == (8192, 8192), "scaled to 8K")
    ok(b"Sketch" in r["body"], "unused layer is named")
    names(low)
    png = os.path.join(tmp, "x.png")
    psd.write_png(png, shd)
    with open(png, "rb") as f:
        r = call(url + "/upload?t=testtoken", *form("TEX_Wheel.png", f.read()))
    ok(low.ppd.tex is not None, "TEX_ png")
    call(url + "/upload?t=testtoken", *form("Untitled Artwork.psd", body))
    ok(len(core.inbox) == 1, "unknown canvas waits")
    core.drop(core.inbox[0])

    def stream():       # urllib sends an iterable body chunked, as the iPad does
        for i in range(0, len(body), 5000):
            yield body[i:i + 5000]
    r = call(url + "/upload?t=testtoken", stream(), {"Content-Type": "application/octet-stream"})
    ok(r["code"] == 200 and core.inbox[0]["stem"] == "Untitled", "streamed upload")
    core.drop(core.inbox[0])
    r = call(url + "/upload?t=testtoken&object=Wheel&name=Anything%20(1).psd", body,
             {"Content-Type": "application/octet-stream"})
    ok(b"Wheel: " in r["body"] and b"SHD" in r["body"] and not core.inbox,
       "Send back goes to its object")
    ok(core.server.requests[-1]["received"] == len(body), "upload is noted")
    r = call(url + "/upload?t=testtoken", b"")
    ok(r["code"] == 400 and b"empty file" in r["body"], "empty upload is named")
    call(url + "/upload?t=testtoken", *form("Untitled Artwork.psd", body))
    bpy.ops.ppd.inbox_assign(item_id=core.inbox[0]["id"], object_name=low.name)
    ok(not core.inbox and core.find_object("Untitled_Artwork") == low, "and is remembered")
    names(low)
    r = call(url + f"/upload?t=testtoken", *form(f"Anything_k{okey} (2).psd", body))
    ok(b"Wheel: " in r["body"] and b"SHD" in r["body"], "the key in the name finds it")
    r = call(url + "/upload?t=testtoken", *form("Other_k0123ab.psd", body))
    ok(len(core.inbox) == 1, "a key of another .blend waits")
    core.drop(core.inbox[0])
    keyed = os.path.join(tmp, "uv.psd")
    psd.write(keyed, n, [(f"UV layout k{okey}", shd, 64, True), ("SHD", shd, 255, True)], shd)
    with open(keyed, "rb") as f:
        keyed = f.read()
    r = call(url + "/upload?t=testtoken", *form("Renamed in Procreate.psd", keyed))
    ok(b"Wheel: " in r["body"] and b"SHD" in r["body"], "or the key in the UV layer's name")
    grouped = os.path.join(tmp, "g.psd")
    psd.write(grouped, n, [{"name": "TEX", "opacity": 128, "children": [
        {"name": "a", "px": shd, "blend": "mul "}, {"name": "b", "px": shd}]},
        {"name": "ALB", "children": [{"name": "x", "px": shd, "blend": "scrn"}]}], shd)
    with open(grouped, "rb") as f:
        r = call(url + "/upload?t=testtoken", *form(f"Wheel_k{okey}.psd", f.read()))
    ok(low.ppd.tex_blend == 'MIX' and abs(low.ppd.tex_opacity - 128 / 255) < 1e-6,
       "TEX: the group's opacity is kept for Blender")
    ok(low.ppd.alb_blend == 'SCREEN' and b"Screen" in r["body"], "ALB: its one layer's Screen")
    names(low)

    print("watched folder")

    def wait(cond, sec=40):
        end = time.time() + sec
        while time.time() < end and not cond():
            core.tick()
            time.sleep(0.05)
        return cond()

    shd_file = idn.abspath(low.ppd.shd)
    for name in ("Wheel.psd", "Wheel (1).psd"):
        before = os.path.getmtime(shd_file)
        with open(os.path.join(drive, name), "wb") as f:
            f.write(body)
        ok(wait(lambda: os.path.getmtime(shd_file) != before), name + " is imported")
        ok(wait(lambda: len(core.watcher.done) > 0 and any(name in k for k in core.watcher.done)), "and noted")
        src = os.path.join(drive, name)
        ok(wait(lambda: watch.received(src)), "and copied to Received")
        ok(os.path.isfile(src), "the iPad's file stays: its overwrite of the name must work")
        ok(not core.newest_psd(low, fresh=True), "Receive is off: nothing new waits")
    before = os.path.getmtime(shd_file)
    with open(os.path.join(drive, "Renamed.psd"), "wb") as f:
        f.write(keyed)
    ok(wait(lambda: os.path.getmtime(shd_file) != before), "the UV layer's key, in the folder")
    ok(os.path.isfile(path), "the outbox is not imported")
    with open(os.path.join(drive, "Nobody.psd"), "wb") as f:
        f.write(body)
    ok(wait(lambda: any("Nobody" in x for x in core.log_lines)), "a stranger is left alone")
    ok(os.path.isfile(os.path.join(drive, "Nobody.psd")), "and kept")
    name = os.path.join(drive, "Wheel.psd")    # the iPad overwrites an imported one, holds it open
    with open(name, "wb") as f:
        f.write(body)
    held = open(name, "rb")
    before = os.path.getmtime(shd_file)
    ok(wait(lambda: os.path.getmtime(shd_file) != before), "an overwrite is imported, held open")
    ok(wait(lambda: watch.received(name)), "and its new copy is in Received")
    held.close()
    ok(os.path.isfile(name), "a file in use stays")
    before = os.path.getmtime(shd_file)
    core.stop()
    core.start()
    wait(lambda: False, 10)
    ok(os.path.getmtime(shd_file) == before and not core.inbox, "nothing is imported twice")
    core.stop()
    qr.encode("http://192.168.178.20:8770/?t=abcdefghijkl")

    print("save copy / save as fork")
    bpy.ops.wm.save_mainfile()
    key0, alb0 = low.ppd.key, idn.abspath(low.ppd.alb)
    ok(links.home() and links.same(links.home(), first), "the keys' home is this .blend")
    copy_path = os.path.join(tmp, "VHC_Copy.blend")
    bpy.ops.ppd.fork_save(filepath=copy_path, copy=True)
    ok(os.path.isfile(copy_path) and links.same(bpy.data.filepath, first), "Save Copy saved")
    ok(low.ppd.key == key0 and links.same(idn.abspath(low.ppd.alb), alb0) and
       links.same(links.home(), first), "and this session stays the original")
    albs = sorted(f for f in os.listdir(os.path.join(tmp, "textures"))
                  if f.startswith("ALB_Wheel_k"))
    ok(len(albs) == 2, f"the copy has its own ALB {albs}")
    names(low)
    second_dir = os.path.join(tmp, "test")
    os.makedirs(second_dir)
    second = os.path.join(second_dir, "VHC_Other.blend")
    bpy.ops.ppd.fork_save(filepath=second)
    ok(links.same(bpy.data.filepath, second) and low.ppd.key != key0, "Save As: new keys")
    ok(os.path.isfile(alb0), "the original's files stay")
    ok(links.same(os.path.dirname(idn.abspath(low.ppd.alb)), os.path.join(second_dir, "textures"))
       and low.ppd.alb.filepath.startswith("//textures"), "beside the new .blend, relative")
    ok(not links.locked(), "a fork is not locked")
    names(low)
    bpy.ops.wm.open_mainfile(filepath=second)
    low = idn.objects()[0]
    names(low)
    bpy.ops.wm.open_mainfile(filepath=first)
    low = idn.objects()[0]
    ok(low.ppd.key == key0 and links.same(idn.abspath(low.ppd.alb), alb0) and
       not links.locked(), "the original is as it was")

    print("save as, use this file's textures")
    n_tex = len(os.listdir(os.path.join(tmp, "textures")))
    shared_dir = os.path.join(tmp, "backup", "071226")
    os.makedirs(shared_dir)
    shared = os.path.join(shared_dir, "VHC_Shared.blend")
    bpy.ops.ppd.fork_save(filepath=shared, textures='SHARE')
    low = idn.objects()[0]
    ok(links.same(bpy.data.filepath, shared) and low.ppd.key == key0, "Save As shared: same keys")
    ok(len([f for f in os.listdir(os.path.join(tmp, "textures"))
            if f != links.SHARED]) == n_tex and
       not os.path.isdir(os.path.join(shared_dir, "textures")), "nothing copied")
    ok(links.same(idn.tex_dir(), os.path.join(tmp, "textures")) and
       links.same(idn.abspath(low.ppd.alb), alb0), "it paints into the original's textures")
    ok(not links.locked(), "and is not locked")
    links._tick()
    ok(os.path.isfile(alb0), "a sync leaves them where they are")
    bpy.ops.wm.open_mainfile(filepath=shared)
    low = idn.objects()[0]
    ok(links.same(idn.tex_dir(), os.path.join(tmp, "textures")) and not links.locked() and
       links.same(idn.abspath(low.ppd.alb), alb0), "still so when opened again")
    bpy.ops.wm.open_mainfile(filepath=first)
    shared_copy = os.path.join(shared_dir, "VHC_SharedCopy.blend")
    bpy.ops.ppd.fork_save(filepath=shared_copy, copy=True, textures='SHARE')
    ok(os.path.isfile(shared_copy) and links.same(bpy.data.filepath, first) and
       links.same(links.home(), first) and not idn.scene_data().tex_folder,
       "Save Copy shared: this session stays the original")
    low = idn.objects()[0]

    print("shared textures are safe")
    for path in (first, shared):            # the original, and the .blend made from it
        who = os.path.basename(path)
        bpy.ops.wm.open_mainfile(filepath=path)
        low = idn.objects()[0]
        psd0 = idn.psd_path(low)
        had_psd = os.path.isfile(psd0)
        if not had_psd:
            with open(psd0, "wb") as f:
                f.write(b"psd")
        low.name = "Renamed"
        links.sync_all()
        want = idn.tex_path(low, "ALB")
        ok(os.path.isfile(alb0) and os.path.isfile(psd0), f"{who}: a rename leaves the shared files")
        ok(links.same(idn.abspath(low.ppd.alb), want) and os.path.isfile(want) and
           os.path.isfile(idn.psd_path(low)), f"{who}: ... and has its own under the new name")
        with open(want, "rb") as f:
            mine = f.read()
        low.name = "Wheel"
        links.sync_all()
        ok(links.same(idn.abspath(low.ppd.alb), want), f"{who}: a taken name is not replaced")
        with open(want, "rb") as f:
            ok(f.read() == mine, f"{who}: ... and its file is untouched")
        links.set_aside(want)
        bpy.data.objects.remove(low)
        found = cleanup.collect()
        ok(not found["unused"] and not found["previous"] and cleanup.shared(),
           f"{who}: Clean Up leaves shared textures alone {found}")
        os.remove(idn.tex_dir() + "/_previous/" + os.path.basename(want))
        for f in os.listdir(idn.tex_dir()):
            if "_Renamed_" in f or f.startswith("Renamed_"):
                os.remove(os.path.join(idn.tex_dir(), f))
        if not had_psd:
            os.remove(psd0)
    record = os.path.join(tmp, "textures", links.SHARED)
    with open(record, "w") as f:
        f.write("{half")
    ok(links.key_shared(key0), "an unreadable record counts as shared")
    os.remove(record)
    bpy.ops.wm.open_mainfile(filepath=first)
    ok(not links.key_shared(key0), "no record: not shared")
    low = idn.objects()[0]

    print("lock")
    third = os.path.join(tmp, "VHC_Third.blend")
    bpy.ops.wm.save_as_mainfile(filepath=third)     # around the add-on: no fork
    low = idn.objects()[0]
    ok(links.locked() and links.problems(), "a Save As without a fork is locked")
    ok(not bpy.ops.ppd.bake.poll() and not bpy.ops.ppd.setup_current.poll(), "bake waits")
    low.name = "Hub"
    links._tick()
    ok(low.ppd.synced == "Wheel", "no renames while locked")
    low.name = "Wheel"
    try:
        core.send(low)
        ok(False, "send is refused")
    except RuntimeError:
        pass
    bpy.ops.ppd.fork_save()                         # Fork Textures, in place
    ok(not links.locked() and links.same(bpy.data.filepath, third) and low.ppd.key != key0,
       "Fork Textures unlocks")
    ok(os.path.isfile(alb0), "and leaves the original's files")
    names(low)
    inc = os.path.join(tmp, "VHC_Third2.blend")
    bpy.ops.wm.save_as_mainfile(filepath=inc)
    ok(not links.locked(), "Save Incremental continues the file")
    links.adopt_home()
    ok(links.same(links.home(), inc), "and becomes the keys' home")
    moved = os.path.join(tmp, "VHC_Moved.blend")
    bpy.ops.wm.save_as_mainfile(filepath=moved)
    ok(links.locked(), "a new name is locked while the other is there")
    os.remove(inc)
    ok(not links.locked(), "the other is gone (moved): nothing to share with")

    print("upgrade old names")
    s = idn.scene_data()
    s.central = idn.file_stem()                     # an old file, named after itself
    old_name = s.central + ".Wheel"
    texdir = idn.tex_dir()
    legacy = {}
    for k in idn.KINDS:
        img = idn.image(low, k)
        if img is None:
            continue
        legacy[k] = os.path.join(texdir, f"{k}_{old_name}.png")
        shutil.copy2(idn.abspath(img), legacy[k])
        os.remove(idn.abspath(img))
        img.filepath = f"//textures/{k}_{old_name}.png"
    low.name = low.ppd.synced = old_name
    ok(links.legacy() and links.problems(), "old names are seen")
    links._tick()
    ok(low.name == old_name, "the timer leaves an old file alone")
    key = low.ppd.key
    fixed, left = links.check_and_fix()
    ok(low.name == "Wheel" and not links.legacy() and low.ppd.key == key,
       f"the file name comes off, the key stays {left}")
    ok(all(os.path.isfile(p) for p in legacy.values()) and
       all(os.path.isfile(idn.tex_path(low, k)) for k in legacy), "copied, not moved")
    names(low)
    legacy = legacy["ALB"]

    print("check all links")
    low.ppd.material.name = "Broken"
    low.ppd.material.node_tree.nodes["PPD_NOR"].image = None
    low.ppd.nor = None
    ok(len(links.problems()) >= 2, "problems are seen")
    fixed, left = links.check_and_fix()
    ok(not left, f"all corrected {left}")
    names(low)

    print("clean up")
    texdir = idn.tex_dir()
    gone = os.path.join(texdir, f"ALB_Gone_k{idn.new_key()[:6]}.png")   # a deleted object's
    other = os.path.join(texdir, "ALB_Else_k0123ab.png")                # another .blend's
    for f in (gone, other):
        with open(f, "wb") as fh:
            fh.write(b"x")
    found = cleanup.collect()
    ok(gone in found["unused"] and other not in found["unused"], "only this .blend's files")
    ok(legacy in found["unused"], "and its old-named files, once upgraded")
    ok(alb0 not in found["unused"], "the original's files stay")
    ok(not any(idn.abspath(idn.image(low, k)) in found["unused"] for k in idn.KINDS
               if idn.image(low, k)), "used files stay")
    os.makedirs(os.path.join(texdir, "_previous"), exist_ok=True)
    prev = os.path.join(texdir, "_previous", f"SHD_Wheel_k{idn.short_key(low)}.png")
    with open(prev, "wb") as fh:
        fh.write(b"x")
    ok(prev in cleanup.collect()["previous"], "previous copies are found")
    ok(cleanup.recycle([gone]) == 1 and not os.path.exists(gone), "to the Recycle Bin")


code = 0
try:
    run()
    print("ALL OK")
except Exception:
    traceback.print_exc()
    code = 1
finally:
    core.stop()
    try:
        addon.unregister()
    except Exception:
        traceback.print_exc()
        code = 1
    shutil.rmtree(tmp, ignore_errors=True)
sys.stdout.flush()
os._exit(code)
