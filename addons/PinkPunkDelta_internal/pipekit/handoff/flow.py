"""Master and working files hand pieces to each other through files in <work>/<handoff>,
matched by the piece's key, never by its name.

Master        send_new      placeholders -> a working file, new or not; their source
                            (high-poly) goes to <high>/ (linked there) and leaves the master.
Working file  send_back     every piece (mesh, modifiers, shading, weights) -> <file>.back.blend
                            + .json.
Master        receive       a piece the master has: only its mesh, modifiers and shading are
                            replaced - the object, its parent, constraints and Armature
                            modifiers stay. Weights: the working file's when it has any (it
                            got the rig), else the master's carried over to the new mesh.
                            A new piece lands in a collection named after its working file,
                            bound to the rig when its vertex groups name its bones.
Master        send_out      the rigger's mesh (with weights) of the selected pieces ->
                            <file>.out.blend; save the master first, so the rig can be linked.
Working file  receive_from  each piece takes the master's mesh (the old one goes to 'old
              _master       version'), new pieces arrive with their linked source, and the
                            rig is linked from the master as a library override.

    flow = Handoff(Layout("my_project.json"), MyAdapter())
"""
import os
import subprocess
import time

import bpy

from ..core import files
from . import blendio, pieces as pc, rig as rg

WORKER = os.path.join(os.path.dirname(__file__), "worker.py")


class Handoff:
    old_collection = "old version"
    rig_collection = "Rig (master)"
    high_collection = "High"
    pieces_collection = "Pieces"
    space_key = "pipekit_layout"        # scene ID property: this working file's space
    taken_key = "pipekit_out_taken"     # scene ID property: the last Send Out this file took

    def __init__(self, layout, adapter, worker_module="", **names):
        """worker_module: the add-on's module (dotted, below its package) a background
        Blender calls to make a new working file: worker_prepare(), worker_saved() and
        receive_from_master() (see worker.py). names: override the class's names."""
        self.lay, self.ad, self.worker_module = layout, adapter, worker_module
        for k, v in names.items():
            if not hasattr(self, k):
                raise TypeError(f"Unknown name {k}")
            setattr(self, k, v)

    # -------------------------------------------------------------- helpers
    def st(self, o):
        return self.ad.state(o)

    def by_key(self):
        return {self.st(o).key: o for o in self.ad.pieces() if self.st(o).key}

    def pieces_here(self):
        return sorted(self.ad.pieces(), key=lambda o: o.name)

    def space(self):
        return pc.space(self.space_key)

    def set_space(self, m):
        pc.set_space(self.space_key, m)

    def link_high(self, lib_rel, name):
        """A source from <high>, linked here (once) in the High collection."""
        path = self.lay.abs(lib_rel)
        try:
            o = blendio.link_object(path, name)
        except RuntimeError:
            if not os.path.isfile(path):
                raise RuntimeError(f"No high-poly at {lib_rel}")
            raise RuntimeError(f"{lib_rel} has no object '{name}'")
        if not o.users_scene:
            blendio.collection(self.high_collection).objects.link(o)
        return o

    def link_rig(self, name, master_rel):
        path = self.lay.abs(master_rel)
        if not os.path.isfile(path) and rg.find_rig(name, path) is None:
            raise RuntimeError(f"No master at {master_rel}")
        return rg.link_rig(name, path, self.rig_collection)

    def find_rig(self, name, master_rel):
        return rg.find_rig(name, self.lay.abs(master_rel))

    def write_high(self, obj):
        """A source written to <high>/<name>.blend, its textures to <high>/textures (obj's
        images point there now). Returns the .blend."""
        root = self.lay.root()
        if not root or obj.library is not None or obj.type != 'MESH':
            raise RuntimeError("Only a local mesh of a project file")
        lib = os.path.join(self.lay.high_dir(), blendio.safe_name(obj.name) + ".blend")
        from . import sources
        return sources.write_library(obj, lib, os.path.join(self.lay.high_dir(), "textures"))

    # -------------------------------------------------------------- working file -> master
    def send_back(self):
        """Every piece of this working file -> the master's inbox. Returns how many."""
        rel = self.lay.this_rel()
        if self.lay.role() != 'WORK':
            raise RuntimeError("Send Back is for working files of a project")
        here = self.pieces_here()
        if not here:
            raise RuntimeError("No pieces here: set up objects first")
        blend, js = self.lay.back_paths(rel)
        copies, info = [], []
        lay = self.space()
        with rg.rest_pose():
            for o in here:
                c = pc.travel_copy(o)
                self.ad.clean_copy(c)
                c.matrix_world = lay @ o.matrix_world       # copies travel in the master's space
                self.st(c).work_file = rel
                copies.append(c)
                info.append({"key": self.st(o).key, "name": o.name, **self.ad.info(o),
                             "copy": c.name, "rig": rg.rig_name(o),
                             "weights": pc.weights_print(o), "base": self.st(o).base_weights})
        try:
            blendio.write(blend, copies)
        finally:
            pc.remove_copies(copies)
        extra = self.ad.back_extra()
        for o in here:
            self.st(o).sent = pc.mesh_print(o)
        files.write_json(js, {"time": time.time(), "work": rel, "by": files.who(),
                              "pieces": info, **extra})
        return len(here)

    def back_waiting(self):
        """[(working file, its Send Back json, new since this master took it)]."""
        out = []
        ps = self.ad.pieces()
        for rel in self.lay.work_files():
            _blend, js = self.lay.back_paths(rel)
            data = files.read_json(js)
            if not data:
                continue
            stamp = str(data.get("time", ""))
            mine = [o for o in ps if self.st(o).work_file == rel]
            new = not mine or any(self.st(o).received != stamp for o in mine) or \
                {p["key"] for p in data.get("pieces", [])} - {self.st(o).key for o in mine}
            out.append((rel, data, bool(new)))
        return out

    def weight_conflict(self, m, info):
        return pc.weight_conflict(m, info.get("weights", ""), info.get("base", ""))

    def receive_conflicts(self, rel):
        """The pieces whose weights clash on a Receive from `rel` (see weight_conflict)."""
        _blend, js = self.lay.back_paths(rel)
        data = files.read_json(js)
        by_key = self.by_key()
        return [by_key[p["key"]].name for p in data.get("pieces", [])
                if p.get("key") in by_key and self.weight_conflict(by_key[p["key"]], p)]

    def receive(self, rel, weights='WORK'):
        """The master takes what working file `rel` sent back. Returns the report lines.
        weights: whose weights win where both changed them ('WORK' or 'MASTER')."""
        if self.lay.role() != 'MASTER':
            raise RuntimeError("Receive is for the master")
        blend, js = self.lay.back_paths(rel)
        data = files.read_json(js)
        if not data or not os.path.isfile(blend):
            raise RuntimeError(f"{rel} sent nothing back yet")
        self.ad.took_back(data)
        by_key = self.by_key()      # before the load
        before = blendio.snapshot()
        items = data.get("pieces", [])
        incoming = blendio.append_objects(blend, [p["copy"] for p in items])
        infos = {p["key"]: p for p in items}
        stamp = str(data.get("time", ""))
        report, updated, added = [], [], []
        with self.ad.paused(), rg.rest_pose():
            for c in incoming:
                info = infos.get(self.st(c).key, {})
                m = by_key.get(self.st(c).key)
                if m is not None:
                    token = self.ad.before_take(m)
                    pc.take_over(m, c, report, self.weight_conflict(m, info), weights,
                                 self.ad.copy_extra)
                    self.ad.after_take(m, token)
                    bpy.data.objects.remove(c)
                    updated.append(m)
                else:
                    blendio.collection(self.lay.stem(rel)).objects.link(c)
                    c.name = info.get("name", c.name)          # copies are 'A.001'
                    c.data.name = c.name
                    self.st(c).work_file = rel
                    added.append(c)
                    if c.vertex_groups:             # split off a rigged piece: rig it too
                        r = bpy.data.objects.get(info.get("rig", ""))
                        if r is None or r.type != 'ARMATURE' or r.library is not None:
                            r = rg.pick_rig([g.name for g in c.vertex_groups])
                        if r is not None:
                            rg.bind(c, r)
                            report.append(f"{c.name}: rigged to {r.name} (its weights came "
                                          "along)")
            for o in updated + added:
                self.st(o).work_file = rel
                self.st(o).received = stamp
                self.ad.received(o)
        blendio.purge_new(before)
        keys = {c["key"] for c in items}
        gone = [o.name for o in self.ad.pieces()
                if self.st(o).work_file == rel and self.st(o).key not in keys]
        lines = [f"{rel}: {len(updated)} updated, {len(added)} new"
                 + (f", {len(gone)} no longer there" if gone else "")]
        unrigged = [o.name for o in added if rg.rig_of(o) is None]
        if unrigged:
            lines.append("New, not rigged yet: " + ", ".join(unrigged))
        if gone:
            lines.append("Gone in the working file (kept here): " + ", ".join(gone))
        return lines + report

    # -------------------------------------------------------------- master -> working file
    def send(self, rel, objs, highs=None):
        """objs' meshes (weights included, no rig) -> <rel>.out.blend + .json. highs: {object:
        {"lib", "name"}} - the source each new piece bakes from."""
        blend, js = self.lay.out_paths(rel)
        copies, info = [], []
        with rg.rest_pose():
            for o in objs:
                new = self.st(o).work_file != rel       # a placeholder: its modifiers come along
                c = pc.travel_copy(o, keep_modifiers=new)
                self.ad.clean_copy(c)
                copies.append(c)
                info.append({"key": self.st(o).key, "name": o.name, "copy": c.name,
                             "rig": rg.rig_name(o), "high": (highs or {}).get(o)})
        try:
            blendio.write(blend, copies)
        finally:
            pc.remove_copies(copies)
        files.write_json(js, {"time": time.time(), "master": self.lay.this_rel(),
                              "by": files.who(), "pieces": info})

    def open(self, rel):
        path = self.lay.abs(rel)
        if os.path.isfile(path):
            subprocess.Popen([bpy.app.binary_path, path])

    def work_rel(self, name):
        return self.lay.work_rel(blendio.safe_name(os.path.splitext(name.strip())[0]))

    def send_new(self, objs, name, open_file=True):
        """The master's placeholders objs -> working file `name` (made when there is none).
        Each one's source goes to <high>, is linked there and leaves the master - unless a
        placeholder staying here still bakes from it. Returns (rel, report lines)."""
        if self.lay.role() != 'MASTER':
            raise RuntimeError("Send to Working File is for the master")
        objs = [o for o in objs if o.type == 'MESH' and o.library is None and self.ad.is_piece(o)]
        if not objs:
            raise RuntimeError("Select set-up placeholders")
        rel = self.work_rel(name)
        taken = [o.name for o in objs if self.st(o).work_file and self.st(o).work_file != rel]
        if taken:
            raise RuntimeError("Already in another working file: " + ", ".join(taken))
        path = self.lay.abs(rel)
        new_file = not os.path.isfile(path)
        lines = []
        highs, libs = {}, {}
        for o in objs:
            src = self.st(o).original
            if src is None:
                lines.append(f"{o.name}: no Source Mesh - pick it in the working file")
                continue
            if src not in libs:
                lib = self.write_high(src) if src.library is None else \
                    blendio.lib_path(src.library)
                libs[src] = {"lib": self.lay.rel_any(lib), "name": src.name}
            highs[o] = libs[src]
            if not self.st(o).key:
                self.st(o).key = self.ad.new_key()
        self.send(rel, objs, highs)
        if new_file:
            self.make_work(path)
            lines.insert(0, f"{rel} made with {len(objs)} pieces")
        else:
            lines.insert(0, f"{len(objs)} pieces sent to {rel}: Receive from Master there")
        for o in objs:
            self.st(o).work_file = rel
            self.st(o).original = None
        ps = self.ad.pieces()
        for src, h in libs.items():
            if any(self.st(p).original == src for p in ps):
                lines.append(f"{src.name} stays: another placeholder here bakes from it")
                continue
            lines.append(f"{src.name} -> {h['lib']}, gone from the master")
            blendio.drop(src)
        if open_file:
            self.open(rel)
        return rel, lines

    def make_work(self, path):
        """A new working file at `path`, made in a background Blender: an empty scene that
        takes the master's Send Out at once (pieces, their linked source, the rig)."""
        pkg = self.ad.__class__.__module__.split(".")[0]
        addons = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))))
        cmd = [bpy.app.binary_path, "-b", "--factory-startup", "--python", WORKER, "--",
               path, addons, pkg, self.worker_module]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if "PIPEKIT_NEW_WORK_OK" not in r.stdout:
            tail = (r.stdout + r.stderr).strip().splitlines()[-8:]
            raise RuntimeError("Making the working file failed: " + " | ".join(tail))

    def send_out(self, objs, open_file=True):
        """The master's mesh of objs (weights included) -> their working files. Returns them.
        Save the master first when they are rigged: the working file links the rig from it."""
        if self.lay.role() != 'MASTER':
            raise RuntimeError("Send Out is for the master")
        groups = {}
        for o in objs:
            if self.st(o).work_file:
                groups.setdefault(self.st(o).work_file, []).append(o)
        if not groups:
            raise RuntimeError("None of these pieces came from a working file")
        for rel, group in groups.items():
            self.send(rel, group)
            if open_file:
                self.open(rel)
        return list(groups)

    def out_waiting(self):
        """The master's Send Out for this working file, when not taken yet: its json or None."""
        if self.lay.role() != 'WORK':
            return None
        _blend, js = self.lay.out_paths(self.lay.this_rel())
        data = files.read_json(js)
        if not data:
            return None
        stamp = str(data.get("time", ""))
        taken = bpy.data.scenes[0].get(self.taken_key)
        if taken is not None:
            return data if taken != stamp else None
        keys = {p["key"] for p in data.get("pieces", [])}      # a file from before taken_key
        here = {self.st(o).key: o for o in self.ad.pieces()}
        if any(k not in here or self.st(here[k]).received != stamp for k in keys):
            return data
        return None

    def out_summary(self):
        """What Receive from Master would do: replace / changed (not sent back since) / new
        piece names, the rigs it links, and who sent it."""
        data = self.out_waiting() or {}
        here = {self.st(o).key: o for o in self.ad.pieces()}
        out = {"replace": [], "changed": [], "new": [], "rigs": [], "by": data.get("by", "?")}
        for p in data.get("pieces", []):
            if p.get("rig") and p["rig"] not in out["rigs"]:
                out["rigs"].append(p["rig"])
            w = here.get(p["key"])
            if w is None:
                out["new"].append(p["name"])
                continue
            out["replace"].append(w.name)
            if self.st(w).sent != pc.mesh_print(w):
                out["changed"].append(w.name)
        return out

    def receive_from_master(self):
        """Each piece takes the master's mesh (the old one goes to 'old version'), new pieces
        arrive with their source linked, the rig is linked from the master. Returns lines."""
        data = self.out_waiting()
        if data is None:
            raise RuntimeError("Nothing new from the master")
        blend, _js = self.lay.out_paths(self.lay.this_rel())
        if not os.path.isfile(blend):
            raise RuntimeError("The master's Send Out file is missing")
        items = data.get("pieces", [])
        infos = {p["key"]: p for p in items}
        master = data.get("master") or self.lay.master_rel()
        by_key = self.by_key()      # before the load
        lines = []
        rigs, highs = {}, {}
        with self.ad.paused():
            for p in items:             # linked first: the purge below never sees them
                n = p.get("rig")
                if n and n not in rigs:
                    try:
                        rigs[n] = self.link_rig(n, master)
                        lines.append(f"rig {n} linked from the master")
                    except RuntimeError as e:
                        lines.append(str(e))
                        rigs[n] = None
                h = p.get("high")
                if h and p["key"] not in by_key:
                    try:
                        highs[p["key"]] = self.link_high(h["lib"], h["name"])
                    except RuntimeError as e:
                        lines.append(f"{p['name']}: {e}")
        to_here = self.space().inverted()       # the master's space -> this file's
        for r in rigs.values():
            ref = r.override_library.reference if r is not None else None
            if ref is not None:
                r.matrix_basis = to_here @ ref.matrix_basis
        bpy.context.view_layer.update()
        before = blendio.snapshot()
        incoming = blendio.append_objects(blend, [p["copy"] for p in items])
        stamp = str(data.get("time", ""))
        old_coll = None
        with self.ad.paused():
            for c in incoming:
                info = infos.get(self.st(c).key, {})
                w = by_key.get(self.st(c).key)
                # c was just loaded: its matrix_world is not evaluated yet, its basis is right
                c.matrix_basis = to_here @ c.matrix_basis
                if w is None:               # new: a placeholder of the master
                    blendio.collection(self.pieces_collection).objects.link(c)
                    c.name = info.get("name", c.name)
                    c.data.name = c.name
                    self.st(c).work_file = ""
                    self.st(c).original = highs.get(self.st(c).key)
                    w = c
                    src = self.st(w).original
                    lines.append(f"{w.name}: new" + (f", bakes from {src.name}" if src else ""))
                else:
                    if old_coll is None:
                        old_coll = blendio.collection(self.old_collection)
                        old_coll.hide_viewport = True
                    pc.keep_old(w, old_coll, prepare=self.ad.keep_old)
                    new = pc.swap_mesh(w, c)
                    lines.append(f"{w.name}: the master's mesh ({len(new.vertices)} vertices)")
                r = rigs.get(info.get("rig"))
                if r is not None:
                    rg.bind(w, r)
                self.st(w).received = stamp
                self.st(w).base_weights = pc.weights_print(w)
                self.st(w).sent = pc.mesh_print(w)
        bpy.data.scenes[0][self.taken_key] = stamp
        blendio.purge_new(before)
        return lines
