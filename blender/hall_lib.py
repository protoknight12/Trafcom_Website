"""Building blocks for the /factory3d models (see build_hall_models.py).

Everything is written in the hall's own axes, the same as static/js/hall_models.js: X = right, Y = up, Z = toward the
front, metres, origin = centre of the footprint on the floor. V() turns that into Blender's Z-up axes; the glTF export
turns it back.
"""
import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

PARTS = []          # objects of the model being built


def V(x, y, z):
    return Vector((x, -z, y))


def _lin(c):
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


# name: (hex colour, roughness, metallic[, emission strength])
PALETTE = {
    'white': (0xe9ebec, .38, 0), 'cream': (0xe4dcc6, .42, 0), 'grey': (0x8b939b, .45, 0), 'lightgrey': (0xc3c8cc, .42, 0),
    'dark': (0x25282d, .45, 0), 'black': (0x0c0d0f, .55, 0), 'rubber': (0x141414, .9, 0), 'slate': (0x3f4c55, .45, 0),
    'steel': (0xb4b8bc, .32, 1), 'rough_steel': (0x7f8488, .55, 1), 'chrome': (0xdadcde, .12, 1), 'zinc': (0x9aa3a8, .5, .7),
    'blue': (0x173f8f, .4, 0), 'navy': (0x16233f, .4, 0), 'red': (0xb3141f, .4, 0), 'burgundy': (0x5b1420, .5, 0),
    'yellow': (0xf0ad00, .45, 0), 'orange': (0xe2520d, .4, 0), 'green': (0x4fae22, .4, 0), 'teal': (0x0f9384, .45, 0),
    'vac_green': (0x1f7a4d, .45, 0), 'wood': (0xa87f55, .75, 0), 'worktop': (0x4a4038, .5, 0), 'leather': (0x55161f, .5, 0),
    'ceramic': (0xf4f4f2, .15, 0), 'cable': (0x101010, .7, 0), 'hose': (0x1b5fb8, .5, 0),
    'glass': (0x0b1016, .06, 0), 'laserglass': (0x0c3a16, .08, 0),
    'shell': (0xe3e1d6, .45, 0), 'kjr': (0xd3ccaa, .5, 0), 'silver': (0xa9afb8, .4, .3), 'magazine': (0xe8dfae, .5, 0),
    'durma': (0x4c626d, .45, 0), 'eckert': (0x17449a, .4, 0), 'csf': (0xa9b9c2, .42, 0), 'fanuc_red': (0xb3202c, .5, 0),
    'clear': (0x8fa3b0, .08, 0),                                 # see-through door glass (alpha set in mat())
    'led': (0x25e070, .4, 0, 3.0), 'amber': (0xffa000, .4, 0, 2.0), 'redlamp': (0xff2a1a, .4, 0, .6),
}


def _canvas(w, h, rgb):
    a = np.ones((h, w, 4), dtype=np.float32)
    a[..., :3] = rgb
    return a


def _rect(a, x0, y0, x1, y1, rgb):          # y counted from the top
    a[y0:y1, x0:x1, :3] = rgb


def _image(name, a):
    img = bpy.data.images.new(name, a.shape[1], a.shape[0])
    img.pixels.foreach_set(a[::-1].ravel())
    img.pack()
    return img


def _screen_image():                        # CNC screen: coordinates on the left, program on the right, soft keys below
    rnd = np.random.default_rng(3)
    a = _canvas(256, 192, (.02, .05, .11))
    _rect(a, 0, 0, 256, 14, (.05, .22, .5))
    for i in range(4):
        y = 26 + i * 24
        _rect(a, 10, y, 22, y + 14, (.9, .9, .9))
        for k in range(6):
            _rect(a, 32 + k * 13, y, 41 + k * 13, y + 14, (.3, .9, .5))
    for i in range(14):
        y = 24 + i * 9
        _rect(a, 136, y, 136 + int(rnd.integers(35, 108)), y + 4, (.55, .75, .95) if i != 5 else (1, .8, .1))
    for k in range(8):
        _rect(a, 6 + k * 31, 168, 32 + k * 31, 186, (.12, .3, .55))
    return _image('hall_screen', a)


def _keys_image():                          # operator keyboard: rows of keys, a feed knob and the red emergency stop
    rnd = np.random.default_rng(5)
    a = _canvas(256, 160, (.07, .075, .085))
    cols = [(.62, .64, .66), (.62, .64, .66), (.3, .32, .35), (.12, .3, .6), (.75, .6, .1)]
    for r in range(6):
        for k in range(12):
            _rect(a, 8 + k * 15, 10 + r * 24, 20 + k * 15, 27 + r * 24, cols[int(rnd.integers(0, 5))])
    yy, xx = np.mgrid[0:160, 0:256]
    a[(xx - 222) ** 2 + (yy - 40) ** 2 < 26 ** 2, :3] = (.85, .65, .05)
    a[(xx - 222) ** 2 + (yy - 40) ** 2 < 17 ** 2, :3] = (.75, .04, .04)
    a[(xx - 222) ** 2 + (yy - 112) ** 2 < 20 ** 2, :3] = (.35, .36, .38)
    return _image('hall_keys', a)


def _hazard_image():
    yy, xx = np.mgrid[0:64, 0:256]
    a = _canvas(256, 64, (.03, .03, .03))
    a[((xx + yy) // 32) % 2 == 0, :3] = (.95, .66, 0)
    return _image('hall_hazard', a)


IMAGES = {'screen': (_screen_image, .25, 1.0), 'keys': (_keys_image, .6, 0), 'hazard': (_hazard_image, .5, 0)}


def mat(name):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    nt = m.node_tree
    p = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    if name in IMAGES:
        make, rough, emit = IMAGES[name]
        t = nt.nodes.new('ShaderNodeTexImage')
        t.image = bpy.data.images.get('hall_' + name) or make()
        u = nt.nodes.new('ShaderNodeUVMap')
        u.uv_map = 'UVMap'
        nt.links.new(u.outputs[0], t.inputs[0])
        nt.links.new(t.outputs[0], p.inputs['Base Color'])
        if emit:
            nt.links.new(t.outputs[0], p.inputs['Emission Color'])
            p.inputs['Emission Strength'].default_value = emit
        p.inputs['Roughness'].default_value = rough
        return m
    hexc, rough, metal, *emit = PALETTE[name]
    rgba = (_lin(hexc >> 16), _lin(hexc >> 8 & 255), _lin(hexc & 255), 1)
    p.inputs['Base Color'].default_value = rgba
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    if emit:
        p.inputs['Emission Color'].default_value = rgba
        p.inputs['Emission Strength'].default_value = emit[0]
    if name == 'clear':
        p.inputs['Alpha'].default_value = .16
        m.surface_render_method = 'BLENDED'
    m.diffuse_color = rgba
    return m


def _add(bm, material, name='part', smooth=True):
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    if not me.uv_layers:
        me.uv_layers.new(name='UVMap')
    me.materials.append(mat(material))
    if smooth:
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(40))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    PARTS.append(ob)
    return ob


def _bevel(bm, r, seg=2, angle=30):
    if r > 0:
        ed = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(angle)]
        bmesh.ops.bevel(bm, geom=ed, offset=r, offset_type='OFFSET', segments=seg, profile=.5, affect='EDGES', clamp_overlap=True)


def rot(rx=0, ry=0, rz=0):                  # degrees about the hall axes
    a = math.radians
    return Matrix.Rotation(a(ry), 4, 'Z') @ Matrix.Rotation(a(rx), 4, 'X') @ Matrix.Rotation(-a(rz), 4, 'Y')


def box(w, h, d, x, y, z, m, r=.012, seg=2, rx=0, ry=0, rz=0):
    """Rounded box: centre x / z, BOTTOM y; rx, ry, rz = degrees about its own centre."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Diagonal((w, d, h, 1)))
    _bevel(bm, min(r, w * .3, h * .3, d * .3), seg)
    ob = _add(bm, m)
    ob.matrix_world = Matrix.Translation(V(x, y + h / 2, z)) @ rot(rx, ry, rz)
    return ob


def cyl(r, length, x, y, z, m, axis='y', n=28, bev=.006, r2=None):
    """Cylinder / cone, x y z = its CENTRE."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=n, radius1=r, radius2=r if r2 is None else r2, depth=length)
    _bevel(bm, min(bev, length * .3, r * .3), 1, 60)
    ob = _add(bm, m)
    turn = {'y': Matrix(), 'z': Matrix.Rotation(math.pi / 2, 4, 'X'), 'x': Matrix.Rotation(math.pi / 2, 4, 'Y')}[axis]
    ob.matrix_world = Matrix.Translation(V(x, y, z)) @ turn
    return ob


def _extrude(pts, vec, m, r, seg):
    bm = bmesh.new()
    f = bm.faces.new([bm.verts.new(p) for p in pts])
    ex = bmesh.ops.extrude_face_region(bm, geom=[f])
    bmesh.ops.translate(bm, vec=vec, verts=[g for g in ex['geom'] if isinstance(g, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    _bevel(bm, r, seg)
    return _add(bm, m)


def prism(profile, x0, x1, m, r=.015, seg=2):
    """Side profile [(z, y), ...] stretched along X from x0 to x1: sloped cabinets, press-brake frames."""
    return _extrude([V(x0, y, z) for z, y in profile], V(x1 - x0, 0, 0), m, r, seg)


def slab(outline, y0, y1, m, r=.015, seg=2):
    """Plan outline [(x, z), ...] lifted from y0 to y1: rounded cabins."""
    return _extrude([V(x, y0, z) for x, z in outline], V(0, y1 - y0, 0), m, r, seg)


def plate(outline, z0, z1, m, r=.01, seg=2):
    """Front outline [(x, y), ...] with thickness z0..z1."""
    return _extrude([V(x, y, z0) for x, y in outline], V(0, 0, z1 - z0), m, r, seg)


def _from_curve(cu, m, matrix=None):
    tmp = bpy.data.objects.new('tmp', cu)
    bpy.context.scene.collection.objects.link(tmp)
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(tmp)
    bpy.data.curves.remove(cu)
    bm = bmesh.new()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)
    while bm.loops.layers.uv:
        bm.loops.layers.uv.remove(bm.loops.layers.uv[0])
    for f in bm.faces:
        f.material_index = 0
    ob = _add(bm, m)
    if matrix:
        ob.matrix_world = matrix
    return ob


def tube(points, r, m, n=8, smooth=True):
    """Pipe / cable / arm through the points."""
    cu = bpy.data.curves.new('tube', 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth, cu.bevel_resolution, cu.resolution_u, cu.use_fill_caps = r, max(1, n // 4), 5, True
    sp = cu.splines.new('NURBS' if smooth and len(points) > 2 else 'POLY')
    sp.points.add(len(points) - 1)
    for p, q in zip(sp.points, points):
        p.co = (*V(*q), 1)
    if sp.type == 'NURBS':
        sp.use_endpoint_u, sp.order_u = True, 3
    return _from_curve(cu, m)


def text(s, size, x, y, z, m, ry=0, rx=0):
    """Lettering on a surface: centre x y z, facing the front (ry=90: facing +X)."""
    cu = bpy.data.curves.new('text', 'FONT')
    cu.body, cu.size, cu.align_x, cu.align_y, cu.resolution_u, cu.extrude, cu.offset = s, size, 'CENTER', 'CENTER', 2, .001, size * .018
    return _from_curve(cu, m, Matrix.Translation(V(x, y, z)) @ rot(rx, ry, 0) @ Matrix.Rotation(math.pi / 2, 4, 'X'))


def quad(w, h, x, y, z, m, rx=0, ry=0):
    """Textured rectangle facing the front: centre x y z; rx leans it back (top edge away from the front)."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new('UVMap')
    f = bm.faces.new([bm.verts.new(p) for p in ((-w / 2, 0, -h / 2), (w / 2, 0, -h / 2), (w / 2, 0, h / 2), (-w / 2, 0, h / 2))])
    for l, c in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
        l[uv].uv = c
    ob = _add(bm, m, smooth=False)
    ob.matrix_world = Matrix.Translation(V(x, y, z)) @ rot(-rx, ry, 0)
    return ob


def group(before, matrix):                  # turn / move everything added since len(PARTS) == before
    for ob in PARTS[before:]:
        ob.matrix_world = matrix @ ob.matrix_world


def at(x, y, z, **turn):
    return Matrix.Translation(V(x, y, z)) @ rot(**turn)


# ---------- repeated details ----------
def grille(w, h, x, y, z, n=8, m='dark', axis='z'):
    """Ventilation grille on a front (axis z) or side (axis x) face; y = bottom."""
    side = axis == 'x'
    box(.008 if side else w, h, w if side else .008, x, y, z, 'black', 0)
    for i in range(n):
        box(.016 if side else w, h / n * .42, w if side else .016, x, y + h * (i + .3) / n, z, m, 0, rx=0 if side else 25)


def handle(x, y, z, length=.3, m='steel', vertical=True):
    cyl(.012, length, x, y, z + .05, m, 'y' if vertical else 'x', 12, .003)
    for s in (-.42, .42):
        cyl(.009, .05, x + (0 if vertical else s * length), y + (s * length if vertical else 0), z + .025, m, 'z', 8, 0)


def console(w, h, x, y, z, body='dark', tilt=8, ry=0, thick=.12):
    """Operator panel: screen above, keyboard below; x y z = centre of its front face."""
    n = len(PARTS)
    box(w, h, thick, 0, -h / 2, -thick / 2 - .004, body, .02, 3)
    quad(w * .82, h * .42, 0, h * .22, .002, 'screen')
    quad(w * .84, h * .38, 0, -h * .24, .002, 'keys')
    group(n, at(x, y, z, rx=-tilt, ry=ry))


def beacon(x, y, z, h=.32):                 # signal tower
    cyl(.012, h * .45, x, y + h * .22, z, 'steel', n=10)
    for i, c in enumerate(('led', 'amber', 'redlamp')):
        cyl(.03, h * .17, x, y + h * (.53 + i * .18), z, c, n=16, bev=.003)


def feet(w, d, h=.07, m='rubber', n=2):
    for i in range(n):
        for s in (-1, 1):
            cyl(.05, h, -w / 2 + .15 + i * (w - .3) / (n - 1), h / 2, s * (d / 2 - .15), m, n=14)


def seam(h, x, y, z, axis='z', t=.007):     # dark joint between two cover panels
    box(t if axis == 'z' else .006, h, .006 if axis == 'z' else t, x, y, z, 'black', 0)


# ---------- finishing one model ----------
def finish(name, dim):
    """Join all parts into one mesh `name`, its nominal size (w, d, h) kept in the custom property `dim`."""
    bpy.ops.object.select_all(action='DESELECT')
    for ob in PARTS:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = PARTS[0]
    bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    PARTS.clear()
    ob.name = ob.data.name = name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    wn = ob.modifiers.new('wn', 'WEIGHTED_NORMAL')
    wn.keep_sharp = True
    bpy.ops.object.modifier_apply(modifier=wn.name)
    ob['dim'] = [float(v) for v in dim]
    return ob
