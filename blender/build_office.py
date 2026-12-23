"""The office (Офис на Трафком ООД) as a Blender scene, from the same static/hall3d/office/site.json the pages and the expected production use:
walls, tiled roofs, chimneys, windows, the solar modules on their places, the sloping plot with its boundary, the back yard with its retaining
wall, the neighbouring houses and the trees in the hospital's yard across the street.

    blender -P blender/build_office.py                      opens it for a look (or run build() in an open Blender: it makes its own scene)
    blender -b --factory-startup -P blender/build_office.py -- export     writes static/hall3d/office/office.glb for /factory3d

The file holds the houses only: the ground is terrain.glb, and the page draws the modules itself, because it colours each by its string.

The pictures in blender/textures are made from CC0 textures and tree models of Poly Haven (reduced and tinted to the colours in the owner's photos).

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
PICTURES = os.path.join(HERE, 'blender', 'textures')
METRES = {'roof': 3.6, 'roof_old': 3.6, 'concrete': 2.7, 'iron': 1.8, 'stone': 1.6, 'asphalt': 3.0, 'grass': 2.5}          # one picture covers; others 2 m
NORMALS = {'roof_old': 'roof', 'white': 'plaster'}


def material(name, color, rough=0.8, metal=0.0, pic=None):
    """`pic` = a picture of blender/textures with its normal map; `color` is then only for the solid view."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*color, 1)
    nt = mat.node_tree
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value, b.inputs['Roughness'].default_value, b.inputs['Metallic'].default_value = (*color, 1), rough, metal
    if pic:
        mat['metres'] = METRES.get(pic, 2.0)
        nt.links.new(picture(nt, pic + '.jpg').outputs['Color'], b.inputs['Base Color'])
        bump, normal = nt.nodes.new('ShaderNodeNormalMap'), picture(nt, NORMALS.get(pic, pic) + '_n.jpg')
        normal.image.colorspace_settings.is_data = True
        nt.links.new(normal.outputs['Color'], bump.inputs['Color'])
        nt.links.new(bump.outputs['Normal'], b.inputs['Normal'])
    return mat


def picture(nt, file):
    tex = nt.nodes.new('ShaderNodeTexImage')
    tex.image = bpy.data.images.load(os.path.join(PICTURES, file), check_existing=True)
    return tex


def tree_material(kind):
    mat = bpy.data.materials.new('Дърво ' + kind)
    mat.use_nodes = True
    nt = mat.node_tree
    b, tex, cut = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), picture(nt, f'tree_{kind}.png'), nt.nodes.new('ShaderNodeMath')
    cut.operation = 'ROUND'                                                  # glTF: alpha mask
    b.inputs['Roughness'].default_value = 1
    nt.links.new(tex.outputs['Color'], b.inputs['Base Color'])
    nt.links.new(tex.outputs['Alpha'], cut.inputs[0])
    nt.links.new(cut.outputs[0], b.inputs['Alpha'])
    return mat


def unwrap(me):
    """Pictures in real size on every face: along the horizontal and up the slope (or the wall)."""
    layer = me.uv_layers.new(name='UVMap')
    for f in me.polygons:
        size, n = me.materials[f.material_index].get('metres', 2.0) if me.materials else 2.0, f.normal
        k = math.hypot(n.x, n.y)
        u, v = ((-n.y / k, n.x / k, 0), (-n.x * n.z / k, -n.y * n.z / k, k)) if k > 1e-3 else ((1, 0, 0), (0, 1, 0))
        for i in f.loop_indices:
            p = me.vertices[me.loops[i].vertex_index].co
            layer.data[i].uv = (sum(a * b for a, b in zip(u, p)) / size, sum(a * b for a, b in zip(v, p)) / size)


def mesh(col, name, verts, faces, mats, idx=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x, -z, y) for x, y, z in verts], [], faces)
    for m in mats:
        me.materials.append(m)
    if idx:
        me.polygons.foreach_set('material_index', idx)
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

    tile, old_tile = material('Керемиди', (0.42, 0.17, 0.09), pic='roof'), material('Керемиди, горна сграда', (0.25, 0.15, 0.1), pic='roof_old')
    plaster, trim = material('Мазилка', (0.72, 0.55, 0.33), 0.95, pic='plaster'), material('Дърво', (0.12, 0.06, 0.03), pic='planks')
    glass, wood = material('Стъкло', (0.03, 0.05, 0.07), 0.08), material('Врата', (0.45, 0.17, 0.05), 0.6)
    stone, grass = material('Каменен комин', (0.45, 0.36, 0.27), pic='stone'), material('Терен', (0.13, 0.17, 0.07), 1, pic='grass')
    cells, frame = material('Соларен модул', (0.012, 0.018, 0.045), 0.12, 0.3), material('Рамка', (0.65, 0.67, 0.7), 0.35, 0.9)
    line = material('Граница', (1, 0.55, 0))
    concrete, iron = material('Бетон', (0.42, 0.4, 0.35), 0.95, pic='concrete'), material('Ламарина', (0.3, 0.29, 0.26), 0.6, 0.2, pic='iron')
    asphalt, paving, pavers = material('Асфалт', (0.16, 0.15, 0.15), 1, pic='asphalt'), material('Плочки', (0.38, 0.35, 0.3), 1, pic='paving'), material('Тревни решетки', (0.3, 0.3, 0.2), 1, pic='pavers')

    # ground: the sloping plot, wider than the boundary
    xs, zs = range(-14, 63, 7), range(-18, 53, 7)
    v = [(x, ground(x, z), z) for x in xs for z in zs]
    n = len(zs)
    mesh(group('Терен'), 'Терен', v, [(i * n + j, i * n + j + 1, (i + 1) * n + j + 1, (i + 1) * n + j) for i in range(len(xs) - 1) for j in range(n - 1)], [grass])
    c = d['contour']
    cu = bpy.data.curves.new('Очертан контур', 'CURVE')
    cu.dimensions, cu.bevel_depth = '3D', 0.04
    sp = cu.splines.new('POLY')
    sp.points.add(len(c) - 1)
    for p, (x, z) in zip(sp.points, c):
        p.co = (x, -z, ground(x, z) + 0.15, 1)
    sp.use_cyclic_u = True
    cu.materials.append(line)
    root.children[-1].objects.link(bpy.data.objects.new('Очертан контур', cu))

    # houses
    walls, roofs = group('Стени'), group('Покриви')
    red, white = material('Мазилка, червена', (0.36, 0.045, 0.035)), material('Бяла мазилка', (0.8, 0.8, 0.78), 0.95, pic='white')
    steel = material('Стомана', (0.32, 0.34, 0.36), 0.5, 0.8)

    def box(col, name, x0, x1, y0, y1, z0, z1, mat):
        ring = lambda y: [(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)]
        return prism(col, name, ring(y1), ring(y0), mat, mat)

    def beam(col, name, a, b, w, mat, h=None):
        """A bar from a to b (x, y, z), w wide and h high."""
        h, k = h or w, math.hypot(b[0] - a[0], b[2] - a[2])
        ox, oz, up = ((b[2] - a[2]) / k * w / 2, -(b[0] - a[0]) / k * w / 2, h / 2) if k > 1e-6 else (w / 2, w / 2, 0)
        ring = lambda p, y: [(p[0] - ox, p[1] + y, p[2] - oz), (p[0] + ox, p[1] + y, p[2] + oz)]
        return prism(col, name, ring(a, up) + ring(b, up)[::-1], ring(a, -up) + ring(b, -up)[::-1], mat, mat)

    def wall(col, name, line, low, high, thick, mat, cap=None):
        """A wall along the points (x, z), from `low` to `high` metres above the sloping ground; thick towards +X / +Z."""
        for q, ((x0, z0), (x1, z1)) in enumerate(zip(line, line[1:])):
            k = math.hypot(x1 - x0, z1 - z0)
            ox, oz = abs(z1 - z0) / k * thick, abs(x1 - x0) / k * thick * (-1 if (x1 - x0) * (z1 - z0) > 0 else 1)
            ring = lambda h, e=0.0: [(x + ex * (1 + e) - ox * e, ground(x, z) + h, z + ez * (1 + e) - oz * e) for x, z, ex, ez in ((x0, z0, 0, 0), (x1, z1, 0, 0), (x1, z1, ox, oz), (x0, z0, ox, oz))]
            prism(col, f'{name} {q}', ring(high), ring(low), mat, mat)
            if cap:
                prism(col, f'{name} шапка {q}', ring(high + 0.09), ring(high), cap, cap)

    def paved(col, name, poly, lift, mat):   # a thin covering that follows the slope
        prism(col, name, [(x, ground(x, z) + lift, z) for x, z in poly], [(x, ground(x, z) - 0.1, z) for x, z in poly], mat, mat)

    def railing(col, name, a, b, y, mat, rails=(0.35, 0.65, 0.95), step=1.5):
        n = max(1, round(math.dist(a, b) / step))
        at = [(a[0] + (b[0] - a[0]) * q / n, a[1] + (b[1] - a[1]) * q / n) for q in range(n + 1)]
        for q, (x, z) in enumerate(at):
            box(col, f'{name} стълбче {q}', x - 0.035, x + 0.035, y(x, z), y(x, z) + rails[-1], z - 0.035, z + 0.035, mat)
        for h in rails:
            beam(col, f'{name} {h}', (a[0], y(*a) + h, a[1]), (b[0], y(*b) + h, b[1]), 0.05, mat, 0.08)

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
        prism(roofs, 'Покрив ' + r['name'], top, [(x, y - ROOF, z) for x, y, z in top], trim, old_tile if r['id'].startswith(('upper', 'north', 'dormer', 'wing')) else tile)
    edges = {}                               # ridge and hip tiles: where two roofs meet and both fall away
    for r in d['roofs']:
        if not r.get('rack'):
            c = site.corners[r['id']]
            for a, b in zip(c, c[1:] + c[:1]):
                key = tuple(sorted((tuple(round(q * 5) for q in a), tuple(round(q * 5) for q in b))))
                edges.setdefault(key, []).append((a, b, sum(q[1] for q in c) / len(c), r['id']))
    for q, meet in enumerate(e for e in edges.values() if len(e) == 2):
        a, b, _, rid = meet[0]
        if max(e[2] for e in meet) < (a[1] + b[1]) / 2 + 0.05:
            beam(roofs, f'Капак {q}', (a[0], a[1] + 0.03, a[2]), (b[0], b[1] + 0.03, b[2]), 0.24, old_tile if rid.startswith(('upper', 'north', 'dormer', 'wing')) else tile, 0.12)
    for i, ((x, z, foot, head), c) in enumerate(zip(site.chimneys, d['chimneys']), 1):
        box(roofs, f'Комин {i}', x - 0.28, x + 0.28, foot - 0.6, head, z - 0.28, z + 0.28, white if 'white' in c else stone)
        if 'white' not in c:
            box(roofs, f'Комин {i} плоча', x - 0.35, x + 0.35, head, head + 0.07, z - 0.35, z + 0.35, concrete)
            box(roofs, f'Комин {i} керемида', x - 0.2, x + 0.2, head + 0.07, head + 0.17, z - 0.25, z + 0.25, tile)
        else:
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

    for a, b in ((28.2, 25.5), (37.0, 14.0), (37.2, 24.0)):                                    # guy wires
        beam(mast, 'Мачта обтяжка', (x, head - 2, z), (a, below(a, b), b), 0.015, steel)

    # fronts, from Street View and the owner's photos
    front, frames = group('Фасади'), material('Дограма', (0.85, 0.85, 0.83), 0.5)
    for name, x, z0, z1, y0, y1, mat in (
            ('Гаражна врата', 1.0, 1.9, 4.6, -0.1, 2.4, wood), ('Прозорец пристройка', 1.0, 2.4, 4.1, 3.4, 4.7, glass),
            ('Прозорец улица 1', 2.3, 7.0, 9.0, 4.6, 6.1, glass), ('Прозорец улица 2', 2.3, 12.6, 14.6, 4.6, 6.1, glass),
            ('Врата под навеса', 19.0, 16.9, 20.0, 2.0, 5.0, trim), ('Прозорец горна 1', 19.0, 16.75, 17.85, 6.6, 7.8, glass),
            ('Прозорец горна 2', 19.0, 18.1, 19.5, 6.6, 7.8, glass), ('Прозорец издигнат етаж 1', 22.6, 15.9, 17.6, 10.08, 10.38, glass), ('Прозорец издигнат етаж 2', 22.6, 18.4, 20.1, 10.08, 10.38, glass),
            ('Прозорец капандура 1', 26.2, 10.6, 11.25, 11.75, 12.1, glass), ('Прозорец капандура 2', 26.2, 11.65, 12.3, 11.75, 12.1, glass),
            ('Врата тераса', 21.0, 21.0, 23.6, 5.4, 7.5, glass), ('Прозорец крило горе', 21.0, 27.0, 27.6, 7.3, 8.3, glass),
            ('Прозорец крило долу', 21.0, 26.6, 28.6, 5.0, 6.3, glass)):
        box(front, name, x - 0.06, x + 0.05, y0, y1, z0, z1, mat)
        if mat is glass:                     # white frame, one bar in the middle
            for a, b, y, h in ((z0 - 0.06, z0, y0, y1), (z1, z1 + 0.06, y0, y1), ((z0 + z1) / 2 - 0.03, (z0 + z1) / 2 + 0.03, y0, y1), (z0 - 0.06, z1 + 0.06, y1, y1 + 0.06), (z0 - 0.06, z1 + 0.06, y0 - 0.06, y0)):
                box(front, name + ' каса', x - 0.09, x + 0.05, y, h, a, b, frames)
    box(front, 'Тераса под', 19.0, 21.0, 5.15, 5.35, 20.5, 24.4, white)
    ring = lambda y: [(28.5, y(28.5, 25.2), 25.2), (28.5, y(28.5, 30.0), 30.0), (32.5, y(32.5, 30.0), 30.0), (32.5, y(32.5, 25.2), 25.2)]
    prism(front, 'Горна тераса', ring(lambda x, z: 8.8), ring(lambda x, z: ground(x, z) - 0.5), plaster, plaster)
    box(front, 'Балкон под', 5.0, 12.0, 3.6, 3.8, 16.6, 17.8, white)
    for name, x0, x1, y, z0, z1 in (('Тераса', 19.0, 19.06, 5.35, 20.5, 24.4), ('Тераса край', 19.0, 21.0, 5.35, 24.34, 24.4),
                                    ('Балкон', 5.0, 12.0, 3.8, 17.74, 17.8), ('Балкон край', 5.0, 5.06, 3.8, 16.6, 17.8)):
        for k in (0.45, 0.95):
            box(front, f'{name} парапет', x0, x1, y + k - 0.05, y + k + 0.05, z0, z1, trim)
    box(front, 'Балконска врата', 6.0, 10.0, 3.9, 6.0, 16.58, 16.66, glass)
    box(front, 'Остъклена веранда', 12.4, 18.6, 4.4, 6.5, 16.58, 16.66, glass)

    for a, b in (((32.45, 25.2), (32.45, 29.95)), ((28.5, 29.95), (32.45, 29.95))):
        railing(front, 'Горна тераса парапет', a, b, lambda x, z: 8.8, trim)

    # the back yard and the street, from the owner's photos (heights by eye, +-0.4 m)
    yard, y = group('Двор'), d['yard']
    paved(yard, 'Улица', y['street'], 0.05, asphalt)
    paved(yard, 'Тротоар', y['pavement'], 0.14, paving)
    paved(yard, 'Градина', y['garden'], 0.03, grass)
    for q, lane in enumerate(y['lanes']):
        paved(yard, f'Коловоз {q}', lane, 0.06, pavers)
    paved(yard, 'Пътека', y['path'], 0.12, paving)
    paved(yard, 'Бетонов двор', y['drive'], 0.04, concrete)
    line_, high = y['retaining']['line'], y['retaining']['height']
    wall(yard, 'Подпорна стена', line_, -0.6, high, 0.35, concrete, tile)
    wall(yard, 'Ограда ламарина', [(x + 0.15, z) for x, z in line_], high + 0.09, high + 0.09 + y['retaining']['fence'], 0.04, iron)
    for q, ((x0, z0), (x1, z1)) in enumerate(zip(line_, line_[1:])):                           # the upper street behind it is as high as the wall
        b, w = high - 0.1, high / d['ground'][1]
        prism(yard, f'Горна улица {q}', [(x0 + 0.3, ground(x0, z0) + b, z0), (x1 + 0.3, ground(x1, z1) + b, z1), (x1 + w, ground(x1, z1) + b, z1), (x0 + w, ground(x0, z0) + b, z0)],
              [(x0 + 0.3, ground(x0, z0) - 1, z0), (x1 + 0.3, ground(x1, z1) - 1, z1), (x1 + w, ground(x1, z1) - 1, z1), (x0 + w, ground(x0, z0) - 1, z0)], concrete, asphalt)
    wall(yard, 'Северен зид', y['north_wall'], -0.5, 2.0, 0.25, concrete, trim)
    wall(yard, 'Нисък зид', y['low_wall'], -0.5, 0.8, 0.35, concrete)
    wall(yard, 'Бял зид', y['white_wall'], -0.5, 2.0, 0.25, white, tile)
    railing(yard, 'Парапет на пътеката', *y['path_rail'], lambda x, z: ground(x, z) + 0.12, trim)
    (x0, z0), (x1, z1) = y['gate']
    railing(yard, 'Портал', (x0, z0), (x1, z1), lambda x, z: ground(x, z) + 0.1, steel, (0.1, 1.8), 2.5)
    prism(yard, 'Портал платно', [(x0, ground(x0, z0) + 1.8, z0), (x1, ground(x1, z1) + 1.8, z1), (x1, ground(x1, z1) + 1.8, z1 + 0.04), (x0, ground(x0, z0) + 1.8, z0 + 0.04)],
          [(x0, ground(x0, z0) + 0.2, z0), (x1, ground(x1, z1) + 0.2, z1), (x1, ground(x1, z1) + 0.2, z1 + 0.04), (x0, ground(x0, z0) + 0.2, z0 + 0.04)], iron, iron)
    box(yard, 'Дървен стълб', x0 - 0.35, x0 - 0.15, ground(x0, z0) - 0.5, ground(x0, z0) + 3.2, z0 - 0.1, z0 + 0.1, trim)
    x, z = y['bench']
    box(yard, 'Маса', x - 0.4, x + 0.4, ground(x, z) + 0.68, ground(x, z) + 0.74, z - 0.8, z + 0.8, trim)
    for q in (-0.7, 0.7):
        box(yard, 'Маса крак', x - 0.3, x + 0.3, ground(x, z) - 0.2, ground(x, z) + 0.68, z + q - 0.05, z + q + 0.05, trim)
        box(yard, 'Пейка', x + q - 0.15, x + q + 0.15, ground(x, z) - 0.2, ground(x, z) + 0.43, z - 0.8, z + 0.8, trim)
    tops = []
    for q, (x, z, h) in enumerate(y['poles']):                                                # concrete poles with the cables between them
        g = ground(x, z)
        prism(yard, f'Стълб {q}', [(x + a, g + h, z + b) for a, b in ((-0.09, -0.09), (0.09, -0.09), (0.09, 0.09), (-0.09, 0.09))],
              [(x + a, g - 0.5, z + b) for a, b in ((-0.16, -0.16), (0.16, -0.16), (0.16, 0.16), (-0.16, 0.16))], concrete, concrete)
        box(yard, f'Стълб {q} траверса', x - 0.05, x + 0.05, g + h - 0.35, g + h - 0.27, z - 0.6, z + 0.6, steel)
        tops.append((x, g + h - 0.25, z))
    for a, b in y['cables']:
        for off in (-0.5, 0, 0.5):
            p, q = [(v[0], v[1], v[2] + off) for v in (tops[a], tops[b])]
            pts = [tuple(p[i] + (q[i] - p[i]) * t - (4 * t * (1 - t) * 0.5 if i == 1 else 0) for i in range(3)) for t in (0, 0.25, 0.5, 0.75, 1)]
            for v, w in zip(pts, pts[1:]):
                beam(yard, 'Кабел', v, w, 0.02, steel)

    # trees: three upright pictures through one axis, lit from above so that all sides look alike
    wood_, kinds = group('Дървета'), {}
    for q, (x, z, top, rad, kind) in enumerate(d['trees'] + [[a, b, ground(a, b) + h, 0, 'leafy'] for a, b, h in y['shrubs']]):
        foot = ground(x, z) - 0.3
        if kind not in kinds:
            m_, faces, uvs = tree_material(kind), [], []
            w_, h_ = next(n for n in m_.node_tree.nodes if n.type == 'TEX_IMAGE').image.size
            verts = []
            for t in range(3):
                c, s_ = math.cos(t * math.pi / 3) * w_ / h_ / 2, math.sin(t * math.pi / 3) * w_ / h_ / 2
                faces.append(tuple(range(4 * t, 4 * t + 4)))
                verts += [(-c, 0, -s_), (c, 0, s_), (c, 1, s_), (-c, 1, -s_)]
                uvs += [(0, 0), (1, 0), (1, 1), (0, 1)]
            ob = mesh(wood_, f'Дърво {q}', verts, faces, [m_])
            layer = ob.data.uv_layers.new(name='UVMap')
            for i, uv in enumerate(uvs):
                layer.data[i].uv = uv
            ob.data.normals_split_custom_set([(0, 0, 1)] * len(uvs))
            kinds[kind] = ob.data
        else:
            ob = bpy.data.objects.new(f'Дърво {q}', kinds[kind])
            wood_.objects.link(ob)
        ob.location, ob.scale, ob.rotation_euler = (x, -z, foot), [top - foot] * 3, (0, 0, q * 1.3)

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
        prism(near, f'Съсед {i}', ring, [(x, ground(x, z) - 0.5, z) for x, z in h['poly']], white, white)
        for q, ((x0, z0), (x1, z1)) in enumerate(zip(h['poly'], h['poly'][1:] + h['poly'][:1])):                # windows as an assumption: one every 3 m on every floor
            n = int(math.hypot(x1 - x0, z1 - z0) / 3)
            for w in range(n):
                f = (w + 0.5) / n
                x, z, ox, oz = x0 + (x1 - x0) * f, z0 + (z1 - z0) * f, (x1 - x0) / (3 * n) * 0.6, (z1 - z0) / (3 * n) * 0.6
                y1 = h['eave'] - 1.2
                while y1 - 0.9 > ground(x, z) + 1:
                    beam(near, f'Съсед {i} прозорец', (x - ox, y1, z - oz), (x + ox, y1, z + oz), 0.1, glass, 1.3)
                    beam(near, f'Съсед {i} каса', (x - ox * 1.1, y1, z - oz * 1.1), (x + ox * 1.1, y1, z + oz * 1.1), 0.06, frames, 1.45)
                    y1 -= 2.9
        ax, az, ay = h['apex']
        mesh(near, f'Съсед {i} покрив', ring + [(ax, ay, az)], [(k, (k + 1) % 4, 4) for k in range(4)], [old_tile if i == 2 else tile])

    for ob in [o for c in root.children for o in c.objects if o.type == 'MESH']:              # outward normals whatever the order of the corners
        if ob.data.name == ob.name and ob.name not in wood_.objects:
            import bmesh
            bm = bmesh.new()
            bm.from_mesh(ob.data)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(ob.data)
            bm.free()
            unwrap(ob.data)

    sun = bpy.data.objects.new('Слънце 22 юни, обяд', bpy.data.lights.new('Слънце 22 юни, обяд', 'SUN'))
    root.objects.link(sun)
    sun.data.energy, sun.data.angle = 5, 0.01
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
    bg.inputs['Color'].default_value, bg.inputs['Strength'].default_value = (0.32, 0.55, 0.95, 1), 0.8
    sc.view_settings.view_transform, sc.view_settings.look = 'AgX', 'AgX - Medium High Contrast'
    sc.world = world
    return sc


def export(sc):
    for name in ('Терен', 'Соларни панели'):
        for o in list(sc.collection.children[name].objects):
            bpy.data.objects.remove(o)
    for name, part in (('Мачта', ''), ('Фасади', ''), ('Двор', ''), ('Съседни къщи', ''), ('Покриви', ' крак '), ('Покриви', ' релса ')):       # one mesh each: fewer calls to draw
        obs = [o for o in sc.collection.children[name].objects if part in o.name]
        with bpy.context.temp_override(scene=sc, object=obs[0], active_object=obs[0], selected_objects=obs, selected_editable_objects=obs):
            bpy.ops.object.join()
    bpy.ops.export_scene.gltf(filepath=os.path.join(HERE, 'static', 'hall3d', 'office', 'office.glb'), export_format='GLB', use_active_scene=True,
                              export_yup=True, export_image_format='AUTO', export_draco_mesh_compression_enable=True)


if __name__ == '__main__':
    bpy.context.window.scene = build()
    if 'export' in sys.argv:
        export(bpy.context.scene)
