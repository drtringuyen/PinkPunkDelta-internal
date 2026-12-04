"""The main-thread side of a device link: files that arrive (an upload, a PSD saved into the
watched folder) are matched to their target and delivered; what matches nothing waits in the
inbox until the user picks its target.

    hub = link.Hub(STACK, MyRouter(), deliver, port=8770, web_dir=..., token=..., folder=...,
                   record=..., name="LiveLink")
    hub.start() / hub.stop()

The add-on gives:
  Router    every target, its name, key and other names; by_key; why it cannot take files now
  deliver   deliver(target, item, kind) -> the message: puts item["files"] in place (and must
            call hub.drop(item) when done, as the files are temporary)
  state()   -> (the page's state dict, {target name: path of its PSD to download})
  hooks     busy() (uploads wait while it is True), blocked() -> '' or why nothing is taken
            now, received(msg) after a delivery (an undo step)."""
import collections
import os
import re
import shutil
import time
import traceback
import uuid

import bpy

from ..devicelink import server as srv
from ..devicelink import watch


def norm(name):
    return re.sub(r"[\s_\-.]+", " ", name.casefold()).strip()


class Router:
    """Which target a file is for. Targets are whatever the add-on delivers to (objects,
    sheets); the router only needs their names and keys. Subclass and fill in."""

    def targets(self):
        return []

    def name(self, t):
        return t.name

    def key(self, t):
        return ""

    def aliases(self, t):
        """Other names t answers to (a canvas name the device gave it)."""
        return ()

    def key_in(self, text):
        """The key in a file name, '' when none."""
        return ""

    def by_key(self, short):
        hits = [t for t in self.targets() if short and self.key(t).startswith(short)]
        return hits[0] if len(hits) == 1 else None

    def problem(self, t):
        """'' or why t cannot take files in this .blend now (another file owns it)."""
        return ""

    def find(self, name, key=""):
        """The target of a file: the key in its name (or `key`, from inside the file), else its
        name, else the one target whose name or alias reads the same. A key of another .blend
        finds nothing here."""
        short = self.key_in(name) or key
        if short:
            return self.by_key(short)
        ts = self.targets()
        for t in ts:
            if self.name(t) == name:
                return t
        n = norm(name)
        hits = [t for t in ts if norm(self.name(t)) == n or
                any(a and norm(a) == n for a in self.aliases(t))]
        return hits[0] if len(hits) == 1 else None

    def key_map(self):
        """{key: name}, read by the watcher's thread (it must not touch bpy)."""
        return {self.key(t): self.name(t) for t in self.targets() if self.key(t)}

    def name_map(self):
        """{normalized name or alias: name}; a name two targets answer to is left out."""
        names, taken = {}, set()
        for t in self.targets():
            for n in {norm(self.name(t)), *(norm(a) for a in self.aliases(t) if a)} - {""}:
                if n in names:
                    taken.add(n)
                names[n] = self.name(t)
        for n in taken:
            del names[n]
        return names


class Hub:
    def __init__(self, stack, router, deliver, *, port, web_dir, token, folder, record,
                 state=None, name="LiveLink", hint="Scan the QR code in Blender again",
                 pick_hint="pick its target in Blender", noun="target", prefix="pipekit_link_",
                 auto=lambda: True, busy=lambda: False, blocked=lambda: "",
                 received=None, on_start=None, log_prefix=None):
        """port: a number, or port() -> one (read at start). folder() -> the watched folder;
        record() -> the json remembering what it took in; token() -> the address's token.
        auto() False: arrivals only announced."""
        self.stack, self.router, self.deliver = stack, router, deliver
        self._port, self.web_dir, self.token = port, web_dir, token
        self.folder, self.record, self.state = folder, record, state or (lambda: ({}, {}))
        self.name, self.hint, self.pick_hint, self.prefix = name, hint, pick_hint, prefix
        self.noun = noun
        self.auto, self.busy, self.blocked = auto, busy, blocked
        self.received, self.on_start = received, on_start
        self.log_prefix = log_prefix or name
        self.server = None
        self.watcher = None
        self.inbox = []             # dicts: id, stem, psd, files {kind or '': path}
        self.log_lines = collections.deque(maxlen=30)
        self._last = 0.0
        self._cache = {}            # target name -> (time, path): panels ask on every redraw
        self._tick = self.tick      # one bound method: timers know a function by its identity
        kinds = "|".join(map(re.escape, stack.kinds))
        self._kind_re = re.compile(rf"({kinds})[\s_\-.]+(.+)", re.I)

    @property
    def port(self):
        return self._port() if callable(self._port) else self._port

    # -------------------------------------------------------------- log
    def log(self, msg):
        self.log_lines.appendleft(time.strftime("%H:%M:%S ") + msg)
        print(f"[{self.log_prefix}]", msg.encode("ascii", "replace").decode())

    # -------------------------------------------------------------- files that arrive
    def split_kind(self, stem):
        """'SHD_Wheel' -> ('SHD', 'Wheel'); ('', stem) when it names no kind."""
        m = self._kind_re.match(stem)
        return (m.group(1).upper(), m.group(2)) if m else ("", stem)

    def drop(self, item):
        for p in item["files"].values():
            try:
                os.remove(p)
            except OSError:
                pass
        if item in self.inbox:
            self.inbox.remove(item)

    def receive(self, item):
        """A file from the device. Returns the text the device shows."""
        why = self.blocked()
        if why:
            self.drop(item)
            return "⚠ " + why
        kind, name = ("", item["stem"]) if item["psd"] else self.split_kind(item["stem"])
        t = self.router.find(name, item.get("key", ""))
        if t is not None and self.router.problem(t):
            self.drop(item)         # not taken: the watcher tries again, for its own file
            msg = f"⏳ {self.router.problem(t)}: open that file with {self.name} on"
            self.log(msg)
            return msg
        if t is not None and (item["psd"] or kind):
            return self.deliver(t, item, kind)
        for old in [i for i in self.inbox if i["stem"] == item["stem"]]:
            self.drop(old)          # only the newest waits
        item["id"] = uuid.uuid4().hex
        self.inbox.append(item)
        self.log(f"'{item['stem']}' waits for its {self.noun}")
        return f"⏳ '{item['stem']}' is new: {self.pick_hint}"

    def match(self, stem, key=""):
        """For the watcher's thread: the name of the target a file is for, '' when none. Reads
        only what publish() left on the server."""
        link = self.server
        short = self.router.key_in(stem) or key
        if short:
            hits = [n for k, n in link.keys.items() if k.startswith(short)]
            return hits[0] if len(hits) == 1 else ""
        return link.names.get(norm(stem), "")

    def newest_file(self, t, fresh=False):
        """The newest PSD in the watched folder that is t's (by the key or the name in its file
        name, as the watcher finds it), '' when none. Looked up at most once a second."""
        if t is None:
            return ""
        now = time.time()
        name = self.router.name(t)
        hit = self._cache.get(name)
        if not fresh and hit and now - hit[0] < 1.0:
            return hit[1]
        path = self._newest(t)
        self._cache[name] = (now, path)
        return path

    def forget(self):
        self._cache.clear()

    def _newest(self, t):
        try:
            folder = self.folder()
        except OSError:
            return ""
        hits = []
        for e in os.scandir(folder):
            if not e.is_file() or not e.name.lower().endswith(".psd") or \
                    e.name.startswith((".", "~")):
                continue
            stem = os.path.splitext(e.name)[0]
            mtime = e.stat().st_mtime
            if time.time() - mtime < 2.0:      # the device may still be writing it
                continue
            if watch.received(e.path):          # taken in already: its copy is in Received
                continue
            if any(self.router.find(n) == t for n in watch.names_of(stem)):
                hits.append((mtime, e.path))
        return max(hits)[1] if hits else ""

    def receive_file(self, t, path, visible_only=False):
        """Unpack the PSD at path into t (None: the target its name or key is for), now, in
        Blender's thread - for when the link did not. Returns the message."""
        stem = os.path.splitext(os.path.basename(path))[0]
        with open(path, "rb") as f:
            data = f.read()
        staging = os.path.join(bpy.app.tempdir or os.environ.get("TEMP", "."),
                               self.prefix + "receive")
        os.makedirs(staging, exist_ok=True)
        try:
            item, problem = self.stack.unpack(
                stem, data, lambda ext: os.path.join(staging, uuid.uuid4().hex + ext),
                visible_only=visible_only)
            if problem:
                self.log(problem)
                return problem
            target = t or self.router.find(stem, item.get("key", ""))
            if target is None:
                self.drop(item)
                msg = f"⚠ {stem}.psd: no {self.noun} of that name in this .blend"
                self.log(msg)
                return msg
            msg = self.deliver(target, item, "")
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        try:
            folder = os.path.normcase(os.path.abspath(self.folder()))
            if os.path.normcase(os.path.dirname(os.path.abspath(path))) == folder:
                watch.keep(path, data)      # done: a copy into Received, as the watcher does
        except OSError:
            pass
        self._cache.clear()
        return msg

    # -------------------------------------------------------------- the server
    def publish(self):
        s = self.server
        s.keys = self.router.key_map()
        s.names = self.router.name_map()
        state, files = self.state()
        s.psd_files = files
        state.setdefault("waiting", [i["stem"] for i in self.inbox])
        state.setdefault("log", list(self.log_lines)[:10])
        s.state = state

    def tick(self):
        if self.server is None:
            return None
        try:
            if not self.busy():            # a bake owns Blender: uploads wait their turn
                try:
                    job = self.server.jobs.get_nowait()
                except Exception:
                    job = None
                if job is not None:
                    if job.cancelled:
                        self.drop(job.payload)
                    else:
                        try:
                            job.result = self.receive(job.payload)
                            if job.result.startswith("✓") and self.received:
                                self.received(job.result)
                        except Exception as e:
                            traceback.print_exc()
                            job.result = f"⚠ {e}"
                            self.log(job.result)
                        job.done.set()
                    redraw()
                    self._last = 0.0
            if self.watcher is not None and self.watcher.arrived:     # Auto Receive off
                self.watcher.arrived = False
                self._cache.clear()
                redraw()
            if time.time() - self._last > 2.0:
                self.publish()
                self._last = time.time()
        except Exception:
            traceback.print_exc()
        return 0.25

    def start(self):
        if self.server is not None:
            return
        s = srv.LinkServer(self.port, self.web_dir, self.token(), self.stack.unpack,
                           name=self.name, hint=self.hint, prefix=self.prefix)
        s.start()
        self.server = s
        if self.on_start:
            self.on_start()
        self.publish()
        s.hold = lambda: "" if self.auto() else self.folder()
        self.watcher = watch.Watcher(s, lambda n, key="": self.match(n, key), self.log,
                                     self.record(), self.folder, self.auto,
                                     key_of=self.stack.key_of)
        self.watcher.start()
        if not bpy.app.timers.is_registered(self._tick):
            bpy.app.timers.register(self._tick, first_interval=0.1, persistent=True)
        self.log(f"Listening on port {self.port}")

    def stop(self):
        if self.watcher is not None:
            self.watcher.stop()
            self.watcher = None
        if self.server is not None:
            self.server.stop()
            self.server.cleanup()
            self.server = None
            self.inbox.clear()
            self.log("Stopped")
        if bpy.app.timers.is_registered(self._tick):
            bpy.app.timers.unregister(self._tick)


def redraw():
    wm = bpy.context.window_manager
    if wm is None:
        return
    for w in wm.windows:
        for a in w.screen.areas:
            a.tag_redraw()
