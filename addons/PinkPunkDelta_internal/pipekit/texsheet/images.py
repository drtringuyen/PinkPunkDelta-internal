"""Pixels for a sheet's PSD, from Blender: image files, a mesh's UV layout, its faces flat in a
color each. All top-down uint8 RGBA (H, W, 4), straight alpha, as psd.write wants them."""
import bpy
import numpy as np


def pixels_of(path, colorspace, size):
    """An image file as top-down uint8 RGBA, scaled to `size` when it is not."""
    work = bpy.data.images.load(path, check_existing=False)
    try:
        work.colorspace_settings.name = colorspace
        if tuple(work.size) != (size, size):
            work.scale(size, size)
        buf = np.empty(size * size * 4, np.float32)
        work.pixels.foreach_get(buf)
    finally:
        bpy.data.images.remove(work)
    np.multiply(buf, 255, out=buf)
    np.add(buf, .5, out=buf)
    np.clip(buf, 0, 255, out=buf)
    return np.ascontiguousarray(buf.astype(np.uint8).reshape(size, size, 4)[::-1])


def uv_layout(me, uv_name, size, width=3):
    """The UV edges of mesh `me` (its UV map uv_name) as black lines on a transparent layer:
    readable on any painting."""
    out = np.zeros((size, size, 4), np.uint8)
    uv = me.uv_layers.get(uv_name)
    n = len(me.loops)
    if uv is None or not n:
        return out
    co = np.empty(n * 2, np.float32)
    uv.uv.foreach_get("vector", co)
    co = co.reshape(-1, 2)
    start = np.empty(len(me.polygons), np.int32)
    total = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("loop_start", start)
    me.polygons.foreach_get("loop_total", total)
    nxt = np.arange(1, n + 1)
    nxt[start + total - 1] = start
    seg = np.concatenate((co, co[nxt]), axis=1)
    flip = (seg[:, 0] > seg[:, 2]) | ((seg[:, 0] == seg[:, 2]) & (seg[:, 1] > seg[:, 3]))
    seg[flip] = seg[flip][:, [2, 3, 0, 1]]
    seg = np.unique(seg, axis=0)            # an edge inside an island is there twice
    p0, p1 = seg[:, :2] * size, seg[:, 2:] * size
    alpha = out[:, :, 3]
    for s in range(0, len(seg), 20000):
        a, d = p0[s:s + 20000], (p1 - p0)[s:s + 20000]
        steps = np.ceil(np.abs(d).max(axis=1)).astype(np.int64) + 1
        steps = np.minimum(steps, size * 4)
        idx = np.repeat(np.arange(len(a)), steps)
        first = np.repeat(np.cumsum(steps) - steps, steps)
        t = (np.arange(steps.sum()) - first) / np.maximum(steps[idx] - 1, 1)
        p = a[idx] + d[idx] * t[:, None]
        x, y = p[:, 0].astype(np.int64), size - 1 - p[:, 1].astype(np.int64)
        for dx in range(width):
            for dy in range(width):
                xx, yy = x + dx - width // 2, y + dy - width // 2
                ok = (xx >= 0) & (xx < size) & (yy >= 0) & (yy < size)
                alpha[yy[ok], xx[ok]] = 255
    return out


def srgb(c):
    """Linear 0-1 -> sRGB 0-1."""
    c = np.clip(np.asarray(c, np.float64), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def _offscreen(size):
    import gpu
    try:
        return gpu.types.GPUOffScreen(size, size, format='RGBA8')
    except SystemError:             # Blender without a window: start the GPU first
        gpu.init()
        return gpu.types.GPUOffScreen(size, size, format='RGBA8')


def uv_faces(me, uv_name, colors, size):
    """The faces of `me` drawn flat in UV space: colors (n faces x 4, 0-1, as shown) each.
    Transparent where no face is."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    from mathutils import Matrix
    uv = me.uv_layers.get(uv_name)
    if uv is None or not len(me.polygons):
        return np.zeros((size, size, 4), np.uint8)
    me.calc_loop_triangles()
    nt = len(me.loop_triangles)
    loops = np.empty(nt * 3, np.int32)
    me.loop_triangles.foreach_get("loops", loops)
    poly = np.empty(nt, np.int32)
    me.loop_triangles.foreach_get("polygon_index", poly)
    co = np.empty(len(me.loops) * 2, np.float32)
    uv.uv.foreach_get("vector", co)
    pos = co.reshape(-1, 2)[loops] * 2 - 1
    col = np.repeat(np.asarray(colors, np.float32)[poly], 3, axis=0)
    off = _offscreen(size)
    try:
        shader = gpu.shader.from_builtin('FLAT_COLOR')
        batch = batch_for_shader(shader, 'TRIS', {"pos": pos.tolist(), "color": col.tolist()})
        with off.bind():
            fb = gpu.state.active_framebuffer_get()
            fb.clear(color=(0.0, 0.0, 0.0, 0.0))
            with gpu.matrix.push_pop():
                gpu.matrix.load_identity()
                gpu.matrix.load_projection_matrix(Matrix.Identity(4))
                batch.draw(shader)
            buf = fb.read_color(0, 0, size, size, 4, 0, 'UBYTE')
        buf.dimensions = size * size * 4
        out = np.array(buf, np.uint8).reshape(size, size, 4)
    finally:
        off.free()
    return np.ascontiguousarray(out[::-1])


def grow(mask, px=8):
    """The mask grown by px pixels (a square around each pixel)."""
    out = mask.copy()
    for _ in range(px):
        g = out.copy()
        g[1:] |= out[:-1]
        g[:-1] |= out[1:]
        g[:, 1:] |= out[:, :-1]
        g[:, :-1] |= out[:, 1:]
        out = g
    return out


def clear_outside(px, islands):
    """Transparent outside the islands (a bool mask): a bake is opaque everywhere, black
    outside the UV islands - on the device only the islands should show."""
    px[..., 3] = np.where(islands, px[..., 3], 0)
    return px


def upscale(px, f):
    """px scaled up f times, nearest: the blocks keep the PSD's runs long (small file)."""
    return px if f == 1 else np.repeat(np.repeat(px, f, axis=0), f, axis=1)
