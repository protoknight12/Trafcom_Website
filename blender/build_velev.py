"""The planned site ВЕЛЕВ as a Blender scene from sites/velev/site.json: the building, the yard, the neighbours, the river, the road and the trees.
Heights are assumptions until there are photos. Same axes and tools as blender/build_office.py; the page draws the modules, terrain.glb holds the mountains.

    blender -b --factory-startup -P blender/build_velev.py -- export     writes sites/velev/velev.glb"""
import math
import os
import sys

import bpy

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, 'blender')]
import solar_site
from build_office import material, mesh, prism, tree_material, unwrap

FOLDER = os.path.join(HERE, 'sites', 'velev')
ROOF = 0.18


def build():
    site = solar_site.Site(os.path.join(FOLDER, 'site.json'))
    d, col = site.data, bpy.context.scene.collection
    for o in list(col.all_objects):
        bpy.data.objects.remove(o)
    tin, wall = material('Ламаринен покрив', (0.3, 0.12, 0.09), 0.7), material('Стена', (0.6, 0.55, 0.47), 0.95, pic='plaster')
    concrete, log = material('Бетон', (0.42, 0.4, 0.35), 0.95, pic='concrete'), material('Трупи', (0.4, 0.27, 0.15), 1, pic='planks')
    grass, earth = material('Трева', (0.13, 0.17, 0.07), 1, pic='grass'), material('Двор', (0.4, 0.35, 0.28), 1, pic='concrete')
    asphalt, gravel = material('Асфалт', (0.16, 0.15, 0.15), 1, pic='asphalt'), material('Чакъл', (0.5, 0.47, 0.4), 1, pic='paving')
    sheet = material('Светъл лист', (0.62, 0.66, 0.68), 0.4)
    water, dust, glass = material('Вода', (0.05, 0.12, 0.11), 0.12), material('Стърготини', (0.65, 0.48, 0.28), 1), material('Стъкло', (0.03, 0.05, 0.07), 0.1)

    def flat(name, poly, y, mat):
        mesh(col, name, [(x, y, z) for x, z in poly], [tuple(range(len(poly)))], [mat])

    def strip(name, line, width, y, mat):
        left, right = [], []
        for i, (x, z) in enumerate(line):
            (x0, z0), (x1, z1) = line[max(0, i - 1)], line[min(len(line) - 1, i + 1)]
            k = math.hypot(x1 - x0, z1 - z0) / width * 2
            left.append((x - (z1 - z0) / k, z + (x1 - x0) / k))
            right.append((x + (z1 - z0) / k, z - (x1 - x0) / k))
        flat(name, left + right[::-1], y, mat)

    def box(name, x0, x1, y0, y1, z0, z1, mat):
        ring = lambda y: [(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)]
        prism(col, name, ring(y1), ring(y0), mat, mat)

    # flat ground up to where the relief rises (`flat`), with thin layers on it
    (cx, cz), r = d['centre'], d['flat'][0] + 8
    flat('Земя', [(cx + r * math.cos(a), cz + r * math.sin(a)) for a in (math.radians(3 * q) for q in range(120))], 0, grass)
    flat('Земя двор', d['yard'], 0.06, earth)
    flat('Земя чакъл', d['gravel'], 0.06, gravel)
    flat('Земя река', d['water'], 0.12, water)
    strip('Земя път', d['road'], 7, 0.15, asphalt)
    strip('Земя път 2', d['road2'], 3.5, 0.1, gravel)

    # the building: walls under both slopes, roof, windows along the yard as an assumption
    for r_ in d['roofs']:
        top = [tuple(p) for p in site.corners[r_['id']]]
        prism(col, 'Стени ' + r_['id'], [(x, y - ROOF, z) for x, y, z in top], [(x, -0.3, z) for x, _, z in top], wall, wall)
        prism(col, 'Покрив ' + r_['id'], top, [(x, y - ROOF, z) for x, y, z in top], tin, tin)
    for q, (x0, x1, z0, z1) in enumerate(d['sheets']):                      # light sheets
        ring = [(x, max(site.height(r['id'], x, z) for r in d['roofs'] if solar_site.inside(r['poly'], x, z)) + 0.03, z)
                for x, z in ((x0, z0 + 0.1), (x0, z1 - 0.1), (x1, z1 - 0.1), (x1, z0 + 0.1))
                if any(solar_site.inside(r['poly'], x, z) for r in d['roofs'])]
        if len(ring) == 4:
            mesh(col, f'Земя светъл лист {q}', ring, [(0, 1, 2, 3)], [sheet])
    for q in range(22):
        box(f'Прозорец {q}', 2 + 5 * q, 4.6 + 5 * q, 3, 4.6, -13.56, -13.4, glass)

    for q, (x0, x1, z0, z1, ridge, eave, top) in enumerate(d['halls']):      # neighbours, ridge along X
        end = lambda x: [(x, 0, z0), (x, eave, z0), (x, top, ridge), (x, eave, z1), (x, 0, z1)]
        prism(col, f'Съсед {q}', end(x0), end(x1), wall, wall)
        for z, k in ((z0, 0), (z1, 1)):
            ring = [(x0 - 0.3, eave, z), (x0 - 0.3, top, ridge), (x1 + 0.3, top, ridge), (x1 + 0.3, eave, z)]
            prism(col, f'Съсед {q} покрив {k}', [(x, y + 0.2, w) for x, y, w in ring], [(x, y + 0.02, w) for x, y, w in ring], tin, tin)
    for q, (x0, x1, z0, z1, h) in enumerate(d['substation_boxes']):
        box(f'Трафопост {q}', x0, x1, 0, h, z0, z1, concrete)
    for q, (x0, x1, z0, z1, h) in enumerate(d['logs']):
        box(f'Трупи {q}', x0, x1, 0, h, z0, z1, log)
    for q, (a, b) in enumerate(d['conveyors']):
        ring = lambda p, e: [(p[0] - 0.5, p[2] + e, p[1]), (p[0] + 0.5, p[2] + e, p[1])]
        prism(col, f'Транспортьор {q}', ring(a, 0.8) + ring(b, 0.8)[::-1], ring(a, 0) + ring(b, 0)[::-1], concrete, concrete)
        for t in (0.25, 0.6, 1):
            x, z, y = (a[i] + (b[i] - a[i]) * t for i in range(3))
            box(f'Транспортьор {q} крак {t}', x - 0.15, x + 0.15, 0, y, z - 0.15, z + 0.15, concrete)
    x, z, r, h = d['sawdust']
    mesh(col, 'Стърготини', [(x + r * math.cos(a), 0, z + r * 0.6 * math.sin(a)) for a in (math.radians(20 * q) for q in range(18))] + [(x, h, z)], [(q, (q + 1) % 18, 18) for q in range(18)], [dust])

    import bmesh
    for ob in list(col.objects):                                             # outward normals whatever the order of the corners
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        if ob.name.startswith('Земя'):
            for f in bm.faces:
                f.normal_update()
                if f.normal.z < 0:
                    f.normal_flip()
            bmesh.ops.triangulate(bm, faces=bm.faces)
        else:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(ob.data)
        bm.free()
        unwrap(ob.data)

    # trees: three upright pictures through one axis each, one mesh for those that may be felled (the page hides them) and one for the rest
    mat = tree_material('leafy')
    w, h = next(n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE').image.size
    for name, fell in (('Дърво', False), ('Дърво за отсичане', True)):
        verts, faces = [], []
        for q, (x, z, top, r, _) in enumerate(d['trees']):
            if (q in d['fell']) != fell:
                continue
            half = max(r, top * w / h / 2 * 0.8)
            for t in range(3):
                a = q * 1.3 + t * math.pi / 3
                c, s = half * math.cos(a), half * math.sin(a)
                faces.append(tuple(range(len(verts), len(verts) + 4)))
                verts += [(x - c, -0.2, z - s), (x + c, -0.2, z + s), (x + c, top, z + s), (x - c, top, z - s)]
        ob = mesh(col, name, verts, faces, [mat])
        layer = ob.data.uv_layers.new(name='UVMap')
        for i in range(len(verts)):
            layer.data[i].uv = ((0, 0), (1, 0), (1, 1), (0, 1))[i % 4]
        ob.data.normals_split_custom_set([(0, 0, 1)] * len(verts))

    for part in ('Земя', 'Стени', 'Покрив', 'Прозорец', 'Съсед', 'Транспортьор', 'Трупи', 'Трафопост'):          # one mesh each: fewer calls to draw
        obs = [o for o in col.objects if o.name.startswith(part)]
        with bpy.context.temp_override(object=obs[0], active_object=obs[0], selected_objects=obs, selected_editable_objects=obs):
            bpy.ops.object.join()


if __name__ == '__main__':
    build()
    if 'export' in sys.argv:
        bpy.ops.export_scene.gltf(filepath=os.path.join(FOLDER, 'velev.glb'), export_format='GLB', export_yup=True, export_image_format='AUTO',
                                  export_draco_mesh_compression_enable=True)
