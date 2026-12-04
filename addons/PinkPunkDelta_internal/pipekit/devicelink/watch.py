"""Watches a shared folder of this PC: a PSD a device saves there (Procreate: Share > PSD > Save to
Files) is imported like an upload and then copied to <folder>/Received - the artwork stays on
the device. Runs in a thread and never touches bpy."""
import json
import os
import re
import threading

EVERY = 3.0             # seconds between looks at the folder
TRIES = 5


def folder(name):
    """The fixed folder `name` on this PC's system drive, made when missing. Shared on the
    network, so the device saves straight into it."""
    path = os.path.join(os.environ.get("SystemDrive", os.path.expanduser("~")) + os.sep, name)
    os.makedirs(path, exist_ok=True)
    return path


RECEIVED = "Received"


def _kept(path):
    return os.path.join(os.path.dirname(path), RECEIVED, os.path.basename(path))


def keep(path, data=None):
    """An imported PSD is copied to <folder>/Received (the newest of a name replaces the older
    one): to look into it, or to take it in again. The original stays where the iPad saved it -
    moving it away left the iPad's cached folder stale, and its next overwrite of the same name
    failed (Files: OSStatus -8062) until the share was ejected. data: the bytes already read, so
    the iPad's file is not opened again. The copy gets the original's time: see received()."""
    st = os.stat(path)
    dest = _kept(path)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if data is None:
        with open(path, "rb") as f:
            data = f.read()
    tmp = dest + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
    os.replace(tmp, dest)


def received(path, st=None):
    """True when the PSD at path was imported already: Received holds a copy of the same size
    and time (keep() gives the copy the original's time). A new save of the name changes both."""
    try:
        st = st or os.stat(path)
        k = os.stat(_kept(path))
    except OSError:
        return False
    return k.st_size == st.st_size and k.st_mtime_ns == st.st_mtime_ns


def names_of(stem):
    """The name a copy may stand for: 'Wheel 2', 'Wheel (1)' and 'Wheel-1' are Wheel too."""
    yield stem
    short = re.sub(r"(\s*\(\d+\)|[\s\-]+\d+)$", "", stem)
    if short and short != stem:
        yield short


class Watcher:
    def __init__(self, link, find, log, record, where, auto=lambda: True, key_of=None):
        """link: the LinkServer. find(name, key='') -> the target's full name or ''. record: the
        json file that remembers what was imported, so nothing is imported twice. where() -> the
        folder. auto() False: a new PSD is only announced (self.arrived), the Receive button
        takes it in. key_of(psd bytes) -> the key inside the file (a renamed canvas), or ''."""
        self.link, self.find, self.log = link, find, log
        self.key_of = key_of or (lambda data: "")
        self.record, self.where, self.auto = record, where, auto
        self.arrived = False
        self.path = ""
        self.seen = {}          # path -> stamp at the last look: imported once it is still
        self.tries = {}
        self.told = set()
        self.layer_key = {}     # path+stamp -> the key in its UV layer's name
        self.quit = threading.Event()
        try:
            with open(record, encoding="utf-8") as f:
                self.done = json.load(f)
        except (OSError, ValueError):
            self.done = {}

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self.quit.set()

    def _run(self):
        while not self.quit.is_set():
            try:
                self.path = self.where()
                self.tell("watching", f"Watching {self.path}")
                self.look()
            except Exception as e:
                self.tell(f"folder:{e}", f"⚠ {os.path.basename(str(self.path))}: {e}")
            self.quit.wait(EVERY)

    def tell(self, key, text):
        if key not in self.told:
            self.told.add(key)
            self.log(text)

    def look(self):
        files = []
        for e in os.scandir(self.path):
            if e.name.lower().endswith(".psd") and not e.name.startswith((".", "~")):
                st = os.stat(e.path)
                if received(e.path, st):        # taken in already (here or by the Receive button)
                    continue
                files.append((st.st_mtime, st.st_size, e.path))
        for mtime, size, path in sorted(files):     # the newest last: it wins
            stamp = [round(mtime, 2), size]
            if self.quit.is_set():
                return
            if self.done.get(path) == stamp:
                continue
            still = self.seen.get(path) == stamp
            self.seen[path] = stamp
            if still and size:
                if self.auto():
                    self._import(path, stamp)
                elif ("held" + path + str(stamp)) not in self.told:
                    self.tell("held" + path + str(stamp),
                              f"{os.path.basename(path)} arrived: Receive it in Blender")
                    self.arrived = True

    def _uv_key(self, path):
        try:
            with open(path, "rb") as f:
                return self.key_of(f.read())
        except (OSError, ValueError):
            return ""

    def _import(self, path, stamp):
        stem = os.path.splitext(os.path.basename(path))[0]
        name = next((n for n in map(self.find, names_of(stem)) if n), "")
        key = f"{path}{stamp}"
        if not name and key not in self.layer_key:
            self.layer_key[key] = self._uv_key(path)    # the canvas was renamed in Procreate
        if not name and self.layer_key.get(key):
            name = self.find(stem, self.layer_key[key])
        if not name:            # left alone: another .blend may be waiting for it
            self.tell(key, f"{stem}.psd: no object of that name in this .blend")
            return
        if self.tries.get(key, 0) >= TRIES:
            return
        self.tries[key] = self.tries.get(key, 0) + 1
        self.tell("read" + key, f"Reading {stem}.psd")
        try:
            with open(path, "rb") as f:
                data = f.read()
            if len(data) != stamp[1]:
                return          # still being written
            msg = self.link.receive(name, ".psd", data, watched=True)
        except Exception as e:
            if self.tries[key] >= TRIES:
                self.log(f"⚠ {stem}.psd: {e}")
            return
        if not msg.startswith(("✓", "⚠")):
            self.tries[key] -= 1        # Blender is busy or the link stopped: again later
            return
        if msg.startswith("⚠"):
            self.log(msg)
        self.done[path] = stamp
        tmp = self.record + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.done, f, indent=1)
        os.replace(tmp, self.record)
        if msg.startswith("✓"):
            try:
                st = os.stat(path)
                if [round(st.st_mtime, 2), st.st_size] == stamp:    # not saved again meanwhile
                    keep(path, data)
            except OSError:
                pass                        # still open on the iPad: it is not imported again
