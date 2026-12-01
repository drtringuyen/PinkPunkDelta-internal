"""Split parts: numbers in the face attribute PPD_PART. One number per face, so a face is in
one part at most."""
import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, IntProperty, StringProperty

from ... import bands
from ... import identity as idn


def active(context):
    o = context.active_object
    return o if o is not None and o.type == 'MESH' and o.library is None \
        and o.ppd.is_setup else None


def part_of(obj, pid):
    return next((p for p in idn.all_parts(obj) if p.pid == pid), None)


def layer(obj, create=False):
    """(bmesh, PPD_PART layer) in Edit Mode."""
    bm = bmesh.from_edit_mesh(obj.data)
    lay = bm.faces.layers.int.get(bands.ATTR)
    if lay is None and create:
        lay = bm.faces.layers.int.new(bands.ATTR)
    return bm, lay


def values(me):
    """PPD_PART of every face (Object Mode)."""
    out = np.zeros(len(me.polygons), np.int32)
    a = me.attributes.get(bands.ATTR)
    if a is not None and a.domain == 'FACE' and a.data_type == 'INT' and len(a.data) == len(out):
        a.data.foreach_get("value", out)
    return out


def counts(obj):
    """{pid: faces} ({} for a big mesh in Edit Mode: too slow to count on every redraw)."""
    if obj.mode == 'EDIT':
        bm, lay = layer(obj)
        if len(bm.faces) > 30000:
            return None
        v = [f[lay] for f in bm.faces] if lay is not None else [0] * len(bm.faces)
        v = np.array(v, np.int32)
    else:
        v = values(obj.data)
    pids, n = np.unique(v, return_counts=True)
    return dict(zip(pids.tolist(), n.tolist()))


class _Edit:
    bl_options = {'REGISTER', 'UNDO'}

    pid: IntProperty(options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        if active(context) is None or context.mode != 'EDIT_MESH':
            cls.poll_message_set("Edit Mode of a set-up object")
            return False
        return True


class PPD_OT_part_add(bpy.types.Operator):
    """New split part with its own color ramp. In Edit Mode it takes the selected faces"""
    bl_idname = "ppd.part_add"
    bl_label = "Add Split Part"
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(name="Name", options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return active(context) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        obj = active(context)
        d = obj.ppd
        name = self.name.strip() or f"Part {len(d.parts) + 1}"
        if any(p.name.casefold() == name.casefold() for p in d.parts):
            self.report({'ERROR'}, f"There is a part {name} already")
            return {'CANCELLED'}
        used = {p.pid for p in d.parts}
        pid = max(used | set((counts(obj) or {}).keys()) | {0}) + 1
        p = d.parts.add()
        p.name, p.pid = name, pid
        d.active_pid = pid
        bands.copy_bands(d.base, p)        # it starts as the faces around it look
        try:
            bands.build(obj)
        except RuntimeError as e:
            d.parts.remove(len(d.parts) - 1)
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        n = 0
        if obj.mode == 'EDIT':
            bm, lay = layer(obj, create=True)
            for f in bm.faces:
                if f.select:
                    f[lay] = pid
                    n += 1
            bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        elif obj.data.attributes.get(bands.ATTR) is None:
            obj.data.attributes.new(bands.ATTR, 'INT', 'FACE')
        self.report({'INFO'}, f"{name}: {n} faces")
        return {'FINISHED'}


class PPD_OT_part_assign(_Edit, bpy.types.Operator):
    """Put the selected faces into this part"""
    bl_idname = "ppd.part_assign"
    bl_label = "Assign to Part"

    remove: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, props):
        return "Take the selected faces out of this part" if props.remove else cls.__doc__

    def execute(self, context):
        obj = active(context)
        bm, lay = layer(obj, create=True)
        for f in bm.faces:
            if f.select and (not self.remove or f[lay] == self.pid):
                f[lay] = 0 if self.remove else self.pid
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        return {'FINISHED'}


class PPD_OT_part_select(_Edit, bpy.types.Operator):
    """Select this part's faces"""
    bl_idname = "ppd.part_select"
    bl_label = "Select Part"

    deselect: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, props):
        if props.deselect:
            return "Deselect this part's faces"
        return "Select the Default faces (in no split part)" if props.pid == 0 else cls.__doc__

    def execute(self, context):
        obj = active(context)
        # vertex mode would also select the faces enclosed by this part's corners
        context.tool_settings.mesh_select_mode = (False, False, True)
        bm, lay = layer(obj)
        bm.select_mode = {'FACE'}
        bm.select_flush_mode()
        for f in bm.faces:
            if (f[lay] if lay is not None else 0) == self.pid and not f.hide:
                f.select_set(not self.deselect)
        bm.select_flush_mode()
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        return {'FINISHED'}


class PPD_OT_part_delete(bpy.types.Operator):
    """Delete this part and its color ramp. The faces stay, in no part"""
    bl_idname = "ppd.part_delete"
    bl_label = "Delete Split Part"
    bl_options = {'REGISTER', 'UNDO'}

    pid: IntProperty(options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return active(context) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        obj = active(context)
        p = part_of(obj, self.pid)
        if p is None or not self.pid:
            return {'CANCELLED'}
        if obj.mode == 'EDIT':
            bm, lay = layer(obj)
            if lay is not None:
                for f in bm.faces:
                    if f[lay] == self.pid:
                        f[lay] = 0
                bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        else:
            a = obj.data.attributes.get(bands.ATTR)
            if a is not None:
                v = values(obj.data)
                v[v == self.pid] = 0
                a.data.foreach_set("value", v)
                obj.data.update()
        d = obj.ppd
        i = list(d.parts).index(p)
        d.parts.remove(i)
        if d.active_pid == self.pid:        # the one after it, or before it, or No part
            d.active_pid = d.parts[min(i, len(d.parts) - 1)].pid if len(d.parts) else 0
        try:
            bands.build(obj)
        except RuntimeError as e:
            self.report({'WARNING'}, str(e))
        return {'FINISHED'}


class PPD_OT_part_pick(bpy.types.Operator):
    """Highlight this part in the list (then its name can be edited)"""
    bl_idname = "ppd.part_pick"
    bl_label = "Highlight Part"
    bl_options = {'REGISTER', 'UNDO'}

    pid: IntProperty(options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return active(context) is not None

    def execute(self, context):
        active(context).ppd.active_pid = self.pid
        return {'FINISHED'}


class PPD_OT_part_move(bpy.types.Operator):
    """Move the highlighted part up or down the list. No part stays last"""
    bl_idname = "ppd.part_move"
    bl_label = "Move Split Part"
    bl_options = {'REGISTER', 'UNDO'}

    up: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, props):
        return "Move the highlighted part up" if props.up else "Move the highlighted part down"

    @classmethod
    def poll(cls, context):
        obj = active(context)
        return obj is not None and obj.ppd.active_pid != 0 and len(obj.ppd.parts) > 1

    def execute(self, context):
        d = active(context).ppd
        pids = [p.pid for p in d.parts]
        if d.active_pid not in pids:
            return {'CANCELLED'}
        i = pids.index(d.active_pid)
        j = i - 1 if self.up else i + 1
        if not 0 <= j < len(pids):
            return {'CANCELLED'}
        d.parts.move(i, j)      # the shader goes by pid, so the order is only the list's
        return {'FINISHED'}


class PPD_OT_part_copy_ramp(bpy.types.Operator):
    """Give this part's colors and borders to every other part of the object"""
    bl_idname = "ppd.part_copy_ramp"
    bl_label = "Copy Colors to All Parts"
    bl_options = {'REGISTER', 'UNDO'}

    pid: IntProperty(options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return active(context) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        obj = active(context)
        src = part_of(obj, self.pid)
        for p in idn.all_parts(obj):
            if src is not None and p.pid != self.pid:
                bands.copy_bands(src, p)
        return {'FINISHED'}


class PPD_OT_part_band(bpy.types.Operator):
    """Add a shade to this part's light: Shadow, then High"""
    bl_idname = "ppd.part_band"
    bl_label = "Add or Remove a Shade"
    bl_options = {'REGISTER', 'UNDO'}

    pid: IntProperty(options={'HIDDEN'})
    remove: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, props):
        if props.remove:
            return "Remove a shade from this part's light: High, then Shadow"
        return cls.__doc__

    @classmethod
    def poll(cls, context):
        return active(context) is not None

    def execute(self, context):
        p = part_of(active(context), self.pid)
        if p is None:
            return {'CANCELLED'}
        n = p.shades + (-1 if self.remove else 1)
        if not 1 <= n <= 3:
            self.report({'INFO'}, "1 to 3 shades, and Gloss")
            return {'CANCELLED'}
        p.shades = n
        return {'FINISHED'}


class PPD_OT_part_auto(bpy.types.Operator):
    """Fill this part's ramp from the Concept Palette (Image Editor, PPD): the main color becomes the nearest palette color, Shadow / High / Gloss the palette colors that suit it best. Without a palette they are estimated from the main color"""
    bl_idname = "ppd.part_auto"
    bl_label = "Ramp from Palette"
    bl_options = {'REGISTER', 'UNDO'}

    pid: IntProperty(options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return active(context) is not None

    def execute(self, context):
        from . import shades
        p = part_of(active(context), self.pid)
        if p is None:
            return {'CANCELLED'}
        pal = getattr(context.scene, "ppd_palette", None)
        palette = [tuple(c.color) for c in pal.colors] if pal is not None else []
        if p.shades < 3:
            p.shades = 3
        if not palette:
            for key, color in shades.estimate(tuple(p.mid)).items():
                setattr(p, key, color)
            self.report({'INFO'}, "No Concept Palette: estimated from the main color")
            return {'FINISHED'}
        colors, missing = shades.from_palette(tuple(p.mid), palette)
        for key in ("mid", "shadow", "high", "gloss"):
            setattr(p, key, colors[key])
        if missing:
            self.report({'WARNING'}, f"No palette color fits {', '.join(missing)}: estimated. "
                                     "Pick more colors, or drag one onto it")
        else:
            self.report({'INFO'}, "All four from the Concept Palette")
        return {'FINISHED'}


class PPD_OT_shader_update(bpy.types.Operator):
    """Give every set-up object still on the shader of an older version the new one. Its split parts stay; colors set in the bar stay"""
    bl_idname = "ppd.shader_update"
    bl_label = "Update Shader"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        done = bands.upgrade_all()
        self.report({'INFO'}, f"New shader for {len(done)} object(s)" if done
                    else "Every object has the new shader")
        return {'FINISHED'}


class PPD_OT_part_refresh(bpy.types.Operator):
    """Build this object's shader again from its parts and colors"""
    bl_idname = "ppd.part_refresh"
    bl_label = "Rebuild Shader"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return active(context) is not None

    def execute(self, context):
        try:
            bands.build(active(context))
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        return {'FINISHED'}


class PPD_OT_part_ramp_popup(bpy.types.Operator):
    """Edit this part's bands on a color ramp: drag a stop to move a border, click one for its color. OK keeps it"""
    bl_idname = "ppd.part_ramp_popup"
    bl_label = "Bands"
    bl_options = {'REGISTER', 'UNDO'}

    pid: IntProperty(options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return active(context) is not None

    def _part(self, context):
        obj = active(context)
        return part_of(obj, self.pid) if obj is not None else None

    def invoke(self, context, event):
        p = self._part(context)
        if p is None or bands.ramp(p.id_data, p.pid) is None:
            self.report({'ERROR'}, "No ramp in the shader: rebuild it")
            return {'CANCELLED'}
        bands.write_part(p)        # the ramp shows the part's data when the popup opens
        return context.window_manager.invoke_props_dialog(
            self, width=440, title=f"Bands: {p.name or 'Default'}", confirm_text="Keep")

    def draw(self, context):
        p = self._part(context)
        if p is None:
            return
        node = bands.ramp(p.id_data, p.pid)
        col = self.layout.column()
        col.label(text="Light: dark on the left, lit on the right. Up to 3 stops", icon='LIGHT_SUN')
        col.template_color_ramp(node, "color_ramp", expand=True)
        if len(node.color_ramp.elements) > 3:
            col.label(text="Only the first 3 stops are kept", icon='ERROR')
        col.separator()
        col.label(text="Gloss: a highlight of its own, above the slider", icon='SHADING_RENDERED')
        row = col.row(align=True)
        row.prop(p, "gloss_at", text="Gloss starts", slider=True)
        sw = row.row(align=True)
        sw.ui_units_x = 2
        sw.prop(p, "gloss", text="")

    def execute(self, context):
        p = self._part(context)
        if p is None:
            return {'CANCELLED'}
        bands.take_ramp(p)
        return {'FINISHED'}

    def cancel(self, context):
        p = self._part(context)
        if p is not None:
            bands.write_part(p)     # the ramp as the part's data has it


class PPD_OT_part_ramp_sync(bpy.types.Operator):
    """Keep the ramp as it was edited in the popup"""
    bl_idname = "ppd.part_ramp_sync"
    bl_label = "Keep Ramp"
    bl_options = {'REGISTER', 'UNDO'}

    pid: IntProperty(options={'HIDDEN'})
    revert: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, props):
        return "Put the ramp back as it was" if props.revert else cls.__doc__

    @classmethod
    def poll(cls, context):
        return active(context) is not None

    def execute(self, context):
        p = part_of(active(context), self.pid)
        if p is None:
            return {'CANCELLED'}
        bands.write_part(p) if self.revert else bands.take_ramp(p)
        return {'FINISHED'}


EDGES = [('SHADOW', "Shadow Edge", "Where Shadow turns into Mid"),
         ('HIGH', "Highlight Edge", "Where Mid turns into High"),
         ('GLOSS', "Gloss Edge", "Where the Gloss spot starts")]
EDGE_PROP = {'SHADOW': "border_1", 'HIGH': "border_2", 'GLOSS': "gloss_at"}
EDGE_SIGN = {'SHADOW': 1.0, 'HIGH': -1.0, 'GLOSS': -1.0}     # drag right = more of it
EDGE_WORD = {'SHADOW': "more shadow", 'HIGH': "bigger highlight", 'GLOSS': "bigger gloss"}


def set_edges(part, b1, b2, gloss_at):
    """All three borders at once, without the order checks pushing one."""
    part.border_2 = 0.99
    part.border_1 = b1
    part.border_2 = b2
    part.gloss_at = gloss_at


class PPD_OT_band_edge(bpy.types.Operator):
    """Move a band edge right on the model: the bands show in plain colors (Shadow blue, Mid gray, High yellow, Gloss pink), drag the mouse left or right, click to keep"""
    bl_idname = "ppd.band_edge"
    bl_label = "Move Band Edge"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    edge: bpy.props.EnumProperty(items=EDGES, name="Edge")
    pid: IntProperty(default=-1, options={'HIDDEN'})       # -1: every part

    @classmethod
    def poll(cls, context):
        return active(context) is not None and context.area is not None \
            and context.area.type == 'VIEW_3D'

    def _parts(self):
        obj = self._obj
        ps = idn.all_parts(obj)
        return ps if self.pid < 0 else [p for p in ps if p.pid == self.pid]

    def _start_drag(self, x):
        self._x0 = x
        prop = EDGE_PROP[self.edge]
        self._base = [getattr(p, prop) for p in self._parts()]

    def _status(self, context):
        p = self._parts()[0] if self._parts() else None
        v = getattr(p, EDGE_PROP[self.edge]) if p is not None else 0.0
        name = dict((k, n) for k, n, _d in EDGES)[self.edge]
        context.area.header_text_set(
            f"{name}: {v:.2f}   drag right = {EDGE_WORD[self.edge]}   "
            "Tab: next edge   Shift: fine   Click / Enter: keep   Esc / right-click: undo")

    def invoke(self, context, event):
        self._obj = active(context)
        if not bands.ours(self._obj.ppd.bands):
            self.report({'ERROR'}, "This object has no current shader: rebuild it")
            return {'CANCELLED'}
        self._orig = [(p.border_1, p.border_2, p.gloss_at) for p in self._parts()]
        self._width = max(200, context.area.width)
        self._start_drag(event.mouse_x)
        bands.show_bands(self._obj, True)
        self._status(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _end(self, context):
        context.area.header_text_set(None)
        bands.show_bands(self._obj, False)
        context.area.tag_redraw()

    def modal(self, context, event):
        if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN',
                          'TRACKPADZOOM', 'NDOF_MOTION'} or event.type.startswith('NDOF'):
            return {'PASS_THROUGH'}
        if event.type == 'MOUSEMOVE':
            scale = (0.1 if event.shift else 1.0) / (0.6 * self._width)
            delta = (event.mouse_x - self._x0) * scale * EDGE_SIGN[self.edge]
            prop = EDGE_PROP[self.edge]
            for p, v in zip(self._parts(), self._base):
                setattr(p, prop, min(max(v + delta, 0.0), 1.0))
            bands.show_bands(self._obj, True)       # writing a part shows its colors again
            self._status(context)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFT_SHIFT' or event.type == 'RIGHT_SHIFT':
            self._start_drag(event.mouse_x)         # fine mode from here, no jump
            return {'RUNNING_MODAL'}
        if event.type == 'TAB' and event.value == 'PRESS':
            keys = [k for k, _n, _d in EDGES]
            self.edge = keys[(keys.index(self.edge) + 1) % len(keys)]
            self._start_drag(event.mouse_x)
            self._status(context)
            return {'RUNNING_MODAL'}
        if event.type in {'LEFTMOUSE', 'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            self._end(context)
            return {'FINISHED'}
        if event.type in {'RIGHTMOUSE', 'ESC'} and event.value == 'PRESS':
            for p, (b1, b2, g) in zip(self._parts(), self._orig):
                set_edges(p, b1, b2, g)
            self._end(context)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


CLASSES = (PPD_OT_part_add, PPD_OT_part_assign, PPD_OT_part_select, PPD_OT_part_delete,
           PPD_OT_part_pick, PPD_OT_part_move,
           PPD_OT_part_copy_ramp, PPD_OT_part_band, PPD_OT_part_auto, PPD_OT_shader_update,
           PPD_OT_part_refresh, PPD_OT_part_ramp_popup, PPD_OT_part_ramp_sync, PPD_OT_band_edge)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
