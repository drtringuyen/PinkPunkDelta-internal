"""Who an object is: the data stored on it, and every name that follows from it.

Object    <name>                        whatever it is called - the file name plays no part
Material  MAT_<name>
Textures  ALB_ / NOR_ / SHD_ / TEX_<name>_k<key>.png in //textures
Canvas    <name>_k<key>.psd             the iPad canvas (and a PSD kept in //textures)

The key keeps two .blend files apart: a Save As forks it (new keys, copied textures), so a
test file never paints into its original's files.
"""
import os
import re
import uuid

import bpy
from mathutils import Vector
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty,
                       IntProperty,
                       FloatVectorProperty, PointerProperty, StringProperty)

KINDS = ("ALB", "NOR", "SHD", "TEX")
# the ramp-only build for customers (build_extension.py --customer): no file renaming, no
# Save As fork - its textures are the delivery's own
CUSTOMER = os.path.isfile(os.path.join(os.path.dirname(__file__), "customer.json"))
BAKED = ("ALB", "NOR")          # SHD / TEX only ever come from files
KIND_LABEL = {"ALB": "Albedo", "NOR": "Normal", "SHD": "Shadow", "TEX": "Texture layer"}
SIZE = 8192                     # every texture is 8K
TEX_FOLDER = "textures"
UV_BAKE = "uv_normal"


def colorspace(kind):
    return 'Non-Color' if kind == "NOR" else 'sRGB'


def _poll_original(self, o):
    return o.type == 'MESH' and o != self.id_data and bool(o.users_scene)


def _bands_changed(self, context):
    from . import bands
    bands.write_part(self)


def _order(self, context):
    """The borders stay in order: Shadow | Mid | High. Gloss is a highlight on its own scale,
    its border independent of these."""
    b1 = min(self.border_1, 0.98)
    b2 = min(max(self.border_2, b1 + 0.01), 0.99)
    for name, v in (("border_1", b1), ("border_2", b2)):
        if abs(getattr(self, name) - v) > 1e-6:
            setattr(self, name, v)
    _bands_changed(self, context)


def _color(name, default):
    return FloatVectorProperty(name=name, subtype='COLOR', size=3, min=0.0, max=1.0,
                               default=default, update=_bands_changed)


def _border(name, default, description):
    return FloatProperty(name=name, min=0.0, max=1.0, default=default, update=_order,
                         description=description + ". Drag left or right", step=1,
                         precision=2)


class PPD_Part(bpy.types.PropertyGroup):
    """A split part: the faces whose PPD_PART is `pid` (0 = the faces in no part). `name` is
    only a label. Its light spectrum: 1-3 shades (Shadow, Mid, High), then Gloss."""
    pid: IntProperty()
    shades: IntProperty(name="Shades", min=1, max=3, default=3, update=_bands_changed,
                        description="1 = Mid; 2 = Shadow, Mid; 3 = Shadow, Mid, High")
    shadow: _color("Shadow", (0.22, 0.22, 0.24))
    mid: _color("Mid", (0.70, 0.70, 0.70))
    high: _color("High", (0.92, 0.92, 0.90))
    gloss: _color("Gloss", (1.0, 1.0, 1.0))
    border_1: _border("Shadow | Mid", 0.30, "Where Shadow ends and Mid begins in the light")
    border_2: _border("Mid | High", 0.70, "Where Mid ends and High begins in the light")
    gloss_at: _border("Gloss starts", 0.90, "Where the highlight starts: higher is a smaller "
                      "Gloss spot, lower a bigger one")
    use_gloss: BoolProperty(name="Gloss", default=True, update=_bands_changed,
                            description="Whether this part has a Gloss highlight at all")


BLEND_ITEMS = [(k, k.replace("_", " ").title(), "") for k in (
    "MIX", "MULTIPLY", "SCREEN", "OVERLAY", "ADD", "SUBTRACT", "DARKEN", "LIGHTEN", "DODGE",
    "BURN", "SOFT_LIGHT", "LINEAR_LIGHT", "DIFFERENCE", "EXCLUSION", "DIVIDE", "HUE",
    "SATURATION", "COLOR", "VALUE")]


def _blend_changed(self, context):
    from . import bands
    bands.write_blend(self.id_data)


class PPD_ObjectData(bpy.types.PropertyGroup):
    is_setup: BoolProperty(default=False)
    key: StringProperty()           # changes only on a fork: tells a duplicate from its source
    part: StringProperty()          # unused since names carry no file name
    synced: StringProperty()        # the name everything was last named after
    original: PointerProperty(
        name="Original", type=bpy.types.Object, poll=_poll_original,
        description="The mesh ALB and NOR are baked from")
    material: PointerProperty(type=bpy.types.Material)
    alb: PointerProperty(type=bpy.types.Image)
    nor: PointerProperty(type=bpy.types.Image)
    shd: PointerProperty(type=bpy.types.Image)
    tex: PointerProperty(type=bpy.types.Image)
    cage: FloatProperty(name="Cage", default=0.02, min=0.0, soft_max=0.5, subtype='DISTANCE',
                        description="How far outside the surface the bake rays start")
    parts: CollectionProperty(type=PPD_Part)
    active_pid: IntProperty(name="Active Part", default=0)  # the list's highlighted part (0: No part)
    base: PointerProperty(type=PPD_Part)                    # the faces in no part
    bands: PointerProperty(type=bpy.types.NodeTree)         # its own NPR_<name>
    npr_source: PointerProperty(type=bpy.types.NodeTree)    # unused since the shader v2
    # how ALB / TEX were blended in Procreate (the group's mode and opacity), applied here
    alb_blend: EnumProperty(name="ALB Blend", items=BLEND_ITEMS, default='MIX',
                            update=_blend_changed)
    alb_opacity: FloatProperty(name="ALB Opacity", min=0.0, max=1.0, default=1.0,
                               subtype='FACTOR', update=_blend_changed)
    tex_blend: EnumProperty(name="TEX Blend", items=BLEND_ITEMS, default='MIX',
                            update=_blend_changed)
    tex_opacity: FloatProperty(name="TEX Opacity", min=0.0, max=1.0, default=1.0,
                               subtype='FACTOR', update=_blend_changed)
    # ALB: 0 takes on the ramp's colors, 1 keeps its own, banded by the ramp's brightness.
    # TEX never takes the ramp's colors: 0 is banded by the ramp's brightness, 1 is flat
    alb_original: FloatProperty(name="ALB Original", min=0.0, max=1.0, default=0.0,
                                subtype='FACTOR', update=_blend_changed,
                                description="How much the ALB paint keeps its own color "
                                            "over the ramp's colors (light still bands it)")
    tex_original: FloatProperty(name="TEX Original", min=0.0, max=1.0, default=0.0,
                                subtype='FACTOR', update=_blend_changed,
                                description="TEX keeps its own colors. 0: banded by the "
                                            "ramp's brightness (Shadow darker, High lighter), "
                                            "1: TEX as painted, no bands")
    canvas: StringProperty(description="Procreate canvas linked to this object by hand")
    # Advance Setup (a project folder with ppd_project.json): the sheet this piece is painted
    # on, and in the master the working file it comes from (both project-relative)
    sheet: StringProperty()
    work_file: StringProperty()
    received: StringProperty()      # master: the Send Back it last took; working file: the Send Out
    # working file: the master's weights as last received (a fingerprint) - the master tells
    # by it whether the rigger changed them since; and the mesh as last sent back or received
    base_weights: StringProperty()
    sent: StringProperty()


class PPD_Sheet(bpy.types.PropertyGroup):
    """A texture sheet of the project: one PSD, one ALB / NOR / SHD / TEX set, one owner
    working file. Paths are relative to the project folder (the master's)."""
    sid: StringProperty()
    label: StringProperty(name="Sheet")
    folder: StringProperty(name="Folder", description="The sheet's textures, from the project folder")
    psd: StringProperty(name="PSD", description="The sheet's PSD, from the project folder")
    owner: StringProperty(name="Owner", description="The working file that bakes and paints it")


class PPD_SceneData(bpy.types.PropertyGroup):
    central: StringProperty()           # old files: the file name every name started with
    central_path: StringProperty()      # the .blend these keys belong to (its home)
    legacy_central: StringProperty()    # the prefix an upgrade took off (Clean Up finds its files)
    keys_seen: StringProperty()         # every key this .blend gave out: Clean Up finds the
                                        # files of objects deleted since
    gizmo_offset: FloatVectorProperty(name="Position", size=2, subtype='XYZ',
                                      unit='LENGTH', default=(0.0, 0.0))
    sheets: CollectionProperty(type=PPD_Sheet)     # Advance Setup: the project's sheets
    active_sheet: IntProperty()
    export_pack: BoolProperty(
        name="Pack Textures", default=True,
        description="Export: the textures go inside the .blend (one file to ship). Off: they "
                    "go into a Textures folder beside it")
    unpack_all_layers: BoolProperty(
        name="All Layers On", default=True,
        description="Unpack: every layer counts, hidden or not (a layer someone forgot to turn "
                    "on is not lost). Off: only the layers turned on in the PSD count")


def scene_data():
    """One per file: the first scene's, so several scenes cannot disagree."""
    return bpy.data.scenes[0].ppd


def file_stem(path=None):
    path = bpy.data.filepath if path is None else path
    return os.path.splitext(os.path.basename(path))[0] if path else ""


def objects():
    return [o for o in bpy.data.objects
            if o.type == 'MESH' and o.library is None and o.ppd.is_setup]


def active(context):
    """The active object if it is a set-up one, else None."""
    o = getattr(context, "active_object", None)
    return o if o is not None and o.type == 'MESH' and o.library is None \
        and o.ppd.is_setup else None


def safe_part(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "Part"


def strip_prefix(name, prefix):
    """An old name without its file name: 'Tractor.Wheel' -> 'Wheel'."""
    if prefix and name.lower().startswith(prefix.lower() + ".") and len(name) > len(prefix) + 1:
        return name[len(prefix) + 1:]
    return name


def image(obj, kind):
    return getattr(obj.ppd, kind.lower())


def set_image(obj, kind, img):
    setattr(obj.ppd, kind.lower(), img)


def tex_dir(blend=None):
    blend = blend or bpy.data.filepath
    return os.path.join(os.path.dirname(blend), TEX_FOLDER) if blend else ""


def tex_file(name, key, kind):
    return f"{kind}_{safe_part(name)}_k{key[:KEY_LEN]}.png"


def tex_path(obj, kind, blend=None, key=None):
    sh = sheet_of(obj) if blend is None and key is None else None
    if sh is not None:
        return sheet_tex_path(sh, kind)
    return os.path.join(tex_dir(blend), tex_file(obj.name, key or obj.ppd.key, kind))


def psd_path(obj, name=None, blend=None, key=None):
    """A PSD kept beside the textures: named as its canvas. A sheet's: where the sheet says."""
    sh = sheet_of(obj) if blend is None and key is None and name is None else None
    if sh is not None:
        return project_abs(sh.psd)
    return os.path.join(tex_dir(blend),
                        f"{safe_part(name or obj.name)}_k{(key or obj.ppd.key)[:KEY_LEN]}.psd")


# ------------------------------------------------------------------ Advance Setup: projects
# A project is a folder holding ppd_project.json and the master .blend; its working files sit
# below it (01.Bake). Every path the project stores is relative to that folder, so it works
# from any drive letter. Outside a project nothing here changes how the add-on behaves.
PROJECT_FILE = "ppd_project.json"
FINAL_TEXTURES = "02.FinalTextures"
_root_cache = {}


def project_root(blend=None):
    """The project folder the .blend is in (or below), '' when none."""
    blend = bpy.data.filepath if blend is None else blend
    if not blend:
        return ""
    d = os.path.dirname(os.path.abspath(blend))
    hit = _root_cache.get(d)
    if hit is not None:
        return hit
    found, cur = "", d
    for _ in range(4):
        if os.path.isfile(os.path.join(cur, PROJECT_FILE)):
            found = cur
            break
        up = os.path.dirname(cur)
        if up == cur:
            break
        cur = up
    _root_cache[d] = found
    return found


def forget_projects():
    _root_cache.clear()


def in_project():
    return bool(project_root())


def project_abs(rel):
    root = project_root()
    return os.path.normpath(os.path.join(root, rel)) if root and rel else ""


def project_rel(path):
    root = project_root()
    if not root or not path:
        return ""
    try:
        return os.path.relpath(os.path.abspath(path), root).replace("\\", "/")
    except ValueError:          # another drive
        return ""


def is_master(blend=None):
    """The .blend that sits in the project folder itself (the rig)."""
    blend = bpy.data.filepath if blend is None else blend
    root = project_root(blend)
    return bool(root) and os.path.normcase(os.path.dirname(os.path.abspath(blend))) == \
        os.path.normcase(root)


def sheet_by_id(sid):
    if not sid:
        return None
    for sh in scene_data().sheets:
        if sh.sid == sid:
            return sh
    return None


def sheet_of(obj):
    """obj's sheet - only inside a project, else None (the add-on's own naming applies)."""
    sid = getattr(obj.ppd, "sheet", "")
    if not sid or not in_project():
        return None
    return sheet_by_id(sid)


def sheet_tex_file(sh, kind):
    return f"{kind}_{safe_part(sh.label)}.png"


def sheet_tex_path(sh, kind):
    return os.path.join(project_abs(sh.folder), sheet_tex_file(sh, kind))


def sheet_pieces(obj):
    """The set-up objects of this file painted on obj's sheet, obj first."""
    sid = obj.ppd.sheet
    if not sid:
        return [obj]
    rest = [o for o in objects() if o != obj and o.ppd.sheet == sid]
    return [obj] + sorted(rest, key=lambda o: o.name)


def owns_sheet(sh, blend=None):
    """This .blend bakes and paints the sheet (its owner)."""
    blend = bpy.data.filepath if blend is None else blend
    return bool(sh.owner) and project_rel(blend) == sh.owner


def sheet_problem(obj):
    """Why this file may not write obj's textures ('' = it may): only the sheet's owner
    working file bakes, sends and unpacks it - the master only shows it."""
    sh = sheet_of(obj)
    if sh is None or owns_sheet(sh):
        return ""
    return f"Sheet '{sh.label}' is painted in {sh.owner or 'its working file'}, not here"


def legacy_tex_path(name, kind, blend=None):
    """Where an old file (before the key was in the name) kept the texture."""
    return os.path.join(tex_dir(blend), f"{kind}_{name}.png")


def abspath(img):
    fp = img.filepath_raw or img.filepath
    return os.path.normpath(bpy.path.abspath(fp, library=img.library)) if fp else ""


def relpath(path):
    try:
        return bpy.path.relpath(path)
    except ValueError:          # another drive
        return path


def bake_uv(obj):
    uvs = obj.data.uv_layers
    uv = uvs.get(UV_BAKE) or uvs.active
    return uv.name if uv else ""


def original_gone(obj):
    """The Original is only kept alive by our pointer: no scene shows it any more - it was
    joined into another mesh or deleted."""
    src = obj.ppd.original
    return src is not None and not src.users_scene


def original_problem(obj):
    """Why the Original cannot be used ('' = fine)."""
    src = obj.ppd.original
    if src is None:
        return "No Source Mesh picked"
    if original_gone(obj):
        return f"Source Mesh '{src.name}' is gone (joined or deleted)"
    return ""


def _box(o):
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return ([min(p[i] for p in pts) for i in range(3)],
            [max(p[i] for p in pts) for i in range(3)])


def _volume(lo, hi, pad=0.0):
    v = 1.0
    for i in range(3):
        v *= max(hi[i] - lo[i] + 2 * pad, 0.0)
    return v


def _covered(a, b, pad=0.01):
    """How much of box a lies inside box b (0..1); `pad` keeps flat boxes measurable."""
    (alo, ahi), (blo, bhi) = a, b
    inter = 1.0
    for i in range(3):
        inter *= max(min(ahi[i], bhi[i]) + pad - max(alo[i], blo[i]) + pad, 0.0)
    whole = _volume(alo, ahi, pad)
    return inter / whole if whole else 0.0


def find_original(obj, scene):
    """The scene mesh that most likely is obj's Original: one that encloses where the old,
    gone Original was (or obj itself, when none was picked) and has more faces than obj.
    None when nothing fits well."""
    src = obj.ppd.original
    ref = _box(src if src is not None else obj)
    best, best_key = None, None
    for o in scene.objects:
        if o.type != 'MESH' or o == obj or o == src or o.ppd.is_setup:
            continue
        if len(o.data.polygons) <= len(obj.data.polygons):
            continue
        box = _box(o)
        c = _covered(ref, box)
        if c < 0.9:
            continue
        key = (round(c, 2), -_volume(*box))     # covers most, then the snuggest
        if best_key is None or key > best_key:
            best, best_key = o, key
    return best


def fetch_original(obj, scene):
    """A missing or gone Original is replaced by find_original. Returns the new one or None.
    Call only from an UNDO operator."""
    if not original_problem(obj):
        return None
    new = find_original(obj, scene)
    if new is not None:
        obj.ppd.original = new
    return new


KEY_LEN = 6


def new_key():
    """A new key, remembered as this .blend's."""
    k = uuid.uuid4().hex
    remember_key(k)
    return k


def remember_key(key):
    s = scene_data()
    if key and key not in s.keys_seen.split():
        s.keys_seen = (s.keys_seen + " " + key).strip()


def keys_seen():
    return set(scene_data().keys_seen.split()) | {o.ppd.key for o in objects() if o.ppd.key}


def short_key(obj):
    """The key a PSD carries: the sheet's in a project, else the object's."""
    sh = sheet_of(obj)
    return (sh.sid if sh is not None else obj.ppd.key)[:KEY_LEN]


def canvas_name(obj):
    """The Procreate canvas: the object's name to read, its key to find it again after a
    rename: 'Wheel_k3f9a2c'. In a project: the sheet's label and key."""
    sh = sheet_of(obj)
    return f"{safe_part(sh.label if sh is not None else obj.name)}_k{short_key(obj)}"


KEY_RE = re.compile(r"_k([0-9a-f]{%d,32})(?![0-9a-f])" % KEY_LEN, re.I)
UV_KEY_RE = re.compile(r"(?<![0-9a-z])k([0-9a-f]{%d,32})(?![0-9a-z])" % KEY_LEN, re.I)


def key_in(text, layer=False):
    m = (UV_KEY_RE if layer else KEY_RE).search(text or "")
    return m.group(1).lower() if m else ""


def by_key(short):
    """The set-up object whose key starts with `short`, None when none or several do. In a
    project the key may be a sheet's: its first piece in this file."""
    if short and in_project():
        pieces = [o for o in objects() if o.ppd.sheet and o.ppd.sheet.startswith(short)]
        if pieces:
            return sorted(pieces, key=lambda o: o.name)[0]
    hits = [o for o in objects() if short and o.ppd.key.startswith(short)]
    return hits[0] if len(hits) == 1 else None


def all_parts(obj):
    """The faces in no part first (pid 0), then the split parts."""
    d = obj.ppd
    return [d.base, *d.parts]


def mid_index(part):
    return 0 if part.shades == 1 else 1


def shade_colors(part):
    if part.shades == 1:
        return [part.mid]
    return [part.shadow, part.mid] + ([part.high] if part.shades == 3 else [])


CLASSES = (PPD_Part, PPD_ObjectData, PPD_Sheet, PPD_SceneData)

# ------------------------------------------------------------------ shared with the other edition
# The production add-on (PinkPunkDelta_internal) and the customer one (PinkPunkDelta_external,
# made by build_customer.py) may be enabled together. They read the same data (obj.ppd, ...):
# whichever comes first defines it, the other uses it; one turned off hands it to the other.
# The names are split so build_customer.py's renaming leaves them as they are.
EDITIONS = ("PinkPunkDelta_" + "internal", "PinkPunkDelta_" + "external")


def claim(owner, name, group):
    """owner.name = PointerProperty(group), unless the other edition defined it already.
    Nothing when group is not registered (Blender quitting turns the editions off one by one)."""
    if getattr(group, "is_registered", False) and name not in owner.bl_rna.properties:
        setattr(owner, name, PointerProperty(type=group))


def release(owner, name, group):
    """Undo claim: only when it is this edition's definition."""
    p = owner.bl_rna.properties.get(name)
    if p is not None and p.fixed_type.identifier == group.bl_rna.identifier:
        delattr(owner, name)


def other_edition(module):
    """The other edition's `module` (e.g. 'identity') when it is enabled, else None."""
    import sys
    me = __package__.split(".")[0]
    for pkg in EDITIONS:
        if pkg != me and pkg in bpy.context.preferences.addons:
            return sys.modules.get(f"{pkg}.{module}")
    return None


def claim_all():
    claim(bpy.types.Object, "ppd", PPD_ObjectData)
    claim(bpy.types.Scene, "ppd", PPD_SceneData)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    claim_all()


def unregister():
    release(bpy.types.Scene, "ppd", PPD_SceneData)
    release(bpy.types.Object, "ppd", PPD_ObjectData)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    other = other_edition("identity")
    if other is not None:
        other.claim_all()
