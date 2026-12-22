"""
A second place with solar panels: the office (static/hall3d/office/site.json). Flask-free. The light and the module physics are solar.py's; only
the geometry is the site's own: roofs of any shape and direction, modules in fields, shade from its own roofs and chimneys. The hall is not touched.

Everything the pages draw (corners of the roofs, module centres) is computed here once, so that the 3D map, the roof plan and the expected
production cannot disagree. Metres: X towards the azimuth `az`, Y up, Z towards az + 90 (the hall's convention).
"""
import json
import math
from functools import lru_cache

import numpy as np

import solar

CELL = 0.2                               # metres of the height map the shadows are looked up in
LIFT = 0.12                              # modules above the tiles


def inside(poly, x, z):
    """Which of the points (arrays) lie in the polygon."""
    hit = np.zeros(np.shape(x), bool)
    for (x0, z0), (x1, z1) in zip(poly, poly[1:] + poly[:1]):
        if z0 != z1:
            hit ^= ((z0 > z) != (z1 > z)) & (x < (x1 - x0) * (z - z0) / (z1 - z0) + x0)
    return hit


class Site:
    def __init__(self, path):
        with open(path, encoding='utf-8') as f:
            self.data = d = json.load(f)
        self.az, m = d['az'], d['module']
        self.roofs = [r['id'] for r in d['roofs']]
        self.normals, planes = [], {}
        for r in d['roofs']:
            a, t = math.radians(r['down'] - self.az), math.tan(math.radians(r['tilt']))
            dx, dz = round(math.cos(a), 9), round(math.sin(a), 9)                 # downhill
            k = math.hypot(1, t)
            planes[r['id']] = (dx, dz, t, r['ref'])
            self.normals.append((dx * t / k, 1 / k, dz * t / k))

        def height(roof, x, z):
            dx, dz, t, (x0, z0, y0) = planes[roof]
            return y0 - ((x - x0) * dx + (z - z0) * dz) * t

        self.height = height
        self.corners = {r['id']: [[x, round(height(r['id'], x, z), 3), z] for x, z in r['poly']] for r in d['roofs']}
        self.modules, points = [], []            # {key, group, roof (index), row, col, c: centre}
        for g in d['groups']:
            dx, dz, t, _ = planes[g['roof']]
            cos = 1 / math.hypot(1, t)
            for row in range(g['rows']):
                for col in range(g['n']):
                    along, down = g['start'] + col * m['pitch'] + m['w'] / 2, (row * (m['l'] + 0.02) + m['l'] / 2) * cos
                    x, z = (g['top'] + dx * down, along) if dx else (along, g['top'] + dz * down)
                    self.modules.append({'key': f"{g['id']}-{row + 1}-{col + 1}", 'group': g['id'], 'roof': self.roofs.index(g['roof']), 'row': row + 1, 'col': col + 1,
                                         'c': [round(x, 3), round(height(g['roof'], x, z) + LIFT / cos, 3), round(z, 3)]})
                    for a, b in ((0, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)):     # centre and near-corners
                        s, w = a * m['l'] * 0.45 * cos, b * m['w'] * 0.45
                        px, pz = x + dx * s + dz * w, z + dz * s + dx * w
                        points.append((px, height(g['roof'], px, pz) + LIFT / cos + 0.05, pz))
        self.points = np.array(points)
        xs, zs = [c[0] for r in self.corners.values() for c in r], [c[2] for r in self.corners.values() for c in r]
        self.x0, self.z0 = min(xs), min(zs)
        gx, gz = np.meshgrid(np.arange(self.x0, max(xs), CELL) + CELL / 2, np.arange(self.z0, max(zs), CELL) + CELL / 2, indexing='ij')
        self.top = np.full(gx.shape, -np.inf)
        for r in d['roofs']:
            self.top = np.where(inside(r['poly'], gx, gz), np.maximum(self.top, height(r['id'], gx, gz)), self.top)
        self.chimneys = []                       # [x, z, foot, top]
        for x, z, h, *_ in d['chimneys']:
            foot = max(height(r['id'], x, z) for r in d['roofs'] if not r.get('rack') and inside(r['poly'], np.array(x), np.array(z)))
            self.chimneys.append([x, z, round(foot, 2), round(foot + h, 2)])
            self.top = np.where((abs(gx - x) < 0.3) & (abs(gz - z) < 0.3), foot + h, self.top)

    @lru_cache(maxsize=8000)
    def light(self, azimuth, altitude):
        """Part of every module (0..1) not shaded by the site's own roofs and chimneys. The mountain is not checked here."""
        v = solar.sun_vector(azimuth, altitude, self.az)
        flat = math.hypot(v[0], v[2])
        if flat < 1e-6:
            return np.ones(len(self.modules))
        step = np.arange(CELL, 60, CELL * 0.8)
        up = v[1] / flat
        reach = np.isfinite(self.top)
        step = step[step * up < self.top[reach].max() - self.points[:, 1].min() + CELL] if up > 0 else step
        i = np.floor((self.points[:, :1] + step * v[0] / flat - self.x0) / CELL).astype(int)
        k = np.floor((self.points[:, 2:] + step * v[2] / flat - self.z0) / CELL).astype(int)
        ok = (i >= 0) & (k >= 0) & (i < self.top.shape[0]) & (k < self.top.shape[1])
        roof = np.where(ok, self.top[np.where(ok, i, 0), np.where(ok, k, 0)], -np.inf)
        free = ~(roof > self.points[:, 1:2] + step * up + 0.03).any(axis=1)
        return free.reshape(-1, 5).mean(axis=1)

    def power(self, strings, watt, sun, day_of_year, cloud, air_temp, open_=1.0):
        """Expected DC watts, {(roof index, string): W}; strings = the string number of every module, in the order of `modules`."""
        beam, diffuse = solar.irradiance(sun, day_of_year, cloud, open_, self.normals, self.az)
        if not diffuse:
            return {}
        light, area = self.light(round(sun['azimuth']), round(sun['altitude'])), {}
        for m, s, lit in zip(self.modules, strings, light):
            n, total = area.get((m['roof'], s), (0, 0.0))
            area[(m['roof'], s)] = (n + 1, total + lit)
        out = {}
        for k, (n, lit) in area.items():
            irr = diffuse + beam[k[0]] * lit / n
            out[k] = float(n * watt * irr / 1000 * (1 + solar.TEMP_COEFF * (air_temp + 0.03 * irr - 25)) * solar.SYSTEM)
        return out

    def page(self):
        """What the pages draw."""
        d = self.data
        return {**{k: d[k] for k in ('name', 'address', 'az', 'centre', 'ground', 'contour', 'module', 'inverter', 'assumed', 'neighbours', 'mast')},
                'roofs': [{'id': r['id'], 'name': r['name'], 'down': r['down'], 'tilt': r['tilt'], 'corners': self.corners[r['id']], 'normal': n,
                           'kind': 'rack' if r.get('rack') else 'open' if r.get('open') else 'house'}
                          for r, n in zip(d['roofs'], self.normals)],
                'chimneys': self.chimneys, 'modules': self.modules}
