"""Three ways to show the same part data (identity.PPD_Part), picked by a switch on top of the
Parts panel, to compare them:

    BAR     the bar: color blocks with border handles between them, Gloss beside it
    RAMP    one line per part (name, swatches, shades, faces); the bands on a real color
            ramp in a popup
    STYLE   one lighting style for all parts (shadow amount, highlight size, gloss size),
            edges moved by dragging on the model; per part only its colors

Nothing here is saved on the objects: the switch is a scene setting of the panel, the style
sliders read and write the parts' own borders. Removing a view = deleting its item in MODES
and its draw function; the part data stays as it is."""
import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty, PointerProperty

from ... import bands
from ... import identity as idn
from . import operators as ops

MODES = [('BAR', "1 Bar", "Color blocks with border handles between them (as before)"),
         ('RAMP', "2 Ramp", "One line per part; the bands on a color ramp in a popup"),
         ('STYLE', "3 Style", "One lighting style for every part, edges dragged on the model; "
                              "per part only its colors")]


# ------------------------------------------------------------------ the style (view 3)
def _obj():
    return ops.active(bpy.context)


def _ref():
    """The part the sliders read: the first split part (the faces in no part without one)."""
    o = _obj()
    if o is None:
        return None
    return o.ppd.parts[0] if len(o.ppd.parts) else o.ppd.base


def _set_all(fn):
    o = _obj()
    if o is None:
        return
    for p in idn.all_parts(o):
        fn(p)


def differ(obj):
    """Whether the parts' borders or shade counts are not all the same."""
    ps = idn.all_parts(obj)
    keys = ("shades", "border_1", "border_2", "gloss_at")
    first = [getattr(ps[0], k) for k in keys]
    return any(abs(getattr(p, k) - v) > 1e-4 for p in ps[1:] for k, v in zip(keys, first))


def _shades_get(self):
    r = _ref()
    return r.shades if r is not None else 3


def _shades_set(self, v):
    _set_all(lambda p: setattr(p, "shades", v))


def _shadow_get(self):
    r = _ref()
    return r.border_1 if r is not None else 0.3


def _shadow_set(self, v):
    _set_all(lambda p: setattr(p, "border_1", v))


def _high_get(self):
    r = _ref()
    return 1.0 - r.border_2 if r is not None else 0.3


def _high_set(self, v):
    _set_all(lambda p: setattr(p, "border_2", 1.0 - v))


def _gloss_get(self):
    r = _ref()
    return 1.0 - r.gloss_at if r is not None else 0.1


def _gloss_set(self, v):
    _set_all(lambda p: setattr(p, "gloss_at", 1.0 - v))


class PPD_RampView(bpy.types.PropertyGroup):
    mode: EnumProperty(name="View", items=MODES, default='BAR',
                       description="How the parts' colors are shown. Only the view changes: "
                                   "every view edits the same colors and borders")
    # no storage: these read and write the parts' own borders
    shades: IntProperty(name="Shades", min=1, max=3, get=_shades_get, set=_shades_set,
                        description="1 = Mid; 2 = Shadow, Mid; 3 = Shadow, Mid, High. "
                                    "For every part")
    shadow: FloatProperty(name="Shadow Amount", min=0.0, max=0.98, subtype='FACTOR',
                          get=_shadow_get, set=_shadow_set,
                          description="How much of the form is in Shadow. For every part")
    high: FloatProperty(name="Highlight Size", min=0.01, max=1.0, subtype='FACTOR',
                        get=_high_get, set=_high_set,
                        description="How much of the form is in High. For every part")
    gloss: FloatProperty(name="Gloss Size", min=0.0, max=1.0, subtype='FACTOR',
                         get=_gloss_get, set=_gloss_set,
                         description="How big the Gloss spot is. For every part")


def view(context):
    v = getattr(context.scene, "ppd_ramp_view", None)
    return v.mode if v is not None else 'BAR'


def draw_switch(layout, context):
    v = getattr(context.scene, "ppd_ramp_view", None)
    row = layout.row(align=True)
    if v is not None:
        row.prop(v, "mode", expand=True)
    row.operator("ppd.part_refresh", text="", icon='FILE_REFRESH')   # rebuilds the shader


# ------------------------------------------------------------------ drawing
def _faces_tools(row, part, edit):
    sub = row.row(align=True)
    sub.enabled = edit
    add = sub.row(align=True)
    add.enabled = bool(part.pid)          # No part: greyed out, keeps the line's width
    o = add.operator("ppd.part_assign", text="", icon='PLUS')
    o.pid = part.pid
    o = add.operator("ppd.part_assign", text="", icon='REMOVE')
    o.pid, o.remove = part.pid, True
    o = sub.operator("ppd.part_select", text="", icon='RESTRICT_SELECT_OFF')
    o.pid = part.pid
    o = sub.operator("ppd.part_select", text="", icon='RESTRICT_SELECT_ON')
    o.pid, o.deselect = part.pid, True


def _swatches(row, part):
    sw = row.row(align=True)
    keys = {1: ("mid",), 2: ("shadow", "mid")}.get(part.shades, ("shadow", "mid", "high"))
    for key in keys:
        sw.prop(part, key, text="")
    g = row.row(align=True)
    g.ui_units_x = 1.2
    g.prop(part, "gloss", text="")


def _unsynced(layout, part, named=False):
    """The ramp was edited in the popup and the popup was closed without Keep."""
    if bands.ramp_matches(part):
        return
    row = layout.row(align=True)
    row.alert = True
    text = "Ramp edited, not kept"
    if named:
        text = f"{part.name if part.pid else 'Default'}: ramp edited, not kept"
    row.label(text=text, icon='ERROR')
    row.operator("ppd.part_ramp_sync", text="Keep").pid = part.pid
    o = row.operator("ppd.part_ramp_sync", text="Undo")
    o.pid, o.revert = part.pid, True


def draw_line(layout, part, edit, popup=True, active=None):
    """[-][+][Shadow|Mid|High][Gloss][ramp][palette][name] [faces][x], one line.
    Everything but the swatches has a fixed width, so the No part line lines up
    with the parts (its missing buttons are drawn greyed out).
    active: None outside the parts list; in it True/False for the highlighted part - its
    name can be edited, the others' names are clicked to highlight them; no x (the
    list's - deletes) and no second line."""
    in_list = active is not None
    col = layout.column(align=True)
    line = col.row(align=True)
    line.scale_y = 1.2
    sp = line.split(factor=0.5, align=True)     # the name side keeps its share of the line
    row = sp.row(align=True)
    if popup:
        sub = row.row(align=True)
        o = sub.operator("ppd.part_band", text="", icon='REMOVE')
        o.pid, o.remove = part.pid, True
        sub.operator("ppd.part_band", text="", icon='ADD').pid = part.pid
    _swatches(row, part)
    if popup:
        row.operator("ppd.part_ramp_popup", text="", icon='NODE_TEXTURE').pid = part.pid
    row.operator("ppd.part_auto", text="", icon='SHADERFX').pid = part.pid
    row = sp.row(align=True)
    name = row.row(align=True)
    if in_list and not (active and part.pid):
        o = name.operator("ppd.part_pick", text=part.name if part.pid else "Default",
                          emboss=bool(active), depress=bool(active))
        o.pid = part.pid
    elif part.pid:
        name.prop(part, "name", text="")
    else:
        name.label(text="Default")
    row.separator(factor=0.5)
    _faces_tools(row, part, edit)
    if in_list:
        return
    x = row.row(align=True)
    x.enabled = bool(part.pid)
    x.operator("ppd.part_delete", text="", icon='X').pid = part.pid
    _unsynced(col, part)


def draw_parts_list(layout, obj, edit, popup=True):
    """A list like Blender's vertex groups: the parts then No part (always last, never
    deleted or moved) in a box, [+ - / up down] beside it. Drawn by hand: a UIList shows
    one collection only and No part is kept apart from the parts (obj.ppd.base)."""
    d = obj.ppd
    act = d.active_pid if any(p.pid == d.active_pid for p in d.parts) else 0
    row = layout.row()
    col = row.box().column(align=True)
    for p in [*d.parts, d.base]:
        draw_line(col, p, edit, popup=popup, active=p.pid == act)
    side = row.column(align=True)
    side.operator("ppd.part_add", text="", icon='ADD')
    rm = side.row(align=True)
    rm.enabled = act != 0
    rm.operator("ppd.part_delete", text="", icon='REMOVE').pid = act
    side.separator()
    side.operator("ppd.part_move", text="", icon='TRIA_UP').up = True
    side.operator("ppd.part_move", text="", icon='TRIA_DOWN')
    # a ramp edited in the popup and not kept: under the list, a list row has one line
    for p in idn.all_parts(obj):
        _unsynced(layout, p, named=True)


def draw_ramp_view(layout, obj, edit):
    draw_parts_list(layout, obj, edit)


def draw_style_view(layout, context, obj, edit):
    v = context.scene.ppd_ramp_view
    box = layout.box()
    box.label(text="Lighting style: every part", icon='LIGHT_SUN')
    col = box.column(align=True)
    col.prop(v, "shades")
    col.prop(v, "shadow", slider=True)
    sub = col.row(align=True)
    sub.enabled = v.shades == 3
    sub.prop(v, "high", slider=True)
    col.prop(v, "gloss", slider=True)
    box.label(text="Or drag it on the model:")
    row = box.row(align=True)
    for key, label in (('SHADOW', "Shadow"), ('HIGH', "Highlight"), ('GLOSS', "Gloss")):
        o = row.operator("ppd.band_edge", text=label, icon='ARROW_LEFTRIGHT')
        o.edge, o.pid = key, -1
    if differ(obj):
        r = box.row()
        r.alert = True
        r.label(text="Parts differ: a slider sets them all the same", icon='INFO')

    layout.label(text="Colors per part")
    draw_parts_list(layout, obj, edit, popup=False)


def claim():
    idn.claim(bpy.types.Scene, "ppd_ramp_view", PPD_RampView)


def register():
    bpy.utils.register_class(PPD_RampView)
    claim()     # shared with the other edition (identity.claim)


def unregister():
    idn.release(bpy.types.Scene, "ppd_ramp_view", PPD_RampView)
    bpy.utils.unregister_class(PPD_RampView)
    other = idn.other_edition("modules.parts.views")
    if other is not None:
        other.claim()
