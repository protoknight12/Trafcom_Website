"""The office (Офис на Трафком ООД) as a Blender scene, from the same static/hall3d/office/site.json the pages and the expected production use:
walls, tiled roofs, chimneys, windows, the solar modules on their places, the sloping plot with its boundary, the two neighbouring houses.

    blender -P blender/build_office.py                      opens it for a look (or run build() in an open Blender: it makes its own scene)
    blender -b --factory-startup -P blender/build_office.py -- export     writes static/hall3d/office/office.glb for /factory3d

The file holds the houses only: the ground is terrain.glb, and the page draws the modules itself, because it colours each by its string.

Blender is Z-up: site (x, y, z) -> (x, -z, y)."""
import math
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import solar_site

NAME = 'Офис на Трафком ООД'
ROOF = 0.18                              # thickness of the roof
TILES = 1.0, 1.44                        # metres covered by the 4 x 4 tiles of the picture


def material(name, color, rough=0.8, metal=0.0, tiles=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*color, 1)
    nt = mat.node_tree
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value, b.inputs['Roughness'].default_value, b.inputs['Metallic'].default_value = (*color, 1), rough, metal
    if tiles:
        tex = nt.nodes.new('ShaderNodeTexImage')
        tex.image = tile_image(name, color)
        nt.links.new(tex.outputs['Color'], b.inputs['Base Color'])
    return mat


def tile_image(name, color, n=4, px=64):
    """n x n roof tiles, each a little different, darker at the joints and under the row above; drawn here, so nothing is downloaded."""
    rng = np.random.default_rng(1)
    v, u = np.mgrid[0:n * px, 0:n * px] / px
    shade = rng.uniform(0.75, 1.15, (n, n))[v.astype(int), u.astype(int)]
    shade = shade * (0.72 + 0.28 * np.sin(np.pi * (u % 1))) * np.where(v % 1 > 0.9, 0.45, 1)
    rgba = np.ones((n * px, n * px, 4), np.float32)
    rgba[..., :3] = np.clip(shade[..., None] * np.array(color), 0, 1) ** (1 / 2.2)
    img = bpy.data.images.new(name, n * px, n * px)
    img.pixels.foreach_set(rgba.ravel())
    img.pack()
    return img


def mesh(col, name, verts, faces, mats, idx=None, uv=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x, -z, y) for x, y, z in verts], [], faces)
    for m in mats:
        me.materials.append(m)
    if idx:
        me.polygons.foreach_set('material_index', idx)
    if uv:
        layer = me.uv_layers.new(name='UVMap')
        for loop in me.loops:
            layer.data[loop.index].uv = uv[loop.vertex_index]
    me.update()
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    return ob


def prism(col, name, top, bottom, side, cap):
    """A body between two rings of points (x, y, z) of the same length."""
    n = len(top)
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))] + [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)]
    return mesh(col, name, top + bottom, faces, [cap, side], [0, 0] + [1] * n)


def build():
    site = solar_site.Site(os.path.join(HERE, 'static', 'hall3d', 'office', 'site.json'))
    d, (g0, gx, gz) = site.data, site.data['ground']
    ground = lambda x, z: g0 + gx * x + gz * z
    old = bpy.data.scenes.get(NAME)
    if old:                              # built before: replace only our own scene
        for o in list(old.collection.all_objects):
            bpy.data.objects.remove(o)
    sc = old or bpy.data.scenes.new(NAME)
    root = sc.collection

    def group(name):
        for c in list(root.children):
            if c.name.split('.')[0] == name:
                bpy.data.collections.remove(c)
        c = bpy.data.collections.new(name)
        root.children.link(c)
        return c

    tile = material('Керемиди', (0.42, 0.17, 0.09), tiles=True)
    old_tile = material('Керемиди, горна сграда', (0.36, 0.25, 0.19), tiles=True)
    plaster, trim = material('Мазилка', (0.72, 0.55, 0.33)), material('Дърво', (0.12, 0.06, 0.03))
    glass, wood = material('Стъкло', (0.03, 0.05, 0.07), 0.08), material('Врата', (0.45, 0.17, 0.05))
    brick, grass = material('Комин', (0.38, 0.16, 0.1)), material('Терен', (0.13, 0.17, 0.07), 1)
    cells, frame = material('Соларен модул', (0.012, 0.018, 0.045), 0.12, 0.3), material('Рамка', (0.65, 0.67, 0.7), 0.35, 0.9)
    grey, line = material('Съседна къща', (0.5, 0.47, 0.42)), material('Граница', (1, 0.55, 0))

    # ground: the sloping plot, wider than the boundary
    xs, zs = range(-14, 63, 7), range(-18, 53, 7)
    v = [(x, ground(x, z), z) for x in xs for z in zs]
    n = len(zs)
    mesh(group('Терен'), 'Терен', v, [(i * n + j, i * n + j + 1, (i + 1) * n + j + 1, (i + 1) * n + j) for i in range(len(xs) - 1) for j in range(n - 1)], [grass])
    c = d['contour']
    cu = bpy.data.curves.new('Очертан контур', 'CURVE')
    cu.dimensions, cu.bevel_depth = '3D', 0.12
    sp = cu.splines.new('POLY')
    sp.points.add(len(c) - 1)
    for p, (x, z) in zip(sp.points, c):
        p.co = (x, -z, ground(x, z) + 0.15, 1)
    sp.use_cyclic_u = True
    cu.materials.append(line)
    root.children[-1].objects.link(bpy.data.objects.new('Очертан контур', cu))

    # houses
    walls, roofs = group('Стени'), group('Покриви')
    red, white = material('Мазилка, червена', (0.36, 0.045, 0.035)), material('Бяла мазилка', (0.8, 0.8, 0.78))
    steel = material('Стомана', (0.32, 0.34, 0.36), 0.5, 0.8)

    def box(col, name, x0, x1, y0, y1, z0, z1, mat):
        ring = lambda y: [(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)]
        return prism(col, name, ring(y1), ring(y0), mat, mat)

    def below(x, z):                     # top of what a frame stands on
        return max([site.height(q['id'], x, z) for q in d['roofs'] if not q.get('rack') and solar_site.inside(q['poly'], np.array(x), np.array(z))], default=ground(x, z))

    for r, nrm in zip(d['roofs'], site.normals):
        px, pz = [p[0] for p in r['poly']], [p[1] for p in r['poly']]
        if r.get('rack'):                # modules on a metal frame: posts and two rails; the modules are drawn below
            zs, ends = np.linspace(min(pz) + 0.1, max(pz) - 0.1, 5), (min(px) + 0.15, max(px) - 0.15)
            for k, x in enumerate(ends):
                for q, z in enumerate(zs):
                    box(roofs, f"{r['name']} крак {k}{q}", x - 0.025, x + 0.025, below(x, z), site.height(r['id'], x, z), z - 0.025, z + 0.025, steel)
                y = site.height(r['id'], x, zs[0])
                box(roofs, f"{r['name']} релса {k}", x - 0.03, x + 0.03, y, y + 0.06, zs[0], zs[-1], steel)
            continue
        top = [tuple(p) for p in site.corners[r['id']]]
        if r.get('open'):                # a canopy: two posts under its low edge instead of walls
            for k, z in enumerate((min(pz) + 0.15, max(pz) - 0.15)):
                x = min(px) + 0.3
                box(walls, f"{r['name']} колона {k}", x - 0.1, x + 0.1, ground(x, z) - 0.5, site.height(r['id'], x, z) - ROOF, z - 0.1, z + 0.1, trim)
        else:
            side = {'dormer': white, 'dormer_n': trim}.get(r['id'], plaster)
            prism(walls, 'Стени ' + r['name'], [(x, y - ROOF, z) for x, y, z in top], [(x, ground(x, z) - 0.5, z) for x, y, z in top], side, side)
        a = math.radians(r['down'] - site.az)
        dx, dz = math.cos(a), math.sin(a)
        ob = prism(roofs, 'Покрив ' + r['name'], top, [(x, y - ROOF, z) for x, y, z in top], trim, old_tile if r['id'].startswith(('upper', 'north', 'dormer', 'wing')) else tile)
        layer, k = ob.data.uv_layers.new(name='UVMap'), math.cos(math.radians(r['tilt']))
        for lp in ob.data.loops:
            q = ob.data.vertices[lp.vertex_index].co
            layer.data[lp.index].uv = ((-q.x * dz - q.y * dx) / TILES[0], (q.x * dx - q.y * dz) / k / TILES[1])
    for i, ((x, z, foot, head), c) in enumerate(zip(site.chimneys, d['chimneys']), 1):
        box(roofs, f'Комин {i}', x - 0.28, x + 0.28, foot - 0.6, head, z - 0.28, z + 0.28, white if 'white' in c else brick)
        if 'white' in c:
            box(roofs, f'Комин {i} шапка', x - 0.33, x + 0.33, head + 0.12, head + 0.18, z - 0.33, z + 0.33, trim)
    x, z, foot, head = site.chimneys[-2]                                                      # the steel pole on the chimney behind field B3
    box(roofs, 'Тръба при комина', x - 0.35, x - 0.29, foot - 0.2, head + 3, z - 0.35, z - 0.29, steel)
    box(roofs, 'Климатик', 26.25, 26.6, 11.45, 12.15, 18.95, 19.85, white)
    box(roofs, 'Червена обшивка', 25.62, 25.7, 11.0, 11.5, 14.0, 15.7, red)

    # lattice mast with its platform and two dishes
    mast = group('Мачта')
    x, z, head = d['mast']
    foot, s, floor = below(x, z), 0.2, head - 1.0
    for sx in (-s, s):
        for sz in (-s, s):
            box(mast, 'Мачта пояс', x + sx - 0.03, x + sx + 0.03, foot, floor, z + sz - 0.03, z + sz + 0.03, steel)
    levels = np.arange(foot + 0.2, floor, 0.5)
    for q, y in enumerate(levels):       # rungs and zigzag diagonals on the four sides
        k = -1 if q % 2 else 1
        for side in (-s, s):
            for a, b in (((x - s * k, y, z + side), (x + s * k, y + 0.5, z + side)), ((x + side, y, z - s * k), (x + side, y + 0.5, z + s * k))):
                w = 0.015
                prism(mast, 'Мачта раскос', [(b[0] - w, b[1], b[2] - w), (b[0] - w, b[1], b[2] + w), (b[0] + w, b[1], b[2] + w), (b[0] + w, b[1], b[2] - w)],
                      [(a[0] - w, a[1], a[2] - w), (a[0] - w, a[1], a[2] + w), (a[0] + w, a[1], a[2] + w), (a[0] + w, a[1], a[2] - w)], steel, steel)
    box(mast, 'Мачта площадка', x - 0.6, x + 0.6, floor, floor + 0.05, z - 0.6, z + 0.6, steel)
    for sx in (-0.6, 0.6):
        for sz in (-0.6, 0.6):
            box(mast, 'Мачта парапет', x + sx - 0.02, x + sx + 0.02, floor, head, z + sz - 0.02, z + sz + 0.02, steel)
        box(mast, 'Мачта парапет', x + sx - 0.02, x + sx + 0.02, head - 0.04, head, z - 0.6, z + 0.6, steel)
        box(mast, 'Мачта парапет', x - 0.6, x + 0.6, head - 0.04, head, z + sx - 0.02, z + sx + 0.02, steel)
    for y, rad in ((head - 3.5, 0.6), (head - 5.5, 0.45)):
        t = [2 * math.pi * q / 20 for q in range(20)]
        prism(mast, 'Мачта антена', [(x + rad * math.cos(q), y + rad * math.sin(q), z - 0.65) for q in t], [(x + rad * math.cos(q), y + rad * math.sin(q), z - 0.45) for q in t], white, white)

    # fronts, from Street View and the owner's photos
    front = group('Фасади')
    for name, x, z0, z1, y0, y1, mat in (
            ('Гаражна врата', 1.0, 1.9, 4.6, -0.1, 2.4, wood), ('Прозорец пристройка', 1.0, 2.4, 4.1, 3.4, 4.7, glass),
            ('Прозорец улица 1', 2.3, 7.0, 9.0, 4.6, 6.1, glass), ('Прозорец улица 2', 2.3, 12.6, 14.6, 4.6, 6.1, glass),
            ('Врата под навеса', 19.0, 16.9, 20.0, 2.0, 5.0, trim), ('Прозорец горна 1', 19.0, 16.75, 17.85, 6.6, 7.8, glass),
            ('Прозорец горна 2', 19.0, 18.1, 19.5, 6.6, 7.8, glass), ('Прозорец издигнат етаж 1', 22.6, 15.9, 17.6, 10.08, 10.38, glass), ('Прозорец издигнат етаж 2', 22.6, 18.4, 20.1, 10.08, 10.38, glass),
            ('Прозорец капандура 1', 26.2, 10.6, 11.25, 11.75, 12.1, glass), ('Прозорец капандура 2', 26.2, 11.65, 12.3, 11.75, 12.1, glass),
            ('Врата тераса', 21.0, 21.0, 23.6, 5.4, 7.5, glass), ('Прозорец крило горе', 21.0, 27.0, 27.6, 7.3, 8.3, glass),
            ('Прозорец крило долу', 21.0, 26.6, 28.6, 5.0, 6.3, glass)):
        box(front, name, x - 0.06, x + 0.05, y0, y1, z0, z1, mat)
    box(front, 'Тераса под', 19.0, 21.0, 5.15, 5.35, 20.5, 24.4, white)
    ring = lambda y: [(28.5, y(28.5, 25.2), 25.2), (28.5, y(28.5, 30.0), 30.0), (32.5, y(32.5, 30.0), 30.0), (32.5, y(32.5, 25.2), 25.2)]
    prism(front, 'Горна тераса', ring(lambda x, z: 8.8), ring(lambda x, z: ground(x, z) - 0.5), plaster, plaster)
    box(front, 'Балкон под', 5.0, 12.0, 3.6, 3.8, 16.6, 17.8, white)
    for name, x0, x1, y, z0, z1 in (('Тераса', 19.0, 19.06, 5.35, 20.5, 24.4), ('Тераса край', 19.0, 21.0, 5.35, 24.34, 24.4),
                                    ('Горна тераса', 32.44, 32.5, 8.8, 25.2, 30.0), ('Горна тераса край', 28.5, 32.5, 8.8, 29.94, 30.0),
                                    ('Балкон', 5.0, 12.0, 3.8, 17.74, 17.8), ('Балкон край', 5.0, 5.06, 3.8, 16.6, 17.8)):
        for k in (0.45, 0.95):
            box(front, f'{name} парапет', x0, x1, y + k - 0.05, y + k + 0.05, z0, z1, trim)
    box(front, 'Балконска врата', 6.0, 10.0, 3.9, 6.0, 16.58, 16.66, glass)
    box(front, 'Остъклена веранда', 12.4, 18.6, 4.4, 6.5, 16.58, 16.66, glass)

    # modules: one mesh, one object each, named by field
    panels = group('Соларни панели')
    m, bodies = d['module'], {}
    for p in site.modules:
        r, nrm = d['roofs'][p['roof']], site.normals[p['roof']]
        if p['roof'] not in bodies:
            a, t = math.radians(r['down'] - site.az), math.radians(r['tilt'])
            u = (math.cos(a) * math.cos(t), -math.sin(t), math.sin(a) * math.cos(t))          # down the slope
            w = (-math.sin(a), 0, math.cos(a))
            at = lambda i, j, k: tuple(u[q] * i + w[q] * j + nrm[q] * k for q in range(3))
            verts, faces, idx = [], [], []

            def slab(i0, i1, j0, j1, k0, k1, mat):
                b = len(verts)
                verts.extend(at(i, j, k) for k in (k0, k1) for i, j in ((i0, j0), (i1, j0), (i1, j1), (i0, j1)))
                faces.extend(tuple(b + q for q in f) for f in ((0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)))
                idx.extend([mat] * 6)
            slab(-m['l'] / 2, m['l'] / 2, -m['w'] / 2, m['w'] / 2, -0.04, 0, 1)
            for i in range(10):                                                               # 10 x 6 cells
                for j in range(6):
                    ci, cj = (m['l'] - 0.08) / 10, (m['w'] - 0.08) / 6
                    slab(-m['l'] / 2 + 0.045 + i * ci, -m['l'] / 2 + 0.035 + (i + 1) * ci, -m['w'] / 2 + 0.045 + j * cj, -m['w'] / 2 + 0.035 + (j + 1) * cj, 0, 0.015, 0)
            ob = mesh(panels, p['key'], verts, faces, [cells, frame], idx)
            bodies[p['roof']] = ob.data
        else:
            ob = bpy.data.objects.new(p['key'], bodies[p['roof']])
            panels.objects.link(ob)
        ob.name = p['key']
        x, y, z = p['c']
        ob.location = (x, -z, y)

    near = group('Съседни къщи')
    for i, h in enumerate(d['neighbours'], 1):
        ring = [(x, h['eave'], z) for x, z in h['poly']]
        prism(near, f'Съсед {i}', ring, [(x, ground(x, z) - 0.5, z) for x, z in h['poly']], grey, grey)
        ax, az, ay = h['apex']
        mesh(near, f'Съсед {i} покрив', ring + [(ax, ay, az)], [(k, (k + 1) % 4, 4) for k in range(4)], [tile])

    for ob in [o for c in root.children for o in c.objects if o.type == 'MESH']:              # outward normals whatever the order of the corners
        if ob.data.users == 1 or ob.data.name == ob.name:
            import bmesh
            bm = bmesh.new()
            bm.from_mesh(ob.data)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(ob.data)
            bm.free()

    sun = bpy.data.objects.new('Слънце 22 юни, обяд', bpy.data.lights.new('Слънце 22 юни, обяд', 'SUN'))
    root.objects.link(sun)
    sun.data.energy, sun.data.angle = 3.5, 0.01
    from mathutils import Vector
    sv = solar_site.solar.sun_vector(200, 58, site.az)
    sun.rotation_euler = Vector((sv[0], -sv[2], sv[1])).to_track_quat('Z', 'Y').to_euler()
    sun.location = (20, -13, 40)
    cam = bpy.data.objects.new('Камера', bpy.data.cameras.new('Камера'))
    root.objects.link(cam)
    cam.location = (-14, -50, 34)
    cam.rotation_euler = (Vector((21, -13, 6)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = 38
    sc.camera = cam
    world = bpy.data.worlds.new('Небе офис')
    world.use_nodes = True
    bg = next(q for q in world.node_tree.nodes if q.type == 'BACKGROUND')
    bg.inputs['Color'].default_value, bg.inputs['Strength'].default_value = (0.55, 0.7, 0.9, 1), 0.7
    sc.world = world
    return sc


def export(sc):
    for name in ('Терен', 'Соларни панели'):
        for o in list(sc.collection.children[name].objects):
            bpy.data.objects.remove(o)
    bpy.ops.export_scene.gltf(filepath=os.path.join(HERE, 'static', 'hall3d', 'office', 'office.glb'), export_format='GLB', use_active_scene=True,
                              export_yup=True, export_image_format='JPEG', export_draco_mesh_compression_enable=True)


if __name__ == '__main__':
    bpy.context.window.scene = build()
    if 'export' in sys.argv:
        export(bpy.context.scene)
