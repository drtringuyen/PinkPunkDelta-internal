"""Line Art: a Grease Pencil object that draws the outlines of a collection, the same as the
LineArt object of the PPD scene setup - Line Art modifier into layer "Layer" with the "Black"
material, then "GP Taper & Wobble" (geometry nodes) tapering the stroke ends and wobbling the
thickness along the line."""
import bpy
from bpy.props import EnumProperty, PointerProperty, StringProperty

from . import hand

OBJ = "LineArt"
LAYER = "Layer"
MAT = "Black"
NG = "GP Taper & Wobble"
LA_MOD = "Lineart"
GN_MOD = "GeometryNodes"
COLLECTION = "Scene Setup"

# The Line Art modifier as it is on the LineArt object (everything else: Blender's default)
LINEART = {
    "source_type": 'COLLECTION',
    "use_contour": True, "use_loose": True, "use_crease": True, "use_material": False,
    "use_edge_mark": True, "use_intersection": True, "use_light_contour": False,
    "use_shadow": False,
    "crease_threshold": 2.4434609413146973,         # 140 degrees
    "use_crease_on_sharp": True, "use_crease_on_smooth": False,
    "use_object_instances": True, "use_clip_plane_boundaries": True,
    "use_edge_overlap": False, "use_fuzzy_intersections": False, "use_fuzzy_all": False,
    "use_loose_as_contour": False, "use_loose_edge_chain": False,
    "use_geometry_space_chain": False, "use_detail_preserve": False,
    "use_overlap_edge_type_support": False, "use_back_face_culling": False,
    "use_image_boundary_trimming": False,
    "chaining_image_threshold": 0.0010000000474974513,
    "split_angle": 0.0, "smooth_tolerance": 0.0,
    "stroke_depth_offset": 0.05000000074505806, "overscan": 0.10000000149011612,
    "use_multiple_levels": True, "level_start": 0, "level_end": 0,
    "radius": 0.006238260306417942, "opacity": 1.0,
    "use_custom_camera": False, "use_cache": False,
    "silhouette_filtering": 'NONE', "shadow_region_filtering": 'NONE',
}

# GP Taper & Wobble inputs on the modifier: (socket, name, default in the group, value used)
GN_INPUTS = (
    ("Socket_2", "Taper", 1.0, 0.8299999833106995),
    ("Socket_3", "Wobble", 0.5, 0.8899999856948853),
    ("Socket_4", "Wobble Scale", 60.0, 59.529998779296875),
)


# --- data -----------------------------------------------------------------------------------

def _id(sockets, identifier):
    """A socket by its identifier (the Mix node has several sockets per name)."""
    return next(s for s in sockets if s.identifier == identifier)


def ensure_node_group():
    """GP Taper & Wobble: radius *= mix(1, taper curve over the spline, Taper)
                                  * map(noise(position * Wobble Scale), 1-Wobble .. 1+0.6*Wobble)"""
    ng = bpy.data.node_groups.get(NG)
    if ng is not None and ng.bl_idname == 'GeometryNodeTree':
        return ng
    ng = bpy.data.node_groups.new(NG, 'GeometryNodeTree')
    ng.is_modifier = True
    it = ng.interface
    it.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')     # Socket_0
    it.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')    # Socket_1
    for _sid, name, default, _v in GN_INPUTS:
        s = it.new_socket(name, in_out='INPUT', socket_type='NodeSocketFloat')
        s.default_value = default
        s.min_value = 0.0
        if name != "Wobble Scale":
            s.max_value = 1.0
    sock = {i.name: i.identifier for i in it.items_tree if i.in_out == 'INPUT'}

    N = ng.nodes
    L = ng.links

    def node(kind, name, loc):
        n = N.new(kind)
        n.name = name
        n.location = loc
        return n

    gi = node('NodeGroupInput', "Group Input", (-900, 0))
    go = node('NodeGroupOutput', "Group Output", (500, 0))
    sp = node('GeometryNodeSplineParameter', "Spline Parameter", (-900, -250))
    fc = node('ShaderNodeFloatCurve', "Float Curve", (-700, -250))
    mix = node('ShaderNodeMix', "Mix", (-400, -250))
    pos = node('GeometryNodeInputPosition', "Position", (-900, -550))
    noise = node('ShaderNodeTexNoise', "Noise Texture", (-700, -550))
    mr = node('ShaderNodeMapRange', "Map Range", (-500, -550))
    sub = node('ShaderNodeMath', "Math", (-400, -750))
    rad = node('GeometryNodeInputRadius', "Radius", (-400, 50))
    mul1 = node('ShaderNodeMath', "Math.001", (-150, -50))
    mul2 = node('ShaderNodeMath', "Math.002", (50, -50))
    scr = node('GeometryNodeSetCurveRadius', "Set Curve Radius", (250, 0))
    mad = node('ShaderNodeMath', "Math.003", (-400, -900))

    # Taper curve: thin at both ends, full a quarter in
    cm = fc.mapping
    cm.use_clip = True
    cm.clip_min_x, cm.clip_min_y, cm.clip_max_x, cm.clip_max_y = 0.0, 0.0, 1.0, 1.0
    cm.extend = 'EXTRAPOLATED'
    pts = cm.curves[0].points
    want = ((0.0, 0.15000000596046448), (0.25, 1.0), (0.699999988079071, 0.949999988079071),
            (1.0, 0.15000000596046448))
    while len(pts) < len(want):
        pts.new(0.5, 0.5)
    for p, (x, y) in zip(pts, want):
        p.location = (x, y)
        p.handle_type = 'AUTO'
    cm.update()
    fc.inputs["Factor"].default_value = 1.0

    mix.data_type = 'FLOAT'
    mix.blend_type = 'MIX'
    mix.clamp_factor = True
    mix.clamp_result = False
    _id(mix.inputs, "A_Float").default_value = 1.0

    noise.noise_dimensions = '3D'
    noise.noise_type = 'FBM'
    noise.normalize = True
    noise.inputs["Detail"].default_value = 2.0
    noise.inputs["Roughness"].default_value = 0.5
    noise.inputs["Lacunarity"].default_value = 2.0
    noise.inputs["Distortion"].default_value = 0.0

    mr.data_type = 'FLOAT'
    mr.interpolation_type = 'LINEAR'
    mr.clamp = True
    mr.inputs["From Min"].default_value = 0.30000001192092896
    mr.inputs["From Max"].default_value = 0.699999988079071

    sub.operation = 'SUBTRACT'
    sub.inputs[0].default_value = 1.0
    mad.operation = 'MULTIPLY_ADD'
    mad.inputs[1].default_value = 0.6000000238418579
    mad.inputs[2].default_value = 1.0
    mul1.operation = 'MULTIPLY'
    mul2.operation = 'MULTIPLY'

    L.new(_id(gi.outputs, sock["Geometry"]), scr.inputs["Curve"])
    L.new(sp.outputs["Factor"], fc.inputs["Value"])
    L.new(_id(gi.outputs, sock["Taper"]), _id(mix.inputs, "Factor_Float"))
    L.new(fc.outputs["Value"], _id(mix.inputs, "B_Float"))
    L.new(pos.outputs["Position"], noise.inputs["Vector"])
    L.new(_id(gi.outputs, sock["Wobble Scale"]), noise.inputs["Scale"])
    L.new(noise.outputs["Fac"], mr.inputs["Value"])
    L.new(_id(gi.outputs, sock["Wobble"]), sub.inputs[1])
    L.new(sub.outputs["Value"], mr.inputs["To Min"])
    L.new(_id(gi.outputs, sock["Wobble"]), mad.inputs[0])
    L.new(mad.outputs["Value"], mr.inputs["To Max"])
    L.new(rad.outputs["Radius"], mul1.inputs[0])
    L.new(_id(mix.outputs, "Result_Float"), mul1.inputs[1])
    L.new(mul1.outputs["Value"], mul2.inputs[0])
    L.new(mr.outputs["Result"], mul2.inputs[1])
    L.new(mul2.outputs["Value"], scr.inputs["Radius"])
    L.new(scr.outputs["Curve"], go.inputs[0])
    return ng


def ensure_material():
    """Black: a plain black stroke material."""
    mat = bpy.data.materials.get(MAT)
    if mat is not None and mat.is_grease_pencil:
        return mat
    mat = bpy.data.materials.new(MAT)
    bpy.data.materials.create_gpencil_data(mat)
    gp = mat.grease_pencil
    gp.color = (0.0, 0.0, 0.0, 1.0)
    gp.fill_color = (0.0, 0.0, 0.0, 1.0)
    gp.mode = 'LINE'
    gp.stroke_style = 'SOLID'
    return mat


def _target_collection(context):
    col = bpy.data.collections.get(COLLECTION)
    if col is not None and context.scene.user_of_id(col):
        return col
    return context.scene.collection


def lineart_objects(context):
    return [o for o in context.scene.objects
            if o.type == 'GREASEPENCIL' and any(m.type == 'LINEART' for m in o.modifiers)]


def lineart_modifier(o):
    return next((m for m in o.modifiers if m.type == 'LINEART'), None) if o else None


def gn_modifier(o):
    return next((m for m in o.modifiers if m.type == 'NODES' and m.node_group
                 and m.node_group.name.startswith(NG)), None) if o else None


def create(context, source):
    """A new LineArt object drawing *source* (a collection), set up like the scene setup's."""
    gpd = bpy.data.grease_pencils.new(OBJ)
    layer = gpd.layers.new(LAYER)
    layer.frames.new(0)
    mat = ensure_material()
    gpd.materials.append(mat)

    obj = bpy.data.objects.new(OBJ, gpd)
    obj.location = context.scene.cursor.location
    _target_collection(context).objects.link(obj)

    la = obj.modifiers.new(LA_MOD, 'LINEART')
    for k, v in LINEART.items():
        try:
            setattr(la, k, v)
        except (AttributeError, TypeError):
            pass
    la.source_collection = source
    la.target_layer = LAYER
    la.target_material = mat
    la.show_expanded = False

    gn = obj.modifiers.new(GN_MOD, 'NODES')
    gn.node_group = ensure_node_group()
    set_gn_inputs(gn, {sid: v for sid, _n, _d, v in GN_INPUTS})
    return obj


def set_gn_inputs(mod, values):
    for sid, v in values.items():
        try:
            mod[sid] = v
        except (TypeError, KeyError):
            item = getattr(mod.properties.inputs, sid, None)     # Blender 5.x
            if item is not None:
                item.value = v
    mod.node_group.interface_update(bpy.context)


# --- properties / operators -----------------------------------------------------------------

def _poll_collection(self, col):
    return bool(col.all_objects)


class PPD_LINEART(bpy.types.PropertyGroup):
    source: PointerProperty(type=bpy.types.Collection, name="Source", poll=_poll_collection,
                            description="The collection whose outlines are drawn")


class PPD_OT_lineart_add(bpy.types.Operator):
    """Add a LineArt object that draws the outlines of the Source collection (Line Art +
    GP Taper & Wobble, black lines), set up like the PPD scene setup"""
    bl_idname = "ppd.lineart_add"
    bl_label = "Add Line Art"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.mode != 'OBJECT':
            cls.poll_message_set("Object mode only")
            return False
        if context.scene.ppd_lineart.source is None:
            cls.poll_message_set("Pick a Source collection first")
            return False
        return True

    def execute(self, context):
        src = context.scene.ppd_lineart.source
        obj = create(context, src)
        for o in context.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        if context.scene.camera is None:
            self.report({'WARNING'}, f"{obj.name} added - it needs a scene camera to draw")
        else:
            self.report({'INFO'}, f"{obj.name} draws {src.name}")
        return {'FINISHED'}


class PPD_OT_lineart_source_from_active(bpy.types.Operator):
    """Use the collection of the active object as the Source"""
    bl_idname = "ppd.lineart_source_from_active"
    bl_label = "From Active"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        o = context.active_object
        return o is not None and o.type == 'MESH' and bool(o.users_collection)

    def execute(self, context):
        context.scene.ppd_lineart.source = context.active_object.users_collection[0]
        return {'FINISHED'}


class _OnObject:
    object_name: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def target(self):
        o = bpy.data.objects.get(self.object_name)
        return o if o is not None and o.type == 'GREASEPENCIL' else None


class PPD_OT_lineart_hand(_OnObject, bpy.types.Operator):
    """Hand-Drawn on / off: stroke breaks at corners, smoothed lines, overshooting ends and a
    gentle wobble (Grease Pencil modifiers, before Taper & Wobble)"""
    bl_idname = "ppd.lineart_hand"
    bl_label = "Hand-Drawn"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        o = self.target()
        if o is None:
            return {'CANCELLED'}
        if hand.is_on(o):
            hand.turn_off(o)
        else:
            hand.turn_on(o)
        return {'FINISHED'}


EXTRAS = [
    ('BOIL', "Boil", "The wobble changes every few frames, like redrawn animation"),
    (hand.OVERLAP, "Overlap", "Long lines drawn as a few shorter strokes that overlap a little where they meet, like a hand lifting and starting again"),
    (hand.PRESSURE, "Pressure", "Pencil pressure: strength and thickness vary along "
                                "the line"),
    (hand.INNER, "Inner Lines", "Creases, edge marks and intersections thinner than "
                                "the outline")]


class PPD_OT_lineart_hand_extra(_OnObject, bpy.types.Operator):
    """Turn this Hand-Drawn extra on or off"""
    bl_idname = "ppd.lineart_hand_extra"
    bl_label = "Hand-Drawn Extra"
    bl_options = {'REGISTER', 'UNDO'}

    extra: EnumProperty(items=EXTRAS)

    @classmethod
    def description(cls, context, props):
        return next(i[2] for i in EXTRAS if i[0] == props.extra)

    def execute(self, context):
        o = self.target()
        if o is None:
            return {'CANCELLED'}
        if self.extra == 'BOIL':
            hand.set_boil(o, not hand.boil(o))
        else:
            hand.set_extra(o, self.extra, not hand.has_extra(o, self.extra))
        return {'FINISHED'}


CLASSES = (PPD_LINEART, PPD_OT_lineart_add, PPD_OT_lineart_source_from_active,
           PPD_OT_lineart_hand, PPD_OT_lineart_hand_extra)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.ppd_lineart = PointerProperty(type=PPD_LINEART)


def unregister():
    del bpy.types.Scene.ppd_lineart
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
