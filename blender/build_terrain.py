"""The mountains around the shop for /factory3d: static/hall3d/terrain.glb (mesh in the hall's metres + aerial picture) and
static/hall3d/horizon.json (how high the skyline stands, one value per half degree of compass azimuth - the server decides with
it when the mountain hides the sun). Run (downloads ~170 MB of elevation data into <work dir> the first time):

    blender -b --factory-startup -P blender/build_terrain.py -- <work dir> [office | velev]

With a site the same two files for it, from its own viewpoint, next to its site.json (place and axes from there): static/hall3d/office/, sites/velev/.

Open data, credited on the map: Copernicus GLO-30 elevation (ESA / Airbus) and EOxCloudless 2016 imagery (EOX, CC BY 4.0).
Checked 2026-12-22 against Google Earth's skyline seen from the roof: 0.2 deg east-south, 0.6 deg south-west (rms)."""
import json
import math
import os
import sys
import urllib.request

import bpy
import numpy as np
import OpenImageIO as oiio

LAT, LON = 42.9223667, 24.2480123                    # the same point as SITE_LATITUDE / SITE_LONGITUDE of the app
HALL_AZ, CX, CZ = 307, 28, 6                         # where the hall's +X points and its middle (factory3d.html)
R = 6371000
KY = math.radians(R)
KX = KY * math.cos(math.radians(LAT))
R0, GROW, RINGS, SPOKES = 60, 1.04, 135, 360         # polar grid: ring i at R0 * GROW^i metres (the last ~11.5 km); the page knows these too
HALF = 12000                                         # half side of the picture, metres
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static', 'hall3d')
FLAT, SINK, STREET, EYE = (200, 340), 0.6, None, 6         # the hall's yard is flat; the panels lie ~6 m above the ground
if 'office' in sys.argv or 'velev' in sys.argv:      # the office stands on a slope: the relief starts right at the plot, heights count from the street
    OUT = os.path.join(OUT, 'office') if 'office' in sys.argv else os.path.join(os.path.dirname(os.path.dirname(OUT)), 'sites', 'velev')
    with open(os.path.join(OUT, 'site.json'), encoding='utf-8') as _f:
        _s = json.load(_f)
    LAT, LON, HALL_AZ, (CX, CZ), STREET = _s['lat'], _s['lon'], _s['az'], _s['centre'], _s['street_m']
    KX = KY * math.cos(math.radians(LAT))
    FLAT, SINK, EYE = (_s['flat'], 0.6, 7) if 'flat' in _s else (None, 0, 9)


def fetch(url, path):
    if not os.path.exists(path):
        urllib.request.urlretrieve(url, path + '.part')
        os.replace(path + '.part', path)
    return path


def elevation(work):
    """height(east, north) in metres above the sea; east / north = metres from the site."""
    g = np.zeros((7200, 7200), np.float32)           # 43..44 and 42..43 N by 23..24 and 24..25 E, 1 arc second
    for i, n in enumerate((43, 42)):
        for j, e in enumerate(('023', '024')):
            name = f'Copernicus_DSM_COG_10_N{n}_00_E{e}_00_DEM'
            src = oiio.ImageInput.open(fetch(f'https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif', os.path.join(work, f'{n}{e}.tif')))
            g[i * 3600:(i + 1) * 3600, j * 3600:(j + 1) * 3600] = src.read_image('float').reshape(3600, 3600)
            src.close()

    def at(e, n):
        c, r = (LON + e / KX - 23) * 3600, (44 - (LAT + n / KY)) * 3600
        c0, r0 = np.floor(c).astype(int), np.floor(r).astype(int)
        fc, fr = c - c0, r - r0
        return (g[r0, c0] * (1 - fc) + g[r0, c0 + 1] * fc) * (1 - fr) + (g[r0 + 1, c0] * (1 - fc) + g[r0 + 1, c0 + 1] * fc) * fr
    return at


def seen(h, d):
    """Height after the Earth's curvature and refraction, as seen from the site."""
    return h - d * d * 0.87 / (2 * R)


def horizon(at, eye, east=0, north=0, near=90):
    d = np.concatenate([np.arange(near, 3000, 10), np.arange(3000, 45000, 25)])
    out = []
    for az in np.radians(np.arange(0, 360, 0.5)):
        out.append(max(0, round(float(np.degrees(np.arctan2(seen(at(east + d * np.sin(az), north + d * np.cos(az)), d) - eye, d)).max()), 2)))
    return out


def picture(work):
    box = f'{LAT - HALF / KY},{LON - HALF / KX},{LAT + HALF / KY},{LON + HALF / KX}'
    raw = fetch('https://tiles.maps.eox.at/wms?service=WMS&version=1.3.0&request=GetMap&layers=s2cloudless&styles=&crs=EPSG:4326'
                f'&bbox={box}&width=2048&height=2048&format=image/jpeg', os.path.join(work, 'aerial.jpg'))
    img = bpy.data.images.load(raw)
    px = np.empty(len(img.pixels), np.float32)
    img.pixels.foreach_get(px)
    rgb = px.reshape(-1, 4)[:, :3]
    grey = rgb.mean(1, keepdims=True)
    rgb[:] = np.clip((grey + (rgb - grey) * 0.8) ** 0.62 * (1.12, 1, 0.78), 0, 1)      # the raw mosaic is very dark and blue-green
    img.pixels.foreach_set(px)
    img.filepath_raw, img.file_format = os.path.join(work, 'aerial_bright.jpg'), 'JPEG'
    img.save(quality=82)
    return bpy.data.images.load(img.filepath_raw)


def build(work):
    at = elevation(work)
    ground = float(at(np.array(0.), np.array(0.))) if STREET is None else STREET
    d = np.repeat(R0 * GROW ** np.arange(RINGS), SPOKES)
    az = np.tile(np.arange(SPOKES) * 2 * np.pi / SPOKES, RINGS)      # compass azimuth
    e, n = d * np.sin(az), d * np.cos(az)
    k = np.clip((d - FLAT[0]) / (FLAT[1] - FLAT[0]), 0, 1) if FLAT else 1            # the yard is flat; the valley floor blends in from FLAT[0] to FLAT[1] metres
    y = (seen(at(e, n), d) - ground) * k - SINK
    a = az - math.radians(HALL_AZ)
    x, z = CX + d * np.cos(a), CZ + d * np.sin(a)
    i = np.arange((RINGS - 1) * SPOKES)
    j = i - i % SPOKES + (i + 1) % SPOKES
    faces = np.stack([i, j, j + SPOKES, i + SPOKES], 1)
    me = bpy.data.meshes.new('terrain')
    me.from_pydata(np.stack([x, -z, y], 1).tolist(), [], faces.tolist())      # Blender is Z-up, the exporter turns it to Y-up
    if me.polygons[0].normal.z < 0:
        me.flip_normals()
    me.shade_smooth()
    uv = me.uv_layers.new(name='UVMap')
    li = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get('vertex_index', li)
    uv.data.foreach_set('uv', np.stack([0.5 + e[li] / (2 * HALF), 0.5 + n[li] / (2 * HALF)], 1).astype(np.float32).ravel())
    mat = bpy.data.materials.new('terrain')
    mat.use_nodes = True
    bsdf = next(q for q in mat.node_tree.nodes if q.type == 'BSDF_PRINCIPLED')
    tex = mat.node_tree.nodes.new('ShaderNodeTexImage')
    tex.image = picture(work)
    mat.node_tree.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
    bsdf.inputs['Roughness'].default_value = 1
    me.materials.append(mat)
    ob = bpy.data.objects.new('terrain', me)
    bpy.context.collection.objects.link(ob)
    return ob, at, ground


if __name__ == '__main__' and '--' in sys.argv:
    work = os.path.abspath(sys.argv[sys.argv.index('--') + 1])
    os.makedirs(work, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob, at, ground = build(work)
    with open(os.path.join(OUT, 'horizon.json'), 'w') as f:
        json.dump(horizon(at, ground + EYE), f)
    for name, (x, z, near) in (_s.get('skylines', {}) if STREET else {}).items():        # another building of the site with a skyline of its own
        a, x, z = math.radians(HALL_AZ), x - CX, z - CZ
        with open(os.path.join(OUT, f'horizon_{name}.json'), 'w') as f:
            json.dump(horizon(at, ground + EYE, x * math.sin(a) + z * math.cos(a), x * math.cos(a) - z * math.sin(a), near), f)
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, 'terrain.glb'), export_format='GLB', export_image_format='AUTO',
                              export_draco_mesh_compression_enable=True, export_draco_position_quantization=16)
    print('terrain', ground, os.path.getsize(os.path.join(OUT, 'terrain.glb')))
