"""A project folder: the master .blend (the rig) at its top, working files below it, and the
hand-off files between them. Every path stored is relative to the project folder, so the
project works from any drive letter.

<project>/              <config_file> (json: name, master, ...), the master .blend
  <high>/               high-poly sources (and their textures), linked by working files
  <work>/               working files; <work>/<handoff>/ is what they and the master hand over
"""
import os

import bpy

from ..core import files


class Layout:
    def __init__(self, config_file, high="00.HighMesh", work="01.Bake", handoff="_handoff",
                 depth=4):
        self.config_file, self.high, self.work, self.handoff = config_file, high, work, handoff
        self.depth = depth          # how many folders up a .blend may sit below the project
        self._roots = {}

    # -------------------------------------------------------------- where
    def root(self, blend=None):
        """The project folder the .blend is in (or below), '' when none."""
        blend = bpy.data.filepath if blend is None else blend
        if not blend:
            return ""
        d = os.path.dirname(os.path.abspath(blend))
        hit = self._roots.get(d)
        if hit is not None:
            return hit
        found, cur = "", d
        for _ in range(self.depth):
            if os.path.isfile(os.path.join(cur, self.config_file)):
                found = cur
                break
            up = os.path.dirname(cur)
            if up == cur:
                break
            cur = up
        self._roots[d] = found
        return found

    def forget(self):
        self._roots.clear()

    def abs(self, rel):
        root = self.root()
        return os.path.normpath(os.path.join(root, rel)) if root and rel else ""

    def rel(self, path):
        """path relative to the project, '' outside it on another drive or with no project."""
        root = self.root()
        if not root or not path:
            return ""
        try:
            return os.path.relpath(os.path.abspath(path), root).replace("\\", "/")
        except ValueError:          # another drive
            return ""

    def rel_any(self, path):
        """path relative to the project folder, also outside it (../..); '' on another drive."""
        root = self.root()
        if not root or not path:
            return ""
        try:
            return os.path.relpath(os.path.abspath(path), root).replace("\\", "/")
        except ValueError:
            return ""

    def is_master(self, blend=None):
        """The .blend that sits in the project folder itself (the rig)."""
        blend = bpy.data.filepath if blend is None else blend
        root = self.root(blend)
        return bool(root) and os.path.normcase(os.path.dirname(os.path.abspath(blend))) == \
            os.path.normcase(root)

    def role(self):
        """'MASTER', 'WORK' or '' (not in a project)."""
        if not self.root():
            return ""
        return 'MASTER' if self.is_master() else 'WORK'

    def this_rel(self):
        return self.rel(bpy.data.filepath)

    # -------------------------------------------------------------- the project file
    def config(self):
        root = self.root()
        return files.read_json(os.path.join(root, self.config_file)) if root else {}

    def create(self, root, name, master, **extra):
        """Make `root` a project: its folders and config file. `master`: the master .blend's
        file name. Returns the config file's path."""
        for sub in (self.high, os.path.join(self.high, "textures"), self.work):
            os.makedirs(os.path.join(root, sub), exist_ok=True)
        path = os.path.join(root, self.config_file)
        data = files.read_json(path)
        data.update({"name": name, "master": master, "version": 1})
        data.update(extra)
        files.write_json(path, data)
        self.forget()
        return path

    def master_rel(self):
        return self.config().get("master", "")

    def master_path(self):
        m = self.master_rel()
        return self.abs(m) if m else ""

    # -------------------------------------------------------------- working files
    def work_files(self):
        """The project's working files (project-relative)."""
        root = self.root()
        d = os.path.join(root, self.work)
        if not root or not os.path.isdir(d):
            return []
        return sorted(f"{self.work}/{e.name}" for e in os.scandir(d)
                      if e.is_file() and e.name.lower().endswith(".blend"))

    def work_rel(self, stem):
        return f"{self.work}/{stem}.blend"

    def handoff_dir(self):
        return os.path.join(self.root(), self.work, self.handoff)

    @staticmethod
    def stem(rel):
        return os.path.splitext(os.path.basename(rel))[0]

    def back_paths(self, work_rel):
        """What a working file sends back to the master: (.blend, .json)."""
        base = os.path.join(self.handoff_dir(), self.stem(work_rel) + ".back")
        return base + ".blend", base + ".json"

    def out_paths(self, work_rel):
        """What the master sends out to a working file: (.blend, .json)."""
        base = os.path.join(self.handoff_dir(), self.stem(work_rel) + ".out")
        return base + ".blend", base + ".json"

    def high_dir(self):
        return os.path.join(self.root(), self.high)
