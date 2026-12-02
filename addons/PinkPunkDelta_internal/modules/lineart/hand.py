"""Hand-Drawn: Grease Pencil modifiers on a LineArt object that make the lines look drawn by
hand. They sit between the Line Art modifier and GP Taper & Wobble (so every new stroke end
gets tapered too). The modifiers are the settings - the panel edits them directly - and each
is named "HD ..." so it can be found and removed again.

Base (one switch):
  Stroke breaks   Line Art's Split Angle: long chains break at corners, like separate strokes
  HD Smooth       pixel-exact chains become flowing curves
  HD Overshoot    (geometry nodes, PPD Overshoot) each stroke end runs straight on past
                  the corner by a few cm, a random amount per end. Blender's own Length
                  modifier stretches some Line Art ends by meters, so it is not used
  HD Wobble       (Noise) the line drifts off the exact edge
Extras (each its own switch):
  Boil            HD Wobble changes every few frames, like redrawn animation
  HD Overlap      (geometry nodes, PPD Overlap) a long line drawn as a few shorter
                  strokes, like a hand that lifts and starts again: where one piece ends
                  and the next begins they overlap a little and sit slightly off. The
                  middle of each piece stays one clean line; short lines stay one stroke
  HD Pressure     (Noise on strength + thickness) pencil pressure varies along the line
  Inner lines     creases / edge marks / intersections thinner than the outline: a second
                  Line Art modifier, HD Inner
"""
import math

import bpy

PREFIX = "HD "
SMOOTH = PREFIX + "Smooth"
LENGTH = PREFIX + "Overshoot"
NOISE = PREFIX + "Wobble"
STABLE = PREFIX + "Stable"
OVERLAP = PREFIX + "Overlap"
PRESSURE = PREFIX + "Pressure"
INNER = PREFIX + "Inner"

SPLIT_ANGLE = math.radians(70)
INNER_RATIO = 0.55          # inner lines' thickness, of the outline's
# Line Art's edge types: the outline keeps these, HD Inner takes the others
OUTLINE_TYPES = ("use_contour", "use_loose")
INNER_TYPES = ("use_crease", "use_edge_mark", "use_intersection", "use_material")
KEEP = "ppd_hd_keep"        # on the object: what the switches changed, to put it back

BASE = {
    SMOOTH: ('GREASE_PENCIL_SMOOTH', {
        "factor": 0.6, "step": 2, "use_edit_position": True, "use_keep_shape": True,
        "use_smooth_ends": False}),
    STABLE: ('NODES', {}),
    LENGTH: ('NODES', {}),
    NOISE: ('GREASE_PENCIL_NOISE', {
        "factor": 0.35, "factor_strength": 0.0, "factor_thickness": 0.0, "factor_uvs": 0.0,
        "noise_scale": 0.15, "noise_offset": 0.0, "seed": 3,
        "use_random": False, "random_mode": 'STEP', "step": 3}),
}
EXTRAS = {
    OVERLAP: ('NODES', {}),
    PRESSURE: ('GREASE_PENCIL_NOISE', {
        "factor": 0.0, "factor_strength": 0.35, "factor_thickness": 0.3, "factor_uvs": 0.0,
        "noise_scale": 0.4, "seed": 11, "use_random": False, "step": 3}),
}
# PPD Overshoot inputs: (socket, name, default, min, max)
OVERSHOOT_NG = "PPD Overshoot"
OVERSHOOT_IN = (
    ("Socket_2", "Start", 0.015, 0.0, 1.0),
    ("Socket_3", "End", 0.025, 0.0, 1.0),
    ("Socket_4", "Random", 0.6, 0.0, 1.0),
    ("Socket_5", "Seed", 7, 0, 10000),
)
# PPD Overlap inputs
OVERLAP_NG = "PPD Overlap"
OVERLAP_IN = (
    ("Socket_2", "Piece Length", 0.25, 0.01, 10.0),
    ("Socket_3", "Max Pieces", 4, 1, 12),
    ("Socket_4", "Overlap", 0.3, 0.0, 1.0),
    ("Socket_5", "Spread", 0.004, 0.0, 0.1),
    ("Socket_6", "Bend", 0.006, 0.0, 0.1),
    ("Socket_7", "Fade", 0.3, 0.0, 1.0),
    ("Socket_8", "Seed", 5, 0, 10000),
    ("Socket_9", "Drift", 0.012, 0.0, 0.2),
)
# where each goes, top to bottom (between Line Art and GP Taper & Wobble)
ORDER = (STABLE, SMOOTH, OVERLAP, LENGTH, NOISE, PRESSURE)
STABLE_NG = "PPD Stable"
STABLE_IN = ()


def _set(m, values):
    for k, v in values.items():
        try:
            setattr(m, k, v)
        except (AttributeError, TypeError):
            pass


def get(o, name):
    m = o.modifiers.get(name) if o else None
    return m


def is_on(o):
    return all(get(o, n) is not None for n in (SMOOTH, LENGTH, NOISE))


def ensure_stable(o):
    """HD Stable on a Hand-Drawn object that does not have it yet (made before it existed)."""
    if is_on(o) and get(o, STABLE) is None:
        _add(o, STABLE, BASE[STABLE])


def _lineart(o):
    return next((m for m in o.modifiers if m.type == 'LINEART' and m.name != INNER), None)


def _place(o, m):
    """Move m just after the Line Art modifier(s) and the HD ones that go before it."""
    names = [x.name for x in o.modifiers]
    want_before = ORDER[:ORDER.index(m.name)] if m.name in ORDER else ORDER
    after = [i for i, n in enumerate(names)
             if n == INNER or (o.modifiers[n].type == 'LINEART') or n in want_before]
    target = (max(after) + 1) if after else 0
    cur = names.index(m.name)
    if cur < target:
        target -= 1
    if cur != target:
        with bpy.context.temp_override(object=o):
            bpy.ops.object.modifier_move_to_index(modifier=m.name, index=target)


def _id(sockets, identifier):
    """A socket by identifier. Blender 5.x dropped the per-type suffixes ('B_INT' is 'B',
    'Value_Vector' is 'Value'), so without a match the name before the '_' is tried."""
    hit = next((s for s in sockets if s.identifier == identifier), None)
    if hit is None and "_" in identifier and not identifier.startswith("Socket_"):
        base = identifier.split("_")[0]
        hit = next((s for s in sockets if s.identifier == base and s.enabled), None)
    if hit is None:
        raise KeyError(f"No socket {identifier}")
    return hit


VERSION_KEY = "ppd_version"
# v1 whole lines repeated; v2 pieces; v3 + end drift; v4 on Grease Pencil itself (the
# curves round trip lost the materials: white lines). Stable v2: the same.
# Stable v3: sorting only works on curves (on Grease Pencil it does nothing), so it goes
# GP -> curves per layer -> back, and the stroke material is set again after.
VERSIONS = {"PPD Overlap": 4, "PPD Stable": 3}


def _current(name):
    """The node group of that name if it is up to date, else None. An outdated one is renamed
    '<name> (old)' (a modifier still on it is moved over by refresh())."""
    ng = bpy.data.node_groups.get(name)
    if ng is None:
        return None
    want = VERSIONS.get(name)
    if ng.bl_idname == 'GeometryNodeTree' and (want is None or ng.get(VERSION_KEY) == want):
        return ng
    ng.name = name + " (old)"
    if ng.users == 0:
        bpy.data.node_groups.remove(ng)
    return None


def refresh(o):
    """HD node-group modifiers on an outdated group: onto the current one, its defaults."""
    for name, (build, inputs) in NODE_GROUPS.items():
        m = o.modifiers.get(name)
        if m is None or m.type != 'NODES':
            continue
        g = m.node_group
        want = VERSIONS.get(g.name.replace(" (old)", "") if g else "")
        if g is not None and not g.name.endswith(" (old)") and \
                (want is None or g.get(VERSION_KEY) == want):
            continue
        m.node_group = build()
        set_inputs(m, {sid: d for sid, _n, d, _lo, _hi in inputs})
        set_inputs(m, _object_inputs(o, name))
        if g is not None and g.users == 0:
            bpy.data.node_groups.remove(g)


def overshoot_group():
    """PPD Overshoot: the first and last point of every stroke (of 2 points or more) moved
    straight on, along the stroke's own direction there: Start / End meters, each end times a
    random 1 - Random .. 1 + Random."""
    ng = bpy.data.node_groups.get(OVERSHOOT_NG)
    if ng is not None and ng.bl_idname == 'GeometryNodeTree':
        return ng
    ng = bpy.data.node_groups.new(OVERSHOOT_NG, 'GeometryNodeTree')
    ng.is_modifier = True
    it = ng.interface
    it.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')     # Socket_0
    it.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')    # Socket_1
    for _sid, name, default, lo, hi in OVERSHOOT_IN:
        s = it.new_socket(name, in_out='INPUT', socket_type='NodeSocketInt' if name == "Seed"
                          else 'NodeSocketFloat')
        s.default_value, s.min_value, s.max_value = default, lo, hi
        if name in ("Start", "End"):
            s.subtype = 'DISTANCE'
    N, L = ng.nodes, ng.links

    def node(kind, loc, **kw):
        n = N.new(kind)
        n.location = loc
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    gi = node('NodeGroupInput', (-1200, 0))
    go = node('NodeGroupOutput', (600, 0))
    gin = {i.name: _id(gi.outputs, i.identifier) for i in it.items_tree
           if i.item_type == 'SOCKET' and i.in_out == 'INPUT'}
    idx = node('GeometryNodeInputIndex', (-1200, -300))
    pos = node('GeometryNodeInputPosition', (-1200, -400))
    first = node('GeometryNodeCurveEndpointSelection', (-1000, 200))
    first.inputs["Start Size"].default_value, first.inputs["End Size"].default_value = 1, 0
    last = node('GeometryNodeCurveEndpointSelection', (-1000, 50))
    last.inputs["Start Size"].default_value, last.inputs["End Size"].default_value = 0, 1
    nxt = node('ShaderNodeMath', (-1000, -300), operation='ADD')
    nxt.inputs[1].default_value = 1
    prv = node('ShaderNodeMath', (-1000, -450), operation='SUBTRACT')
    prv.inputs[1].default_value = 1
    at_n = node('GeometryNodeFieldAtIndex', (-800, -300), data_type='FLOAT_VECTOR',
                domain='POINT')
    at_p = node('GeometryNodeFieldAtIndex', (-800, -500), data_type='FLOAT_VECTOR',
                domain='POINT')
    d_n = node('ShaderNodeVectorMath', (-600, -300), operation='SUBTRACT')
    d_p = node('ShaderNodeVectorMath', (-600, -500), operation='SUBTRACT')
    u_n = node('ShaderNodeVectorMath', (-450, -300), operation='NORMALIZE')
    u_p = node('ShaderNodeVectorMath', (-450, -500), operation='NORMALIZE')
    s_n = node('ShaderNodeVectorMath', (-300, -300), operation='SCALE')
    s_p = node('ShaderNodeVectorMath', (-300, -500), operation='SCALE')
    sw = node('GeometryNodeSwitch', (-100, -350), input_type='VECTOR')
    lo = node('ShaderNodeMath', (-600, -700), operation='SUBTRACT')
    lo.inputs[0].default_value = 1.0
    hi = node('ShaderNodeMath', (-600, -850), operation='ADD')
    hi.inputs[0].default_value = 1.0
    rnd = node('FunctionNodeRandomValue', (-400, -750), data_type='FLOAT')
    amt = node('ShaderNodeVectorMath', (100, -400), operation='SCALE')
    count = node('GeometryNodeSplineLength', (-1000, -100))
    two = node('FunctionNodeCompare', (-800, -100), data_type='INT', operation='GREATER_THAN')
    _id(two.inputs, "B_INT").default_value = 1
    ends = node('FunctionNodeBooleanMath', (-800, 150), operation='OR')
    sel = node('FunctionNodeBooleanMath', (-600, 100), operation='AND')
    setp = node('GeometryNodeSetPosition', (350, 0))

    L.new(_id(gi.outputs, "Socket_0"), setp.inputs["Geometry"])
    L.new(setp.outputs["Geometry"], _id(go.inputs, "Socket_1"))
    L.new(idx.outputs["Index"], nxt.inputs[0])
    L.new(idx.outputs["Index"], prv.inputs[0])
    L.new(nxt.outputs[0], at_n.inputs["Index"])
    L.new(prv.outputs[0], at_p.inputs["Index"])
    L.new(pos.outputs["Position"], _id(at_n.inputs, "Value_Vector"))
    L.new(pos.outputs["Position"], _id(at_p.inputs, "Value_Vector"))
    L.new(pos.outputs["Position"], d_n.inputs[0])
    L.new(_id(at_n.outputs, "Value_Vector"), d_n.inputs[1])
    L.new(pos.outputs["Position"], d_p.inputs[0])
    L.new(_id(at_p.outputs, "Value_Vector"), d_p.inputs[1])
    L.new(d_n.outputs["Vector"], u_n.inputs[0])
    L.new(d_p.outputs["Vector"], u_p.inputs[0])
    L.new(u_n.outputs["Vector"], s_n.inputs[0])
    L.new(gin["Start"], _id(s_n.inputs, "Scale"))
    L.new(u_p.outputs["Vector"], s_p.inputs[0])
    L.new(gin["End"], _id(s_p.inputs, "Scale"))
    L.new(first.outputs["Selection"], sw.inputs["Switch"])
    L.new(s_p.outputs["Vector"], sw.inputs["False"])
    L.new(s_n.outputs["Vector"], sw.inputs["True"])
    L.new(gin["Random"], lo.inputs[1])
    L.new(gin["Random"], hi.inputs[1])
    L.new(lo.outputs[0], _id(rnd.inputs, "Min_001"))
    L.new(hi.outputs[0], _id(rnd.inputs, "Max_001"))
    L.new(gin["Seed"], rnd.inputs["Seed"])
    L.new(sw.outputs["Output"], amt.inputs[0])
    L.new(_id(rnd.outputs, "Value_001"), _id(amt.inputs, "Scale"))
    L.new(count.outputs["Point Count"], _id(two.inputs, "A_INT"))
    L.new(first.outputs["Selection"], ends.inputs[0])
    L.new(last.outputs["Selection"], ends.inputs[1])
    L.new(ends.outputs[0], sel.inputs[0])
    L.new(two.outputs["Result"], sel.inputs[1])
    L.new(sel.outputs[0], setp.inputs["Selection"])
    L.new(amt.outputs["Vector"], setp.inputs["Offset"])
    return ng


def overlap_group():
    """PPD Overlap: every stroke longer than Piece Length cut into pieces (as many as fit, at
    most Max Pieces). Each piece reaches past its joins by half of Overlap (a share of a
    piece, a random 0.5-1.5 of it per end), so neighbours overlap there; the first and last
    piece keep the stroke's own ends. Every piece is then shifted (Spread), bent (Bend, 4D
    noise of its own) and made a little thinner and lighter (Fade). Works on the Grease
    Pencil itself: its layers and materials stay."""
    ng = _current(OVERLAP_NG)
    if ng is not None:
        return ng
    ng = bpy.data.node_groups.new(OVERLAP_NG, 'GeometryNodeTree')
    ng[VERSION_KEY] = VERSIONS[OVERLAP_NG]
    ng.is_modifier = True
    it = ng.interface
    it.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')     # Socket_0
    it.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')    # Socket_1
    for _sid, name, default, lo, hi in OVERLAP_IN:
        s = it.new_socket(name, in_out='INPUT', socket_type='NodeSocketInt'
                          if name in ("Max Pieces", "Seed") else 'NodeSocketFloat')
        s.default_value, s.min_value, s.max_value = default, lo, hi
        if name in ("Piece Length", "Spread", "Bend"):
            s.subtype = 'DISTANCE'
        elif name in ("Overlap", "Fade"):
            s.subtype = 'FACTOR'
    N, L = ng.nodes, ng.links
    x = [-1800]

    def node(kind, loc=None, **kw):
        n = N.new(kind)
        if loc is None:
            x[0] += 40
            loc = (x[0], -1200)
        n.location = loc
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def math(op, a=None, b=None, loc=None):
        n = node('ShaderNodeMath', loc, operation=op)
        for i, v in ((0, a), (1, b)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            elif v is not None:
                L.new(v, n.inputs[i])
        return n.outputs[0]

    def rand(lo, hi, seed_add, vector=False, loc=None):
        r = node('FunctionNodeRandomValue', loc, data_type='FLOAT_VECTOR' if vector else 'FLOAT')
        for sock, v in ((_id(r.inputs, "Min"), lo), (_id(r.inputs, "Max"), hi)):
            if isinstance(v, (int, float)):
                sock.default_value = (v, v, v) if vector else v
            else:
                L.new(v, sock)
        L.new(curve_id, _id(r.inputs, "ID"))
        L.new(math('ADD', gin["Seed"], seed_add), _id(r.inputs, "Seed"))
        return _id(r.outputs, "Value")

    def pieces():
        """ceil(stroke length / Piece Length), 1 .. Max Pieces - per stroke"""
        ln = node('GeometryNodeSplineLength')
        n = math('CEIL', math('DIVIDE', ln.outputs["Length"], gin["Piece Length"]))
        return math('MINIMUM', math('MAXIMUM', n, 1.0), gin["Max Pieces"])

    gi = node('NodeGroupInput', (-2000, 0))
    go = node('NodeGroupOutput', (1400, 0))
    gin = {i.name: _id(gi.outputs, i.identifier) for i in it.items_tree
           if i.item_type == 'SOCKET' and i.in_out == 'INPUT'}

    dup = node('GeometryNodeDuplicateElements', (-1400, 200), domain='SPLINE')
    trim = node('GeometryNodeTrimCurve', (-600, 200), mode='FACTOR')
    setp = node('GeometryNodeSetPosition', (200, 200))
    setr = node('GeometryNodeSetCurveRadius', (500, 200))
    store = node('GeometryNodeStoreNamedAttribute', (800, 200), data_type='FLOAT',
                 domain='POINT')
    store.inputs["Name"].default_value = "opacity"

    L.new(_id(gi.outputs, "Socket_0"), dup.inputs["Geometry"])
    L.new(dup.outputs["Geometry"], trim.inputs["Curve"])
    L.new(trim.outputs["Curve"], setp.inputs["Geometry"])
    L.new(setp.outputs["Geometry"], setr.inputs["Curve"])
    L.new(setr.outputs["Curve"], store.inputs["Geometry"])
    L.new(store.outputs["Geometry"], _id(go.inputs, "Socket_1"))

    # each stroke as n copies: piece k of n
    L.new(pieces(), dup.inputs["Amount"])
    idx = node('GeometryNodeInputIndex', (-1400, -200))
    on_curve = node('GeometryNodeFieldOnDomain', (-1200, -200), domain='CURVE',
                    data_type='INT')
    L.new(idx.outputs["Index"], _id(on_curve.inputs, "Value"))
    curve_id = _id(on_curve.outputs, "Value")
    k = dup.outputs["Duplicate Index"]
    share = math('DIVIDE', 1.0, pieces())                    # 1 / n
    reach = math('MULTIPLY', math('MULTIPLY', gin["Overlap"], share), 0.5)
    ext_a = math('MULTIPLY', reach, rand(0.5, 1.5, 1))
    ext_b = math('MULTIPLY', reach, rand(0.5, 1.5, 2))
    start = math('MAXIMUM', math('SUBTRACT', math('MULTIPLY', k, share), ext_a), 0.0)
    end = math('MINIMUM', math('ADD', math('MULTIPLY', math('ADD', k, 1.0), share), ext_b),
               1.0)
    L.new(start, _id(trim.inputs, "Start"))
    L.new(end, _id(trim.inputs, "End"))

    # Spread and Bend: each piece a little off
    spread = node('ShaderNodeVectorMath', (-300, -500), operation='SCALE')
    L.new(rand(-1.0, 1.0, 4, vector=True), spread.inputs[0])
    L.new(gin["Spread"], _id(spread.inputs, "Scale"))
    pos = node('GeometryNodeInputPosition', (-900, -800))
    noise = node('ShaderNodeTexNoise', (-600, -800), noise_dimensions='4D')
    noise.inputs["Scale"].default_value = 1.5
    noise.inputs["Detail"].default_value = 0.0
    L.new(pos.outputs["Position"], noise.inputs["Vector"])
    L.new(rand(0.0, 100.0, 5), noise.inputs["W"])
    centered = node('ShaderNodeVectorMath', (-400, -800), operation='SUBTRACT')
    L.new(noise.outputs["Color"], centered.inputs[0])
    centered.inputs[1].default_value = (0.5, 0.5, 0.5)
    bend = node('ShaderNodeVectorMath', (-200, -800), operation='SCALE')
    L.new(centered.outputs["Vector"], bend.inputs[0])
    L.new(math('MULTIPLY', gin["Bend"], 2.0), _id(bend.inputs, "Scale"))
    add = node('ShaderNodeVectorMath', (0, -600), operation='ADD')
    L.new(spread.outputs["Vector"], add.inputs[0])
    L.new(bend.outputs["Vector"], add.inputs[1])
    # Drift: a piece's ends fan off the edge (its middle stays on it), the start one way and
    # the end another - where two pieces meet, their ends visibly cross and part
    t = node('GeometryNodeSplineParameter').outputs["Factor"]
    side = math('MULTIPLY', math('ABSOLUTE', math('SUBTRACT', t, 0.5)), 2.0)   # 0 mid, 1 ends
    weight = math('MULTIPLY', math('POWER', side, 2.0), gin["Drift"])
    toward = node('ShaderNodeMix', data_type='VECTOR', factor_mode='UNIFORM')
    L.new(t, _id(toward.inputs, "Factor_Float"))
    L.new(rand(-1.0, 1.0, 8, vector=True), _id(toward.inputs, "A_Vector"))
    L.new(rand(-1.0, 1.0, 9, vector=True), _id(toward.inputs, "B_Vector"))
    drift = node('ShaderNodeVectorMath', operation='SCALE')
    L.new(_id(toward.outputs, "Result_Vector"), drift.inputs[0])
    L.new(weight, _id(drift.inputs, "Scale"))
    total = node('ShaderNodeVectorMath', operation='ADD')
    L.new(add.outputs["Vector"], total.inputs[0])
    L.new(drift.outputs["Vector"], total.inputs[1])
    L.new(total.outputs["Vector"], setp.inputs["Offset"])

    # Fade: thinner by up to half of Fade, lighter by up to Fade
    radius = node('GeometryNodeInputRadius', (200, -200))
    thin = rand(math('SUBTRACT', 1.0, math('MULTIPLY', gin["Fade"], 0.5)), 1.0, 6)
    L.new(math('MULTIPLY', radius.outputs[0], thin), setr.inputs["Radius"])
    op = node('GeometryNodeInputNamedAttribute', (500, -200), data_type='FLOAT')
    op.inputs["Name"].default_value = "opacity"
    light = rand(math('SUBTRACT', 1.0, gin["Fade"]), 1.0, 7)
    L.new(math('MULTIPLY', _id(op.outputs, "Attribute"), light), _id(store.inputs, "Value"))
    return ng


NODE_GROUPS = {}            # modifier name -> (builder, inputs); filled below


def _object_inputs(o, name):
    """Inputs taken from the object itself: HD Stable's material."""
    if name == STABLE and o.material_slots and o.material_slots[0].material:
        return {"Socket_2": o.material_slots[0].material}
    return {}


def set_inputs(m, values):
    """Geometry-nodes modifier inputs by socket id (Blender 5.x: properties.inputs)."""
    for sid, v in values.items():
        try:
            m[sid] = v
        except (TypeError, KeyError):
            item = getattr(m.properties.inputs, sid, None)
            if item is not None:
                item.value = v


def _add(o, name, spec):
    kind, values = spec
    m = o.modifiers.get(name)
    if m is None:
        m = o.modifiers.new(name, kind)
        _set(m, values)
        if kind == 'NODES':
            build, inputs = NODE_GROUPS[name]
            m.node_group = build()
            set_inputs(m, {sid: d for sid, _n, d, _lo, _hi in inputs})
            set_inputs(m, _object_inputs(o, name))
        m.show_expanded = False
    else:
        refresh(o)
    _place(o, m)
    return m


def _keep(o):
    k = o.get(KEEP)
    if k is None:
        return {}
    return k.to_dict() if hasattr(k, "to_dict") else dict(k)


def turn_on(o):
    la = _lineart(o)
    keep = _keep(o)
    if la is not None and la.split_angle < 1e-4:
        keep["split_angle"] = la.split_angle
        la.split_angle = SPLIT_ANGLE
    o[KEEP] = keep
    for name in ORDER:
        if name in BASE:
            _add(o, name, BASE[name])


def turn_off(o):
    for name in ORDER:
        m = o.modifiers.get(name)
        if m is not None:
            o.modifiers.remove(m)
    set_inner(o, False)
    keep = _keep(o)
    la = _lineart(o)
    if la is not None and "split_angle" in keep:
        la.split_angle = keep.pop("split_angle")
    o[KEEP] = keep


def has_extra(o, name):
    if name == INNER:
        return get(o, INNER) is not None
    return get(o, name) is not None


def set_extra(o, name, on):
    ensure_stable(o)
    if name == INNER:
        return set_inner(o, on)
    m = o.modifiers.get(name)
    if on and m is None:
        _add(o, name, EXTRAS[name])
    elif not on and m is not None:
        o.modifiers.remove(m)


def set_boil(o, on):
    ensure_stable(o)
    n = get(o, NOISE)
    if n is not None:
        n.use_random = on
    p = get(o, PRESSURE)
    if p is not None:
        p.use_random = on


def boil(o):
    n = get(o, NOISE)
    return bool(n and n.use_random)


def set_inner(o, on):
    """Outline and inner lines apart: the Line Art modifier keeps contour + loose, HD Inner
    (a copy of it) draws creases, edge marks and intersections thinner."""
    la = _lineart(o)
    inner = o.modifiers.get(INNER)
    keep = _keep(o)
    if on and inner is None and la is not None:
        keep["inner_types"] = {k: getattr(la, k) for k in INNER_TYPES}
        with bpy.context.temp_override(object=o, active_object=o):
            o.modifiers.active = la
            bpy.ops.object.modifier_copy(modifier=la.name)
        inner = o.modifiers.active
        inner.name = INNER
        for k in OUTLINE_TYPES:
            setattr(inner, k, False)
        for k in INNER_TYPES:
            setattr(la, k, False)
        inner.radius = la.radius * INNER_RATIO
        inner.show_expanded = False
        idx = list(o.modifiers).index(la) + 1
        with bpy.context.temp_override(object=o):
            bpy.ops.object.modifier_move_to_index(modifier=INNER, index=idx)
    elif not on and inner is not None:
        types = keep.pop("inner_types", None) or {k: getattr(inner, k) for k in INNER_TYPES}
        if la is not None:
            for k, v in types.items():
                setattr(la, k, v)
        o.modifiers.remove(inner)
    o[KEEP] = keep


def stable_group():
    """PPD Stable: Line Art computes again on every frame, and with more than one Line Art
    modifier its strokes come out in another order each time. Everything random after it
    (overlap pieces, overshoot, wobble) goes by that order, so the lines would jump from
    frame to frame. Here every stroke is turned to point one fixed way and the strokes are
    sorted by where they are (their middle, then their length): the same line gets the same
    place - and the same randomness - on every frame.
    Sort only works on curves, so the strokes go to curves (layer by layer, the names stay)
    and back. That loses the materials, so the object's stroke material (input Material, set
    from its first slot) is put on them again - a LineArt object has just the one."""
    ng = _current(STABLE_NG)
    if ng is not None:
        return ng
    ng = bpy.data.node_groups.new(STABLE_NG, 'GeometryNodeTree')
    ng[VERSION_KEY] = VERSIONS[STABLE_NG]
    ng.is_modifier = True
    it = ng.interface
    it.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')     # Socket_0
    it.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')    # Socket_1
    it.new_socket("Material", in_out='INPUT', socket_type='NodeSocketMaterial')     # Socket_2
    N, L = ng.nodes, ng.links

    def node(kind, loc, **kw):
        n = N.new(kind)
        n.location = loc
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    gi = node('NodeGroupInput', (-1400, 0))
    go = node('NodeGroupOutput', (800, 0))
    to_curves = node('GeometryNodeGreasePencilToCurves', (-1200, 0))
    to_curves.inputs["Layers as Instances"].default_value = True
    to_gp = node('GeometryNodeCurvesToGreasePencil', (450, 0))
    to_gp.inputs["Instances as Layers"].default_value = True
    set_mat = node('GeometryNodeSetMaterial', (650, 0))
    rev = node('GeometryNodeReverseCurve', (-200, 0))
    sort = node('GeometryNodeSortElements', (200, 0), domain='CURVE')
    L.new(_id(gi.outputs, "Socket_0"), to_curves.inputs["Grease Pencil"])
    L.new(to_curves.outputs["Curves"], rev.inputs["Curve"])
    L.new(rev.outputs["Curve"], sort.inputs["Geometry"])
    L.new(sort.outputs["Geometry"], to_gp.inputs["Curves"])
    L.new(to_gp.outputs["Grease Pencil"], set_mat.inputs["Geometry"])
    L.new(_id(gi.outputs, "Socket_2"), set_mat.inputs["Material"])
    L.new(set_mat.outputs["Geometry"], _id(go.inputs, "Socket_1"))

    # direction: reverse when last - first points against a fixed axis
    pos = node('GeometryNodeInputPosition', (-1200, -300))
    poc = node('GeometryNodePointsOfCurve', (-1200, -500))
    total_m1 = node('ShaderNodeMath', (-1000, -600), operation='SUBTRACT')
    L.new(poc.outputs["Total"], total_m1.inputs[0])
    total_m1.inputs[1].default_value = 1
    last_i = node('ShaderNodeMath', (-850, -550), operation='ADD')
    L.new(poc.outputs["Point Index"], last_i.inputs[0])
    L.new(total_m1.outputs[0], last_i.inputs[1])
    at_first = node('GeometryNodeFieldAtIndex', (-700, -300), data_type='FLOAT_VECTOR',
                    domain='POINT')
    at_last = node('GeometryNodeFieldAtIndex', (-700, -500), data_type='FLOAT_VECTOR',
                   domain='POINT')
    for at, idx in ((at_first, poc.outputs["Point Index"]), (at_last, last_i.outputs[0])):
        L.new(pos.outputs["Position"], _id(at.inputs, "Value"))
        L.new(idx, at.inputs["Index"])
    span = node('ShaderNodeVectorMath', (-500, -400), operation='SUBTRACT')
    L.new(_id(at_last.outputs, "Value"), span.inputs[0])
    L.new(_id(at_first.outputs, "Value"), span.inputs[1])
    along = node('ShaderNodeVectorMath', (-350, -400), operation='DOT_PRODUCT')
    L.new(span.outputs["Vector"], along.inputs[0])
    along.inputs[1].default_value = (1.0, 0.731, 0.317)
    back = node('FunctionNodeCompare', (-200, -300), data_type='FLOAT', operation='LESS_THAN')
    L.new(along.outputs["Value"], _id(back.inputs, "A"))
    _id(back.inputs, "B").default_value = 0.0
    L.new(back.outputs["Result"], rev.inputs["Selection"])

    # order: by the stroke's middle (its points' average), then its length
    middle = node('GeometryNodeFieldOnDomain', (-200, -700), domain='CURVE',
                  data_type='FLOAT_VECTOR')
    L.new(pos.outputs["Position"], _id(middle.inputs, "Value"))
    where = node('ShaderNodeVectorMath', (0, -700), operation='DOT_PRODUCT')
    L.new(_id(middle.outputs, "Value"), where.inputs[0])
    where.inputs[1].default_value = (1.0, 7.13, 13.7)
    length = node('GeometryNodeSplineLength', (-200, -900))
    key = node('ShaderNodeMath', (100, -800), operation='MULTIPLY_ADD')
    L.new(length.outputs["Length"], key.inputs[0])
    key.inputs[1].default_value = 0.0137
    L.new(where.outputs["Value"], key.inputs[2])
    L.new(key.outputs[0], sort.inputs["Sort Weight"])
    return ng


NODE_GROUPS.update({LENGTH: (overshoot_group, OVERSHOOT_IN),
                    OVERLAP: (overlap_group, OVERLAP_IN),
                    STABLE: (stable_group, STABLE_IN)})
