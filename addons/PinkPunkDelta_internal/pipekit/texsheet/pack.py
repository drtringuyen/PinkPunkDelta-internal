"""No bpy: bring a sheet's PSD up to date with what changed in Blender, without touching what
the other editors put in it. What Blender painted or baked goes on top of each group as one
layer holding only the pixels that differ from what the group shows now; every other layer is
copied byte for byte (psd.edit), so Photoshop's and Affinity's extras stay.

    raw = STACK.raw(psd_bytes)                      # the newest PSD (from the device or the PSD)
    keep_missing(raw, STACK.raw(canonical_bytes))   # groups the device never got
    notes, changed = layer_changes(STACK, raw, kinds, load, "Blender 04.12 15:00")
    if changed: write raw.to_bytes()"""
from ..psd import edit

TOLERANCE = 3           # 0-255: less than this is rounding, not painting


def keep_missing(raw, canon):
    """Groups `canon` has and `raw` lacks (left out when sent to a device) put back into raw,
    where the order puts them. Returns their names."""
    out = []
    if canon is None:
        return out
    for k in canon.kinds():
        if raw.group(k) is None:
            raw.add_group(k, canon.take_group(k))
            out.append(k)
    return out


def layer_changes(stack, raw, kinds, load, name, tolerance=TOLERANCE, visible_only=False):
    """For each of `kinds`: load(kind) -> its texture now (rgba uint8 at raw's size). A group
    the PSD lacks is made from it; else the changed pixels go on top of it as layer `name`.
    Returns (notes, changed)."""
    notes, changed = [], False
    if not kinds:
        return notes, changed
    data = raw.to_bytes()
    for k in kinds:
        now = load(k)
        before = stack.flat(data, k, visible_only) if raw.group(k) else None
        if before is None:
            layer = edit.pixel_layer(k, now)
            la = stack.by_name.get(k)
            raw.add_group(k, edit.group_records(k, [layer],
                                                visible=la.visible if la else True))
            notes.append(f"{k}: a new group from Blender's texture")
            changed = True
            continue
        layer, share = edit.changed_layer(name, now, before, tolerance)
        if layer is None:
            notes.append(f"{k}: same as in the PSD")
        else:
            raw.add_on_top(k, layer)
            notes.append(f"{k}: layer '{name}' on top ({share:.1%} of the pixels)")
            changed = True
    return notes, changed
