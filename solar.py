"""
Expected production of the roof's solar panels (Flask-free): sun position + mountain skyline + the shadows of the raised cap, the chimney and
the neighbouring buildings + cloud cover and air temperature -> watts per inverter / string.

Coordinates are the hall's metres like in static/js/sun_shade.js: X along the ridge (towards HALL_AZ), Y up, Z towards the front (north-east);
slope 0 = back (south-west), 1 = front. The module positions and the cap / chimney repeat that file's constants by hand
(testing/test_solar_forecast.py compares them).

Clear sky: Meinel's direct beam with height above sea level, Liu-Jordan diffuse, its part from around the sun by Hay-Davies. Clouds: Kasten-Czeplak, split into beam and diffuse by Erbs.
Checked against the inverters' minute log of September - December 2026, hours with no snow and no full battery: clear hours 1.0-1.1 of the
model, all free September hours with NASA POWER's cloud cover 1.00, one day off by ~23 % on average (the clouds).
"""
import math
from functools import lru_cache

W, D, H, RISE, HALL_AZ = 56.0, 12.0, 5.0, 1.6, 307.0  # RISE (14.9 deg) fitted to 110 clear 10-minute readings of September - December 2026, not measured
ALTITUDE_KM = 0.55                       # of the site above the sea
TILT = math.atan2(RISE, D / 2)
SKY_VIEW = 0.93                          # part of the diffuse sky left free by the mountains around
SYSTEM = 1.0                             # wiring, dirt, module tolerance: measured / modelled on clear days (the knob to turn)
TEMP_COEFF = -0.003                      # per degree of cell temperature above 25
CLOUD_A, CLOUD_B = 0.75, 3.4             # GHI = clear * (1 - A * cloud^B)

CAP = (39.75, 44.25, -0.75, D / 2, H + 0.2, H + RISE + 0.2)              # x0, x1, z0, z1, y0, y1 of the raised cap on the back slope
CHIMNEY = (39.35, 39.75, D / 2 - 0.55, D / 2 - 0.15, H + RISE, H + RISE + 0.75)


def solar_x(back, row, col, l):
    if col <= 11:
        return (2.6 if back else 1.0) + (col - 1) * l
    eave = 1 if row == 5 else 0
    if back and col > 14 + eave:
        return 48.1 + (col - 15 - eave) * l
    return (28.1 if back else 28.3) + (col - 12) * l


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


NORMAL = ((0.0, math.cos(TILT), -math.sin(TILT)), (0.0, math.cos(TILT), math.sin(TILT)))


def sun_vector(azimuth, altitude, az=HALL_AZ):
    a, h = math.radians(azimuth - az), math.radians(altitude)
    return math.cos(a) * math.cos(h), math.sin(h), math.sin(a) * math.cos(h)


def module_points(slope, row, col, l, w):
    """The centre and 4 near-corner points of a module, (x, y, z)."""
    x, d, s = solar_x(slope == 0, row, col, l) + l / 2, 0.3 + (row - 0.5) * w, -1 if slope == 0 else 1
    out = []
    for a, b in ((0, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)):
        e = d + b * w * 0.45
        out.append((x + a * l * 0.45, H + RISE - e * math.sin(TILT) + 0.25, D / 2 + s * e * math.cos(TILT)))
    return out


def _hits(p, v, box):
    """Does the ray from p towards the sun meet the box?"""
    t0, t1 = 1e-6, math.inf
    for c, k, lo, hi in ((p[0], v[0], box[0], box[1]), (p[1], v[1], box[4], box[5]), (p[2], v[2], box[2], box[3])):
        if abs(k) < 1e-9:
            if not lo <= c <= hi:
                return False
            continue
        a, b = (lo - c) / k, (hi - c) / k
        t0, t1 = max(t0, min(a, b)), min(t1, max(a, b))
        if t0 > t1:
            return False
    return True


def lit_part(points, v, boxes):
    """Part of the points in the direct sun (the mountain is not checked here)."""
    return sum(not any(_hits(p, v, b) for b in boxes) for p in points) / len(points)


def sun_open(azimuth, over_skyline):
    """0..1 of the hall's direct sun left by the mountain; over_skyline = degrees between the sun and the skyline of the terrain model. The real
    skyline (trees, near ridges) is higher: measured in the inverters' log of September - December 2026, the sun comes over it 1-4 degrees later
    in the morning, goes behind it 2-3 degrees earlier around noon in winter and fades over the last 6 degrees in the afternoon."""
    low, width = (1, 3) if azimuth < 150 else (2, 1) if azimuth < 172 else (1, 5)
    return min(1.0, max(0.0, (over_skyline - low) / width))


def clear_sky(alt, day_of_year):
    """(sine of the altitude, sun above the atmosphere, direct beam, all light on flat ground) under a clear sky, W/m2."""
    s = math.sin(math.radians(alt))
    air = 1 / (s + 0.50572 * (alt + 6.07995) ** -1.6364)
    i0 = 1361 * (1 + 0.033 * math.cos(2 * math.pi * day_of_year / 365))
    beam = i0 * ((1 - 0.14 * ALTITUDE_KM) * 0.7 ** (air ** 0.678) + 0.14 * ALTITUDE_KM)
    return s, i0, beam, beam * s + max(0.0, 0.271 * i0 - 0.294 * beam) * s


def irradiance(sun, day_of_year, cloud, open_=1.0, normals=NORMAL, az=HALL_AZ):
    """W/m2 on the slopes (default: the hall's two): ((beam back, beam front), diffuse). sun = {'azimuth', 'altitude'}, cloud 0..1, open_ = sun_open()."""
    alt = sun['altitude']
    if alt <= 0:
        return (0.0,) * len(normals), 0.0
    s, i0, beam, clear = clear_sky(alt, day_of_year)
    ghi = clear * (1 - CLOUD_A * min(1.0, max(0.0, cloud)) ** CLOUD_B)
    kt = ghi / (i0 * s)
    if kt <= 0.22:
        fd = 1 - 0.09 * kt
    elif kt <= 0.8:
        fd = 0.9511 - 0.1604 * kt + 4.388 * kt ** 2 - 16.638 * kt ** 3 + 12.336 * kt ** 4
    else:
        fd = 0.165
    dhi = max(fd * ghi, ghi - beam * s)
    near = min(1.0, max(0.0, (ghi - dhi) / s / i0))                         # Hay-Davies: this part of the diffuse light comes from around the sun and is shaded with it
    direct = open_ * (ghi - dhi + near * dhi) / s
    v, beams = sun_vector(sun['azimuth'], alt, az), []
    for n in normals:
        c = _dot(n, v)
        beams.append(direct * c * max(0.0, 1 - 0.05 * (1 / c - 1)) if c > 0.05 else 0.0)      # ASHRAE reflection loss at flat angles
    return tuple(beams), (1 - near) * dhi * SKY_VIEW


@lru_cache(maxsize=8)
def _points(panels, l, w):
    return [module_points(p[0], p[1], p[2], l, w) for p in panels]


@lru_cache(maxsize=4000)
def strings_light(panels, azimuth, altitude, l, w, blocks=()):
    """{(slope, string): (peak watts, part of its area not shaded by the cap / chimney / blocks)}. panels = ((slope, row, col, string, peak_w), ...)."""
    v, boxes, out = sun_vector(azimuth, altitude), (CAP, CHIMNEY, *blocks), {}
    for p, pts in zip(panels, _points(panels, l, w)):
        peak, lit = out.get((p[0], p[3]), (0.0, 0.0))
        out[(p[0], p[3])] = (peak + p[4], lit + p[4] * lit_part(pts, v, boxes))
    return {k: (peak, lit / peak) for k, (peak, lit) in out.items() if peak}


def power(panels, sun, day_of_year, cloud, air_temp, open_=1.0, l=2.278, w=1.134, blocks=()):
    """Expected DC watts per string, {(slope, string): W}; cells run ~0.03 K warmer than the air per W/m2."""
    beam, diffuse = irradiance(sun, day_of_year, cloud, open_)
    if not diffuse:
        return {}
    out = {}
    for k, (peak, lit) in strings_light(panels, round(sun['azimuth']), round(sun['altitude']), l, w, blocks).items():
        irr = diffuse + beam[k[0]] * lit
        out[k] = peak * irr / 1000 * (1 + TEMP_COEFF * (air_temp + 0.03 * irr - 25)) * SYSTEM
    return out
