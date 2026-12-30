"""
A second place with solar panels: the office (sites/office/site.json). Flask-free. The light and the module physics are solar.py's; only
the geometry is the site's own: roofs of any shape and direction, modules in fields, shade from its own roofs and chimneys, the lattice mast and the trees across
the street. The hall is not touched.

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
MAST = 0.23, 0.55                        # half-width of the lattice mast, part of the light it stops
TREES = {'fir': 0.85, 'pine': 0.75, 'leafy': 0.5, 'bare': 0.2}               # part of the light a crown stops (leafy: mean of the year)


def inside(poly, x, z):
    """Which of the points (arrays) lie in the polygon."""
    hit = np.zeros(np.shape(x), bool)
    for (x0, z0), (x1, z1) in zip(poly, poly[1:] + poly[:1]):
        if z0 != z1:
            hit ^= ((z0 > z) != (z1 > z)) & (x < (x1 - x0) * (z - z0) / (z1 - z0) + x0)
    return hit


class Site:
    def __init__(self, path, changes=None):
        """changes = what was edited on the roof page: {'watt': W, 'fields': {id: {'n', 'rows', 'start', 'top'}},
        'strings': {module key: number}, 'confirmed': True once the owner says the strings are right}.
        ValueError when a field does not fit on its roof."""
        with open(path, encoding='utf-8') as f:
            self.data = d = json.load(f)
        changes = changes or {}
        d['module']['watt'] = changes.get('watt') or d['module']['watt']
        for g in d['groups']:
            g.update(changes.get('fields', {}).get(g['id'], {}))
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
            first = len(self.modules)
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
            roof = d['roofs'][self.roofs.index(g['roof'])]
            under = [r['poly'] for r in d['roofs'] if not r.get('rack')] if roof.get('rack') else [roof['poly']]
            if not all(any(inside(p, np.array(m['c'][0]), np.array(m['c'][2])) for p in under) for m in self.modules[first:]):
                raise ValueError(g['id'])
            if roof.get('rack') and g['id'] in changes.get('fields', {}):            # the frame is as large as its field
                px, pz = np.array(points[first * 5:])[:, 0], np.array(points[first * 5:])[:, 2]
                x0, x1, z0, z1 = (round(float(v), 2) for v in (px.min() - 0.1, px.max() + 0.1, pz.min() - 0.1, pz.max() + 0.1))
                roof['poly'] = [[x0, z0], [x1, z0], [x1, z1], [x0, z1]]
                self.corners[roof['id']] = [[x, round(height(roof['id'], x, z), 3), z] for x, z in roof['poly']]
        self.roof_of = np.array([m['roof'] for m in self.modules])

        def wiring(layout):                      # {field: [[string, modules], ...]} -> {module key: string}
            out = {}
            for g, parts in layout.items():
                keys = iter([m['key'] for m in self.modules if m['group'] == g])
                out.update((k, s) for s, n in parts for _, k in zip(range(n), keys))
            return out

        proposed, best = wiring(d.get('strings', {})), wiring(d.get('best', {}))
        self.best = [best.get(m['key'], 0) for m in self.modules]               # recommended strings; None once the number of modules was edited
        if 0 in self.best or len(self.best) != sum(n for parts in d.get('best', {}).values() for _, n in parts):
            self.best = None
        self.days = {}                           # finished days of expected production, kept here by _solar_days()
        self.proposal = not changes.get('confirmed')
        self.strings = [changes.get('strings', proposed).get(m['key'], 0) for m in self.modules]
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
        # what lets a part of the light through: [x, z, foot, top, radius at the foot, radius at the top, part stopped]
        self.veils = []
        if 'mast' in d:
            x, z, head = d['mast']
            self.veils = [[x, z, 0, head - 1, MAST[0], MAST[0], MAST[1]], [x, z, head - 1, head, 0.6, 0.6, 0.3]]
            self.veils += [[x, z - 0.55, y - r, y + r, r, r, 0.8] for y, r in ((head - 3.5, 0.6), (head - 5.5, 0.45))]           # the two dishes
        self.veils += [[x, z, top * 0.25, top, r, d.get('crown', 0.1) * r, TREES[kind]] for x, z, top, r, kind in d['trees']]

    @lru_cache(maxsize=8000)
    def light(self, azimuth, altitude):
        """Part of every module (0..1) not shaded by the site's own roofs, chimneys, mast and trees. The mountain is not checked here."""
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
        x, z, foot, top, r0, r1, stop = np.array(self.veils).T
        ex, ez = x - self.points[:, :1], z - self.points[:, 2:]
        ahead, aside = (ex * v[0] + ez * v[2]) / flat, abs(ex * v[2] - ez * v[0]) / flat
        y = self.points[:, 1:2] + ahead * up                                     # height of the ray where it passes the axis
        r = r0 + (r1 - r0) * np.clip((y - foot) / (top - foot), 0, 1)
        edge = np.clip((r + 0.25 - aside) / 0.5, 0, np.minimum(1, r * 4))       # blurred by half a module, so that a narrow mast is not missed between two points
        through = 1 - stop * np.where((ahead > 0) & (y > foot) & (y < top), edge, 0)
        return (free * through.prod(axis=1)).reshape(-1, 5).mean(axis=1)

    def power(self, sun, day_of_year, cloud, air_temp, open_=1.0):
        """Expected DC watts per string, {(0, string): W} (0 = the one inverter; string 0 = not assigned)."""
        beam, diffuse = solar.irradiance(sun, day_of_year, cloud, open_, self.normals, self.az)
        if not diffuse:
            return {}
        direct = np.array(beam)[self.roof_of] * self.light(round(sun['azimuth'] / 2) * 2, round(sun['altitude'] / 2) * 2)
        irr = diffuse + direct
        # measured / modelled: one number for the sky's light, and by the sun's direction for the direct light where a log was there to learn it from
        gain = self.data['system'] * diffuse + direct * (np.interp(sun['azimuth'], *zip(*self.data['learned'])) if 'learned' in self.data else self.data['system'])
        watts = self.data['module']['watt'] * gain / 1000 * (1 + solar.TEMP_COEFF * (air_temp + 0.03 * irr - 25))
        total = np.bincount(self.strings, watts)
        return {(0, s): float(total[s]) for s in sorted(set(self.strings))}

    def page(self):
        """What the pages draw."""
        d = self.data
        return {**{k: d[k] for k in ('name', 'address', 'az', 'centre', 'ground', 'contour', 'module', 'inverter', 'assumed', 'neighbours', 'mast', 'flat', 'fell') if k in d},
                'roofs': [{'id': r['id'], 'name': r['name'], 'down': r['down'], 'tilt': r['tilt'], 'corners': self.corners[r['id']], 'normal': n,
                           'kind': 'rack' if r.get('rack') else 'open' if r.get('open') else 'house'}
                          for r, n in zip(d['roofs'], self.normals)],
                'chimneys': self.chimneys, 'modules': self.modules, 'veils': self.veils, 'trees': len(d['trees'])}
