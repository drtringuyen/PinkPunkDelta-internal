"""Files written so a crash never leaves half of one: written beside, then swapped in."""
import getpass
import json
import os
import socket


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {} if default is None else default


def write_json(path, data, indent=1):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=indent)
    os.replace(tmp, path)


def write_bytes(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def same(a, b):
    """Two paths name the same file (case and separators aside)."""
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def who():
    """user@computer, for 'checked out by'."""
    try:
        user = getpass.getuser()
    except Exception:
        user = "someone"
    return f"{user}@{socket.gethostname()}"


class Settings:
    """A small json of per-computer settings (never in a .blend). path: a callable, so the
    folder is looked up only when it is used (Blender's config folder needs bpy)."""

    def __init__(self, path):
        self._path = path

    def path(self):
        return self._path() if callable(self._path) else self._path

    def all(self):
        d = read_json(self.path())
        return d if isinstance(d, dict) else {}

    def get(self, key, default=None):
        return self.all().get(key, default)

    def set(self, **values):
        d = self.all()
        d.update(values)
        write_json(self.path(), d)
