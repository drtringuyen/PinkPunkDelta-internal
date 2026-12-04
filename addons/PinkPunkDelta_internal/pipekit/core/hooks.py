"""Services one module provides and another calls, without importing each other.

    hooks.provide("bake.busy", lambda: bake_ops.busy)      # in the module that knows
    hooks.call("bake.busy", default=False)                 # anywhere else

A module that is switched off withdraws its services (withdraw / withdraw_owner), and
callers get the default: nothing breaks, the feature is just not there. One registry per
copy of pipekit, so per add-on."""

_services = {}          # name -> (owner, function)


def provide(name, fn, owner=""):
    _services[name] = (owner, fn)


def withdraw(name):
    _services.pop(name, None)


def withdraw_owner(owner):
    for k in [k for k, (o, _f) in _services.items() if o == owner]:
        del _services[k]


def has(name):
    return name in _services


def get(name):
    hit = _services.get(name)
    return hit[1] if hit else None


_MISSING = object()


def call(name, *args, default=_MISSING, **kw):
    """The service's answer; `default` when nobody provides it (no default: an error)."""
    fn = get(name)
    if fn is None:
        if default is _MISSING:
            raise RuntimeError(f"Nothing provides '{name}' (is its module switched on?)")
        return default
    return fn(*args, **kw)


def names():
    return sorted(_services)
