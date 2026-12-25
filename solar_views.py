"""The buildings of a planned site with its modules as two drawings (SVG) for the printed plan: isometric and from above, from the same places the 3D page
draws. views(site, layout) -> {'iso': svg, 'plans': [svg of each building with modules]}. Metres: X along the ridge towards azimuth `az`, Y up, Z towards az + 90."""
import math

W = 1000                                 # width of a drawing in its own units
PANEL, EDGE, ROOF, WALL, INK = '#1f3a5f', '#9db7d5', '#d5d9dd', ('#b9bec4', '#a6acb3'), '#222'


def num(v, d=0):
    return f'{v:,.{d}f}'.replace(',', ' ').replace('.', ',')


def height(roof, x, z, az):
    a, (x0, z0, y0) = math.radians(roof['down'] - az), roof['ref']
    return y0 - ((x - x0) * round(math.cos(a), 9) + (z - z0) * round(math.sin(a), 9)) * math.tan(math.radians(roof['tilt']))


def modules(site, lay):
    """[(roof id, four corners [x, y, z])] of the chosen modules."""
    out = []
    for f, on in lay['parts']:
        a, t, (l, w) = math.radians(f['down'] - site['az']), math.radians(f['tilt'][0]), f['size']
        for x, y, z in (f['at'][i] for i in on):
            out.append((f['roof'], [(x + math.cos(a) * i * l / 2 * math.cos(t) - math.sin(a) * j * w / 2, y - i * l / 2 * math.sin(t),
                                     z + math.sin(a) * i * l / 2 * math.cos(t) + math.cos(a) * j * w / 2) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]))
    return out


def shape(points, fill, stroke=INK, width=1.0, extra=''):
    return f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in points)}" fill="{fill}" stroke="{stroke}" stroke-width="{width}" stroke-linejoin="round"{extra}/>'


def text(x, y, s, size=17, anchor='middle', extra=''):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" fill="{INK}"{extra}>{s}</text>'


def line(x0, y0, x1, y1, extra=''):
    return f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{INK}"{extra}/>'


def svg(h, label, parts):
    return f'<svg viewBox="0 0 {W} {h:.0f}" style="width:100%;display:block" role="img" aria-label="{label}" font-family="sans-serif">{"".join(parts)}</svg>'


def north(x, y, dx, dy):
    """An arrow with its middle in (x, y) towards the north, (dx, dy) on the paper."""
    k = math.hypot(dx, dy)
    ux, uy = dx / k, dy / k
    tip = x + ux * 26, y + uy * 26
    return line(x - ux * 26, y - uy * 26, *tip, ' stroke-width="2"') + shape([tip, (tip[0] - ux * 14 - uy * 6, tip[1] - uy * 14 + ux * 6), (tip[0] - ux * 14 + uy * 6, tip[1] - uy * 14 - ux * 6)], INK) \
        + text(x + ux * 40, y + uy * 40 + 6, 'С', 18, extra=' font-weight="bold"')


def views(site, lay):
    az, mods, kw = site['az'], modules(site, lay), lay['kw']
    roofs = {r['id']: r for r in site['roofs']}
    used = [b for b in site['buildings'].values() if any(r in b['roofs'] for r, _ in mods)]
    return {'iso': isometric(site, used, roofs, mods), 'plans': [plan(site, b, roofs, [m for m in mods if m[0] in b['roofs']], kw) for b in used]}


def outline(b, roofs):
    """x0, x1, z0, z1 of the whole roof."""
    xs, zs = zip(*(p for r in b['roofs'] for p in roofs[r]['poly']))
    return min(xs), max(xs), min(zs), max(zs)


def isometric(site, used, roofs, mods):
    az = site['az']
    ridge = {r: b['ridge'] for b in used for r in b['roofs']}
    front = sum(1 if sum(c[2] for c in m) / 4 > ridge[r] else -1 for r, m in mods)
    ex, ez = 1, 1 if front >= 0 else -1                                       # seen from the side with more modules
    s, c = math.sqrt(1 / 3), math.sqrt(2 / 3)
    flat = lambda x, y, z: ((x * ez - z * ex) / math.sqrt(2), (x * ex + z * ez) / math.sqrt(2) * s - y * c)
    near = lambda points: sum(x * ex + y + z * ez for x, y, z in points) / len(points)
    faces = []                                                               # (building, layer, distance, points, fill, stroke, width)
    order = sorted(used, key=lambda b: near([(x, 0, z) for x in b['x'] for z in b['z']]))
    for n, b in enumerate(order):
        x0, x1, z0, z1 = outline(b, roofs)
        y = lambda z: next(height(roofs[r], x0, z, az) for r in b['roofs'] if min(p[1] for p in roofs[r]['poly']) <= z <= max(p[1] for p in roofs[r]['poly']))
        x, z = x1 if ex > 0 else x0, z1 if ez > 0 else z0
        faces.append((n, 0, 0, [(x0, 0, z), (x1, 0, z), (x1, y(z), z), (x0, y(z), z)], WALL[0], INK, 1))
        faces.append((n, 0, 1, [(x, 0, z0), (x, 0, z1), (x, y(z1), z1), (x, y(b['ridge']), b['ridge']), (x, y(z0), z0)], WALL[1], INK, 1))
        for r in b['roofs']:
            faces.append((n, 1, 0, [(px, height(roofs[r], px, pz, az), pz) for px, pz in roofs[r]['poly']], ROOF, INK, 1))
        faces += [(n, 2, near(m), m, PANEL, EDGE, 0.5) for r, m in mods if r in b['roofs']]
    faces.sort(key=lambda f: f[:3])
    pts = [flat(*p) for f in faces for p in f[3]]
    left, top = min(p[0] for p in pts), min(p[1] for p in pts)
    k = (W - 40) / (max(p[0] for p in pts) - left)
    on = lambda p: (20 + (p[0] - left) * k, 20 + (p[1] - top) * k)
    h = 40 + (max(p[1] for p in pts) - top) * k
    a = math.radians(-az)
    nx, ny = flat(math.cos(a), 0, math.sin(a))
    # the long buildings run across the paper from corner to corner: two of its corners are free
    down = sum((p[0] - left) * k > W / 2 and (p[1] - top) * k > h / 2 for p in pts) > sum((p[0] - left) * k > W / 2 and (p[1] - top) * k < h / 2 for p in pts)
    return svg(h, 'Изометричен изглед с панелите', [shape([on(flat(*p)) for p in points], fill, stroke, width) for *_, points, fill, stroke, width in faces] + [north(W - 70, 60 if down else h - 60, nx, ny)])


def plan(site, b, roofs, mods, kw):
    x0, x1, z0, z1 = outline(b, roofs)
    k = (W - 110) / (x1 - x0)
    left, top = 90, 80
    on = lambda x, z: (left + (x - x0) * k, top + (z - z0) * k)
    (l, t), (r, d) = on(x0, z0), on(x1, z1)
    out = [shape([on(*p) for p in roofs[i]['poly']], ROOF) for i in b['roofs']]
    for a0, a1, c0, c1 in site['keep_out']:                                   # what stands on this roof
        if a0 < x1 and a1 > x0 and c0 < z1 and c1 > z0:
            out.append(shape([on(x, z) for x, z in ((a0, max(c0, z0)), (a1, max(c0, z0)), (a1, min(c1, z1)), (a0, min(c1, z1)))], '#e9b872'))
    out += [shape([on(x, z) for x, _, z in m], PANEL, EDGE, 0.6) for _, m in mods]
    ridge = on(x0, b['ridge'])[1]
    out.append(line(l, ridge, r, ridge, ' stroke-width="1.5"'))
    for i in b['roofs']:                                                      # each slope is named on its own side
        n = sum(m[0] == i for m in mods)
        above = sum(p[1] for p in roofs[i]['poly']) / 4 < b['ridge']
        out.append(text(l, t - 14 if above else d + 26, f"{roofs[i]['name']}: {n} панела, {num(n * kw, 1)} kWp" if n else f"{roofs[i]['name']}: без панели", anchor='start'))
    y = d + 52                                                                # the two sizes of the roof
    out += [line(l, y, r, y), line(l, y - 7, l, y + 7), line(r, y - 7, r, y + 7), text((l + r) / 2, y + 22, f'{num(x1 - x0, 1)} m')]
    x = l - 22
    out += [line(x, t, x, d), line(x - 7, t, x + 7, t), line(x - 7, d, x + 7, d), text(x - 10, (t + d) / 2, f'{num(z1 - z0, 1)} m', extra=f' transform="rotate(-90 {x - 10:.1f} {(t + d) / 2:.1f})"')]
    a = math.radians(-site['az'])
    return svg(d + 90, f"Изглед отгоре, {b['name']}", out + [north(W - 60, 42, math.cos(a), math.sin(a))])
