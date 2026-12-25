"""Every field of modules worth comparing on the roofs of the planned site ВЕЛЕВ with its expected production, once, into sites/velev/plans.json;
the page picks the best ones for the wanted power. Typical clouds of every month from static/hall3d/weather.json, the site's skylines, the light of
solar.py; shade from the trees, the ridge and the rows in front. ~1 minute.

    python sites/build_plans.py        after every change of sites/velev/site.json or the skylines

plans.json = {module size: [field, ...]}, field = {building, roof, mount: flush | south | adjust, tilt: [degrees] or [summer, winter], pitch (metres between
the rows), size: [up the slope, along the row], down: compass direction, at: [[x, y, z] of the centre], trees / cut: [kWh a year per kWp of each module, with
the trees / without `fell`: the row on the river bank in front of the building, the only trees that take more than 0.2 % of a slope each], months: {trees / cut: 12 shares of the year},
day: [month][kind of day, from clear to overcast, all equally frequent][clock hour] Wh per kWp, average module, with the trees}."""
import calendar
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import solar
import solar_site

FOLDER = os.path.join(HERE, 'sites', 'velev')
LON = 24.2                               # the clock runs by 30 degrees east
STEP = 7.5                               # degrees of the sun's daily turn between two points = half an hour
GAP, EDGE = 0.02, 0.2                    # metres between modules, from the edges of a roof
SUMMER = range(3, 8)                     # April - August, the flat position of an adjustable frame
SOUTH = (15, 2.1), (20, 2.4), (20, 2.8), (25, 3.4), (25, 4.4)              # tilt, metres between the rows
ADJUST = (10, 25, 2.8), (10, 30, 3.4), (10, 35, 4.4)                       # summer tilt, winter tilt, metres between the rows


def load(*path):
    with open(os.path.join(HERE, *path), encoding='utf-8') as f:
        return json.load(f)


def sun_at(lat, day_of_year, turn):
    """The sun `turn` degrees after the solar noon (no clock is needed for a sum over the day)."""
    a = 2 * math.pi * (day_of_year - 81) / 365.25
    dec = math.asin(math.sin(math.radians(23.44)) * math.sin(a + 0.0334 * (math.sin(a + 1.36) - math.sin(1.36))))
    lat, h = math.radians(lat), math.radians(turn)
    alt = math.asin(math.sin(lat) * math.sin(dec) + math.cos(lat) * math.cos(dec) * math.cos(h))
    az = math.atan2(math.sin(h), math.cos(h) * math.sin(lat) - math.tan(dec) * math.cos(lat))
    return {'azimuth': (math.degrees(az) + 180) % 360, 'altitude': math.degrees(alt)}


def sky(lat, az, skyline):
    """Rows (month 0..11, vector towards the sun, Wh/m2 straight from it, Wh/m2 of the whole sky, air temperature,
    clock hour, then the same two lights for each kind of day in W/m2) standing for a whole year."""
    out = []
    for month, typical in enumerate(load('static', 'hall3d', 'weather.json')['typical']):
        hours = STEP / 15 * calendar.monthrange(2026, month + 1)[1] / 3 / len(typical['cloud'])
        for d in (5, 15, 25):
            n = date(2026, month + 1, d).timetuple().tm_yday
            for k in range(int(360 / STEP)):
                sun = sun_at(lat, n, (k + 0.5) * STEP - 180)
                if sun['altitude'] <= 0:
                    continue
                v = solar.sun_vector(sun['azimuth'], sun['altitude'], az)
                free = solar.sun_open(sun['azimuth'], sun['altitude'] - skyline[round(sun['azimuth'] * 2) % 720])
                light = [solar.irradiance(sun, n, c / 100, free, [v], az) for c in typical['cloud']]
                out.append((month, *v, hours * sum(b[0] for b, _ in light), hours * sum(s for _, s in light), typical['temp'],
                            12 + ((k + 0.5) * STEP - 180) / 15 + (30 - LON) / 15 + (3 <= month <= 9), *(b[0] for b, _ in light), *(s for _, s in light)))
    return np.array(out).T


def field(d, b, slope, down, tilts, pitch, size):
    """Centres of the modules whose four corners lie on one slope, 0.12 m above it or higher, away from `keep_out`. The flattest of `tilts` takes the most roof."""
    l, w = size
    a = math.radians(down - d['az'])
    fx, fz = round(math.cos(a), 9), round(math.sin(a), 9)                    # downhill of the modules; the rows run at a right angle to it
    side, (x0, x1), (z0, z1) = (1, -1)[slope], b['x'], b['z']
    lo, hi = (b['ridge'] + 0.15, z1 - EDGE) if side > 0 else (z0 + EDGE, b['ridge'] - 0.15)
    fall = math.tan(math.radians(b['tilt']))
    corners = [(i * l / 2 * math.cos(t), j * w / 2, i * l / 2 * math.sin(t)) for t in map(math.radians, tilts) for i in (-1, 1) for j in (-1, 1)]

    def lay(p0, q0):
        out = []
        reach = math.hypot(x1 - x0, hi - lo) / 2 + 3
        for i in range(-int(reach / pitch) - 1, int(reach / pitch) + 2):
            for j in range(-int(reach / (w + GAP)) - 1, int(reach / (w + GAP)) + 2):
                p, q = p0 + i * pitch, q0 + j * (w + GAP)
                cx, cz = (x0 + x1) / 2 + fx * p - fz * q, (lo + hi) / 2 + fz * p + fx * q
                if not (x0 < cx < x1 and lo < cz < hi):
                    continue
                at = [(cx + fx * u - fz * v, cz + fz * u + fx * v, k) for u, v, k in corners]
                xs, zs, _ = zip(*at)
                if min(xs) >= x0 and max(xs) <= x1 and min(zs) >= lo and max(zs) <= hi and not any(
                        min(xs) < k[1] and max(xs) > k[0] and min(zs) < k[3] and max(zs) > k[2] for k in d['keep_out']):
                    y = max(b['top'] - abs(z - b['ridge']) * fall + 0.12 + k for _, z, k in at)
                    out.append((cx, y, cz))
        return out
    best = max((lay(p, q) for p in np.arange(0, pitch, pitch / 8) for q in (0, (w + GAP) / 2)), key=len)
    return np.array(best).reshape(-1, 3)


def energy(d, b, at, down, tilt, pitch, size, rows, trees):
    """12 x modules: kWh per kWp; [month][kind of day][hour]: Wh per kWp of the average module."""
    month, sx, sy, sz, straight, whole, temp, clock = rows[:8]
    kinds = (len(rows) - 8) // 2
    sun, n, (l, w) = np.stack([sx, sy, sz], 1), len(at), size
    a, t = math.radians(down - d['az']), math.radians(tilt)
    along = np.array([math.cos(a) * math.cos(t), -math.sin(t), math.sin(a) * math.cos(t)])
    side = np.array([-math.sin(a), 0, math.cos(a)])
    normal = np.array([math.cos(a) * math.sin(t), math.cos(t), math.sin(a) * math.sin(t)])
    c = sun @ normal
    front = np.where(c > 0.05, c * np.clip(1 - 0.05 * (1 / np.maximum(c, 0.05) - 1), 0, 1), 0)
    pts = np.stack([at + along * i * l * 0.45 + side * j * w * 0.45 + normal * 0.02 for i, j in ((0, 0), (-1, -1), (1, -1), (-1, 1), (1, 1))], 1)
    with np.errstate(divide='ignore', invalid='ignore'):
        r = (b['ridge'] - pts[:, :, 2, None]) / sz                           # the ridge, for the modules behind it
        lit = ~((r > 0) & (pts[:, :, 1, None] + r * sy < b['top']))
        if pitch:                                                            # the rows in front
            for i in range(n):
                near = np.where((abs(at - at[i]) < 9).all(1) & (((at - at[i]) @ along) > 0.5))[0]
                q = at[near][:, None] - pts[i][None]
                r = (q @ normal)[:, :, None] / c
                hit = r[..., None] * sun - q[:, :, None]
                lit[i] &= ~((r > 0.03) & (abs(hit @ along) < l / 2) & (abs(hit @ side) < w / 2)).any(0)
    lit = 1 - np.minimum(1, 2 * (1 - lit.mean(1)))                           # a shaded edge stops whole strings of cells: counted twice
    if trees:
        x, z, top, rad, _ = zip(*trees)
        x, z, top, rad = (np.array(v, float) for v in (x, z, top, rad))
        flat = np.hypot(sx, sz)[:, None]
        for i, (px, py, pz) in enumerate(at):
            ex, ez = x - px, z - pz
            ahead, aside = (ex * sx[:, None] + ez * sz[:, None]) / flat, abs(ex * sz[:, None] - ez * sx[:, None]) / flat
            y = py + ahead * sy[:, None] / flat
            crown = rad * (1 - (1 - d['crown']) * np.clip((y / top - 0.25) / 0.75, 0, 1))
            edge = np.clip((crown + 0.25 - aside) / 0.5, 0, 1) * ((ahead > 0) & (y > top * 0.25) & (y < top))
            lit[i] *= (1 - solar_site.TREES['leafy'] * edge).prod(1)
    seen = (1 + math.cos(t)) / 2 + 0.2 * (1 - math.cos(t)) / 2               # part of the sky + light off the ground
    if pitch:
        seen -= (1 - math.cos(math.atan2(l / 2 * math.sin(t), pitch - l / 2 * math.cos(t)))) / 2
    gain = (1 + solar.TEMP_COEFF * (temp + 0.03 * 450 - 25)) * d['system']
    watts = (front * straight * lit + whole * seen) * gain / 1000
    slot = month.astype(int) * 24 + clock.astype(int) % 24
    day = [np.bincount(slot, (front * lit.mean(0) * rows[8 + k] + seen * rows[8 + kinds + k]) * gain * STEP / 15 / 3, 288).reshape(12, 24) for k in range(kinds)]
    return np.stack([np.bincount(month.astype(int), row, 12) for row in watts], 1), np.stack(day, 1)


def run(job):
    panel, name, slope, mount, tilts, pitch, *down = job
    down = down[0] if down else 0
    d = load('sites', 'velev', 'site.json')
    b, (long, short) = d['buildings'][name], d['panels'][panel]
    down = down or 180 if pitch else d['roofs'][[r['id'] for r in d['roofs']].index(b['roofs'][slope])]['down']
    size = (short, long) if pitch else (long, short)                         # frames: the module lies on its long side
    own = os.path.join(FOLDER, f'horizon_{name}.json')
    rows = sky(d['lat'], d['az'], load(own if os.path.exists(own) else os.path.join(FOLDER, 'horizon.json')))
    at = field(d, b, slope, down, tilts, pitch or long * math.cos(math.radians(b['tilt'])) + GAP, size)
    out = {'building': name, 'roof': b['roofs'][slope], 'mount': mount, 'tilt': list(tilts), 'pitch': pitch, 'size': size, 'down': down, 'at': at.round(2).tolist(), 'months': {}}
    for key, trees in (('trees', d['trees']), ('cut', [t for i, t in enumerate(d['trees']) if i not in d['fell']])):
        (kwh, day), *winter = [energy(d, b, at, down, t, pitch, size, rows, trees) for t in tilts]
        if winter:
            summer = np.isin(np.arange(12), SUMMER)
            kwh, day = np.where(summer[:, None], kwh, winter[0][0]), np.where(summer[:, None, None], day, winter[0][1])
        out[key], out['months'][key] = kwh.sum(0).round(1).tolist(), (kwh.sum(1) / kwh.sum()).round(4).tolist()
        if key == 'trees':
            out['day'] = day.round().astype(int).tolist()
    return out


def jobs(d):
    mounts = [('flush', (0,), 0)] + [('south', (t,), p) for t, p in SOUTH] + [('adjust', (s, w), p) for s, w, p in ADJUST]
    return [(panel, name, slope, m[0], m[1] if m[2] else (b['tilt'],), m[2]) for panel in d['panels'] for name, b in d['buildings'].items() for slope in (0, 1) for m in mounts]


if __name__ == '__main__':
    work, out = jobs(load('sites', 'velev', 'site.json')), {}
    with ProcessPoolExecutor(min(12, os.cpu_count())) as pool:
        for job, f in zip(work, pool.map(run, work)):
            out.setdefault(job[0], []).append(f)
    with open(os.path.join(FOLDER, 'plans.json'), 'w') as f:
        json.dump(out, f, separators=(',', ':'))
