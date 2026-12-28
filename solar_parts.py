"""The mounting frames of ВЕЛЕВ, aluminium and stainless steel only: a ready made system or sheet metal parts of our own (laser + press brake) with what they cost us, and the electrical boards with what is
in them. Flask-free; solar_plan.py puts the sums in its list, templates/partials/velev_parts.html draws both.

A preliminary design: the loads are inputs, the roof and its purlins are not measured yet. Dimensions in millimetres."""
import math

from bending import timing

K = 0.42                                       # neutral axis
ALU, INOX = 'EN AW-5754 H22', '1.4301 (A2)'    # sheet that takes the bends (6082 T6 cracks); stainless for the clamps
SHEET = {ALU: {'kg': 2.67e-6, 'radius': 1.5, 'price': 'alu', 'speed': {3: 15.0, 4: 10.0}},       # kg/mm3, inner bend radius in thicknesses, input with the price, laser m/min (assumed)
         INOX: {'kg': 7.9e-6, 'radius': 1.0, 'price': 'inox', 'speed': {3: 12.0}}}
F0, E = 130.0 / 1.1, 70000.0                   # MPa: yield strength of ALU over the partial factor of EN 1999-1-1, elasticity
READY = 'Къса релса 60 mm за ламарина, L 385 mm, алуминий 6005-T5 с EPDM', 'Enerack ERK-TRB-D13 или равностойна (K2 MiniRail MK2, AR2 MR13)'
PULL = 0.5                                     # kN one 6.3 mm screw holds in the sheeting (assumed until the roof is seen)
RAIL, LEG, FOOT, HAT = (50, 50, 50), (30, 40, 30), (50, 50, 50), (30, 40, 40, 40, 30)      # the leg goes inside the rail and the foot (4 mm: 42 free)
AT, SPREAD = 0.42, 0.28                        # legs from the middle of the module: share of its short side / of its long side


# ---- sheet metal ----
def part(name, t, outs, dirs, length, q, holes=(), mat=ALU):
    """One part: `outs` = outside dimensions of its flanges, `dirs` = u / d for every bend of 90 degrees, holes = (flange, from its first outside
    corner, along the length, diameter or (across, along)). `flat` has the shape _flashing_dxf() in app.py writes."""
    radius = SHEET[mat]['radius']
    loss = 2 * (radius * t + t) - math.pi / 2 * (radius + K) * t if dirs else 0
    width = sum(outs) - loss * len(dirs)
    start = [sum(outs[:j]) - loss * j for j in range(len(outs))]
    cut = [{'kind': 'rect', 'cx': start[j] + u, 'cy': y, 'w': d[0], 'h': d[1]} if isinstance(d, tuple) else {'kind': 'circle', 'cx': start[j] + u, 'cy': y, 'd': d}
           for j, u, y, d in holes]
    lines = [start[j + 1] + loss / 2 for j in range(len(dirs))]
    around = 2 * (width + length) + sum(2 * (h['w'] + h['h']) if h['kind'] == 'rect' else math.pi * h['d'] for h in cut)
    return {'name': name, 'mat': mat, 't': t, 'outs': outs, 'length': length, 'width': width, 'q': q, 'bends': len(dirs), 'kg': (width * length) * t * SHEET[mat]['kg'], 'cut': around / 1000, 'pierce': 1 + len(cut),
            'flat': {'length': length, 'contour': [(0, 0), (width, 0), (width, length), (0, length)], 'holes': cut,
                     'bends': [{'line': x, 'line_end': x, 'dir': {'u': 'up', 'd': 'down'}[d], 'angle': 90, 'radius': radius * t, 'y0': 0, 'y1': length} for x, d in zip(lines, dirs)]}}


def price(p, v):
    """Our cost of one part: sheet with the waste, laser (30 % on top of the cutting for moves and loading), press brake with a share of its setting."""
    bend = timing.estimate(p['bends'], 0, 0)
    p['sheet'] = p['kg'] * (1 + v['waste'] / 100) * v[SHEET[p['mat']]['price']]
    p['laser'] = (p['cut'] / SHEET[p['mat']]['speed'][p['t']] * 1.3 + p['pierce'] * 0.5 / 60) * v['laser'] / 60
    p['brake'] = (bend['per_part_min'] + bend['batch_setup_min'] / p['q']) * v['brake'] / 60
    p['cost'] = p['sheet'] + p['laser'] + p['brake']
    return p


def channel(outs, t):
    """(area, smallest radius of gyration, resistance moment and second moment for loads on the web) of a U profile, thin walls. The first and the
    third are reduced for local buckling of the free flanges (EN 1999-1-1, 6.1.5, class B without welds)."""
    a, b = outs[0] - t / 2, outs[1] - t
    area = (2 * a + b) * t
    e = 2 * a * t * a / 2 / area                                             # centre of gravity from the web
    across = 2 * (t * a ** 3 / 12 + a * t * (a / 2 - e) ** 2) + b * t * e ** 2      # bending that opens or closes the flanges' ends
    along = t * b ** 3 / 12 + 2 * a * t * (b / 2) ** 2
    slim = (outs[0] - t) / t / math.sqrt(250 / 130)
    whole = min(1, 9 / slim - 20 / slim ** 2) if slim > 5 else 1
    return area * whole, math.sqrt(min(across, along) / area), across / (a - e) * whole, across


def runs(at, size, down, az):
    """Modules without a neighbour on one side of their row = the number of unbroken rows."""
    a, step = math.radians(down - az), size[1] + 0.02
    dx, dz = -math.sin(a) * step, math.cos(a) * step
    taken = {(round(x * 5), round(z * 5)) for x, _, z in at}
    near = lambda x, z: any((round(x * 5) + i, round(z * 5) + j) in taken for i in (-1, 0, 1) for j in (-1, 0, 1))
    return sum(not near(x + dx, z + dz) for x, _, z in at)


def frames(site, lay, v):
    """{ready, parts, screws, bolts, cost, kg, checks: [(what, value, limit, unit)]} for all modules of the layout. The ready system is only for modules lying
    on the sheeting: the ready triangles need a roof that falls to the south, here every leg of a module has its own height, so those frames are our own parts."""
    ready = {}
    parts, screws, bolts, checks, side = [], 0, 0, [], None
    long, short = site['panels'][v['p']['size']]
    snow, wind, dead = 0.8 * v['snow'], v['wind'], 0.16                      # kN/m2: snow on the slope, peak wind pressure, module with its frame
    for f, on in lay['parts']:
        n, at, b, t = len(on), [f['at'][i] for i in on], site['buildings'][f['building']], math.radians(max(f['tilt']))
        lift = (1.5 * wind * (1.0 if f['mount'] == 'flush' else 1.5) - 0.9 * dead) * long * short / 4         # kN on one of the four fixings
        if f['mount'] == 'flush' and v['frame'] == 'ready':
            rows = runs(at, f['size'], f['down'], site['az'])
            middle, end = 2 * (n - rows), 4 * rows                           # two neighbours share a rail and its clamp
            each = min(8, max(4, 2 * math.ceil(2 * lift / PULL / 2 - 1e-9)))
            checks.append((f"Изтръгване на една къса релса, {each} винта", 2 * lift, each * PULL, 'kN'))
            for name, code, q, one in ((*READY, middle + end, v['minirail']), ('Средна скоба, алуминий, с болт M8 A2', 'за рамка 30-40 mm', middle, v['clamp_price']),
                                       ('Крайна скоба, алуминий, с болт M8 A2', 'за рамка 30-35 mm', end, v['clamp_price'])):
                if q:
                    ready[name] = {'name': name, 'code': code, 'cost': one, 'q': q + (ready[name]['q'] if name in ready else 0)}
            screws += (middle + end) * each
            continue
        each = max(2, 2 * math.ceil(lift / PULL / 2 - 1e-9))
        checks.append((f"Изтръгване на едно закрепване, {each} винта", lift, each * PULL, 'kN'))
        if f['mount'] == 'flush':
            rows, bar = runs(at, f['size'], f['down'], site['az']), short * 1000 + 20
            hole = [(j, 15, y, 7) for j in (0, 4) for y in [bar * (i + 0.5) / each for i in range(each)]]
            parts += [part('Омега релса', 3, HAT, 'uddu', bar, 2 * n, hole + [(2, 20, 10, (9, 14)), (2, 20, bar - 10, (9, 14))]),
                      part('Средна скоба', 3, (60,), '', 50, 2 * (n - rows), [(0, 30, 25, 9)], INOX), part('Крайна скоба', 3, (20, 35, 25), 'ud', 50, 4 * rows, [(0, 10, 25, 9)], INOX)]
            screws, bolts = screws + 4 * n * each, bolts + 2 * (n + rows)
            continue
        # the heights of the four legs above the roof are the same for every module of the field: its plane and the roof's plane are both flat
        x, y, z = at[0]
        a, fall = math.radians(f['down'] - site['az']), math.tan(math.radians(b['tilt']))
        above = {}
        for u in (AT, -AT):                                                  # front (low), rear
            for w in (SPREAD, -SPREAD):
                pz = z + math.sin(a) * u * short * math.cos(t) + math.cos(a) * w * long
                above[u, w] = (y - u * short * math.sin(t) - b['top'] + abs(pz - b['ridge']) * fall) * 1000
        span, bar, foot = 2 * AT * short * 1000 * math.cos(t), short * 1000 + 50, 90 + 60 * math.ceil(each / 4)
        near = bar * (0.5 - AT * short * 1000 / bar), bar * (0.5 + AT * short * 1000 / bar)
        grip = [(j, 22, p, (9, 20)) for j in (0, 2) for p in near]
        parts.append(part('Носач под панела', 4, RAIL, 'uu', bar, 2 * n, grip + [(1, 25, 12, (9, 18)), (1, 25, bar - 12, (9, 18))]))
        for (u, w), h in above.items():
            size = max(60, 5 * round((h - 45) / 5))                          # from the foot to the rail; the slot takes up an uneven roof
            parts.append(part('Предна стойка' if u > 0 else 'Задна стойка', 3, LEG, 'uu', size, n, [(j, 15, p, (9, 25)) for j in (0, 2) for p in (20, size - 20)]))
        side = side or {'front': above[AT, SPREAD], 'rear': above[-AT, SPREAD], 'span': span, 'rail': bar, 'foot': foot, 'tilt': max(f['tilt'])}
        rise = [(above[-AT, w] - above[AT, w]) / span for w in (SPREAD, -SPREAD)]
        more, tie = [], span + 80
        if len(f['tilt']) > 1:                                               # the rear leg keeps its length and moves to another hole of the base
            low = math.atan(sum(rise) / 2) - math.radians(max(f['tilt']) - min(f['tilt']))
            slant, tall = 2 * AT * short * 1000, sum(above[-AT, w] for w in (SPREAD, -SPREAD)) / 2 - 45
            head = above[AT, SPREAD] - 45 + slant * math.sin(low)
            more = [40 + slant * math.cos(low) - math.sqrt(max(0, tall ** 2 - head ** 2))]
        feet = 4 + 2 * len(more)
        spots = [(1, 25 + i * 12 * (each > 2), p, 7) for i in ((-1, 1) if each > 2 else (0,)) for k in range(math.ceil(each / 4)) for p in (15 + 30 * k, foot - 15 - 30 * k)]
        parts += [part('Пета', 4, FOOT, 'uu', foot, feet * n, [(j, 30, foot / 2, 9) for j in (0, 2)] + spots[:each]),
                  part('Долна връзка', 3, (40, 40), 'u', tie, 2 * n, [(0, 20, p, 9) for p in (40, tie - 40, *more) if 10 < p < tie - 10]),
                  part('Диагонал', 3, (30, 30), 'u', math.hypot(2 * SPREAD * long * 1000, max(above.values()) - 90) + 40, n, [(0, 15, 15, 9)]),
                  part('Крайна скоба', 3, (20, 35, 25), 'ud', 50, 4 * n, [(0, 10, 25, 9)], INOX)]
        parts[-2]['flat']['holes'].append({**parts[-2]['flat']['holes'][0], 'cy': parts[-2]['length'] - 15})
        parts[-2]['pierce'] += 1
        screws, bolts = screws + feet * n * each, bolts + n * (8 + 4 + 4 + 2 + 2 * len(more))
        load = (1.35 * dead + 1.5 * snow * math.cos(t)) * math.cos(t) + 0.9 * wind            # kN/m2 square to the module
        line = load * long / 2                                               # kN/m on one of its two rails
        _, _, moment, second = channel(RAIL, 4)
        area, turn, *_ = channel(LEG, 3)
        reach = 2 * AT * short * 1000                                        # mm between the legs along the rail
        slim = max(above.values()) / turn / math.pi * math.sqrt(130 / E)
        phi = 0.5 * (1 + 0.32 * slim + slim ** 2)                            # buckling class B
        checks += [('Огъване на носача', line * reach ** 2 / 8 / moment, F0, 'MPa'), ('Провисване на носача', 5 / 384 * line / 1.4 * reach ** 4 / E / second, reach / 200, 'mm'),
                   ('Натиск в най-дългата стойка', line * short / 2, min(1, 1 / (phi + math.sqrt(max(0, phi ** 2 - slim ** 2)))) * area * F0 / 1000, 'kN')]
    same = {}
    for p in parts:                                                          # both slopes use many parts of the same size
        if p['q']:
            key = p['name'], p['t'], round(p['length']), str(p['flat']['holes'])
            same[key] = {**p, 'q': p['q'] + (same[key]['q'] if key in same else 0)}
    out = [{**price(p, v), 'mark': f'VK-{i:02}'} for i, p in enumerate(sorted(same.values(), key=lambda p: [x['name'] for x in parts].index(p['name'])), 1)]
    worst = {}
    for c in checks:
        worst[c[0]] = max(worst.get(c[0], c), c, key=lambda q: q[1] / q[2])
    bought = sum(x['cost'] * x['q'] for x in ready.values())
    return {'ready': list(ready.values()), 'bought': bought, 'parts': out, 'side': side, 'screws': screws, 'bolts': bolts, 'cost': bought + sum(p['cost'] * p['q'] for p in out), 'kg': sum(p['kg'] * p['q'] for p in out),
            **{k: sum(p[k] * p['q'] for p in out) for k in ('sheet', 'laser', 'brake')}, 'checks': list(worst.values())}


# ---- electrical boards ----
# The articles are of shop.semo.bg by their codes there; 'a+b' = several articles sold apart. Names and prices are in the database only (v['semo'], see solar_plan.CATALOG);
# without them, and for what the shop does not sell, the cost written here is an estimate.
STEPS = 16, 20, 25, 32, 40, 50, 63, 80, 100, 125, 160, 200, 250, 320, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3200
WIDE = 'BJ13037+BJ13041+BJ13039'                                      # a free standing cabinet 1200 x 2000 x 500 with its plinth and mounting plate, no side panels
BOXES = [(400, 500, 200, 'BJ13002'), (400, 600, 200, 'BJ13031'), (600, 600, 250, 'BJ13097'), (600, 800, 250, 'BJ13096'), (800, 800, 300, 'BJ13117'), (800, 1000, 300, 'BJ13033'),
         (800, 1200, 300, 'BJ13110'), (1000, 1200, 300, 'BJ13044'), (1000, 1400, 300, 'BJ13045'), (1200, 1400, 400, 'BJ13034'), (1200, 2000, 500, WIDE + '+BJ13038'),
         (2400, 2000, 500, f'{WIDE}+{WIDE}+BJ13038'), (3600, 2000, 500, f'{WIDE}+{WIDE}+{WIDE}+BJ13038')]
BREAKERS = (40, 'N111806'), (100, 'N111810'), (160, 'N111812'), (200, 'N111910'), (250, 'N111912'), (400, 'N111969'), (630, 'N111232'), (800, 'N112046')      # 4P, 36 kA
DC_BREAKERS = (125, 'N110194'), (160, 'N110195'), (200, 'N110196'), (225, 'N110197'), (250, 'N110198')                          # 2P, 1500 V DC
CHANGEOVER = (100, '20084'), (125, '20085'), (160, '20086'), (250, '20081'), (400, '20100'), (630, '20148')                    # 4P with motor and controller
TRANSFORMERS = ((100, '17001'), (200, '17002'), (300, '17003'), (400, '17004'), (500, '17005'), (600, '17006'), (800, '17008'), (1000, '17019'), (1500, '17056'),
                (2000, '17057'), (2500, '17059'))
BLOCKS = (250, 'T8008'), (400, 'T8009')
RELAY, METER = 'URNA0345U1', '17334'                                   # the relay is of Schrack (schrack.bg)


def rated(amps):
    return next((s for s in STEPS if s >= amps - 1e-9), STEPS[-1])


def pick(table, amps):
    """(rated current, code) of the smallest article for this current; without a code when the shop has none so big."""
    return next(((top, code) for top, code in table if top >= amps - 1e-9), (amps, ''))


def worth(v, code, cost):
    """(our cost for one, is it a price of the shop)."""
    own = [v['semo'].get(c) for c in code.split('+')]
    return (sum(x['cost'] for x in own), True) if all(own) else (cost, False)


def breaker(amps):
    """(rated current, code, width, height, assumed cost, code of the motor drive, code of the undervoltage release) of a 4P moulded case breaker; the frames 160 / 250 / 630 / 1600 A."""
    size, code = pick(BREAKERS, amps)
    w, h, motor, release = next((s for top, s in ((160, (120, 140, 'N101411', 'N101406')), (250, (140, 170, 'N101430', 'N101425')), (630, (187, 260, 'N101484', '')),
                                                (800, (280, 330, 'N103743', 'N103734')), (1600, (280, 330, '', ''))) if size <= top), (400, 400, '', ''))
    return size, code, w, h, 45 + 1.2 * size, motor, release


def setting(size, amps):
    return f'{size} A' + (f', настроен на {amps} A' if size > amps else '')


def transformers(amps, note=''):
    size, code = pick(TRANSFORMERS, amps)
    return 'TA', f'Токов трансформатор {size}/5 A, клас 0,5{note}', 3, 80, 100, 30, code


def board(key, title, count, items, v):
    """items = [(mark, name, quantity, width, height, our cost for one or None = a row of its own in the list, code)]; width 0 = built into another piece or on the wall of the box.
    Finds the enclosure and puts every piece on its place."""
    for w, h, d, box in BOXES:
        x, y, tall, rails, spots = 40, 40, 0, 1, []
        for mark, _, q, iw, ih, *_ in items:
            for i in range(math.ceil(q) if iw else 0):
                if x + iw > w - 40 and x > 40:
                    x, y, tall, rails = 40, y + tall + 50, 0, rails + 1       # the next rail, with a cable duct above it
                spots.append({'mark': mark + (str(i + 1) if q > 1 else ''), 'x': x, 'y': y, 'w': iw, 'h': ih})
                x, tall = x + iw + 6, max(tall, ih)
        if y + tall + 90 <= h and max(s['x'] + s['w'] for s in spots) <= w - 20:       # 90 mm for the terminals and the glands
            break
    inner = (w - 80) / 1000
    items = [*items, ('', f"Кутия {w} x {h} x {d} mm, IP{66 if h <= 1400 else 55}, метална, с монтажна плоча", 1, 0, 0, 60 + 280 * w * h / 1e6, box),
             ('', 'DIN шина, m', math.ceil(rails * inner), 0, 0, 2, 'T26012'), ('', 'Перфориран канал 60 x 40, m', math.ceil((rails + 1) * inner + 2 * h / 1000), 0, 0, 3, 'T14008'),
             ('', 'Редова клема 4 mm²', 2 * len(spots), 0, 0, 0.5, 'T9001'), ('', 'Шина за нула и земя, 12 отвора', 2, 0, 0, 3, 'T7002'),
             ('', 'Вътрешни проводници, кабелни обувки и надписи', 1, 0, 0, 15 + 3 * len(spots), ''), ('', 'Сглобяване и изпитване, часа', round(2 + 0.2 * len(spots), 1), 0, 0, v['rate'], '')]
    rows = []
    for mark, name, q, _, _, cost, code in items:
        cost, shop = worth(v, code, cost) if cost is not None else (None, False)
        codes = list(dict.fromkeys(code.split('+'))) if code else []
        rows.append({'mark': mark, 'name': name, 'q': q, 'cost': cost, 'shop': shop, 'code': ', '.join(codes), 'type': ', '.join(v['semo'][c]['name'] for c in codes) if shop else ''})
    return {'key': key, 'title': title, 'count': count, 'w': w, 'h': h, 'd': d, 'spots': spots, 'rows': rows, 'cost': sum(r['q'] * r['cost'] for r in rows if r['cost']),
            'shop': sum(r['q'] * r['cost'] for r in rows if r['shop'])}


def boards(lay, v):
    """[board] for the chosen inverters, batteries and modules, one entry for each kind."""
    strings, apart, inside = math.ceil(lay['n'] / v['string']), math.ceil(v['inverters']), v['batteries'] if v['inside'] else 0
    units = [(apart, v['i']['kw'])] * (apart > 0) + [(inside, v['b'].get('inverter', 0))] * (inside > 0)
    each = math.ceil(strings / (apart + inside))
    pairs = math.ceil(each / 2)
    amps = lambda kw: kw * 1000 / (math.sqrt(3) * 400)
    total = rated(1.25 * amps(apart * v['i']['kw'] + v['inside']))
    fuse, code = (30, 'N113261') if v['p']['size'].endswith('1303') else (25, 'N113260')       # 1.5 x the short circuit of a module: 18.6 A for the 210 mm cells, 16 A for the others
    out = [board('dc_board', 'DC табло към инвертор', apart + inside, [
        ('FU', 'Разединител с два държача за предпазители 10x85, 1500 V DC, за един стринг', each, 40, 125, 16, 'N113250+N113250'),
        ('', f'Патронче gPV {fuse} A, 10x85, 1500 V DC', 2 * each, 0, 0, 4, code),
        ('QS', 'Товаров прекъсвач DC 1000 V, 63 A, 4P, за два стринга (един MPPT)', pairs, 72, 90, 80, 'N101765'),
        ('FV', 'Арестер DC тип 1+2, 1200 V, за един MPPT', pairs, 36, 90, 65, 'N111753'),
        ('XT', 'Клема за изравняване на потенциалите 16 mm²', 1, 40, 60, 6, 'T9015'), ('', 'Щуцер MG-16 за соларен кабел', 4 * each, 0, 0, 0.5, 'T13014')], v)]
    if v['batteries'] and not v['inside']:
        high = v['b']['volt'] == 'HV'
        flow = rated(1.25 * v['b']['kw'] * 1000 / (600 if high else 51))
        size, code = pick(DC_BREAKERS, flow) if high else (flow, '')
        out.append(board('dc_battery', 'DC табло към батерия', v['batteries'], [
            ('Q', f"Автоматичен прекъсвач DC {size} A, {'1500' if high else '80'} V, 2P", 1, 105 if flow <= 250 else 140, 170 if flow <= 250 else 260, (45 + 0.6 * flow) * (1.8 if high else 1), code),
            ('', 'Изключвателна бобина 230 V за пожарния бутон', 1, 0, 0, 20, 'N110204' if code else ''), ('', 'Помощен контакт за състоянието', 1, 0, 0, 10, 'N110199' if code else ''),
            ('FU', f'Предпазител gBat {flow} A с основа', 2, 60, 150, 45, ''), ('FV', f"Арестер DC тип 2, {'1200' if high else '80'} V", 1, 54, 90, 55, 'N112892' if high else ''),
            ('', 'Щуцер MG-32', 4, 0, 0, 1, 'T13017'), ('', 'Щуцер MG-20 за управлението', 2, 0, 0, 0.5, 'T13015')], v))

    def outlets(what):
        rows = []
        for i, (count, kw) in enumerate(units):
            need = rated(1.25 * amps(kw))
            size, code, w, h, cost, *_ = breaker(need)
            rows += [('Q' + 'AB'[i], f'Автоматичен прекъсвач {setting(size, need)}, 4P, {what.format(kw=kw)}', count, w, h, cost, code)]
            if 'GRID' in what:
                rows += [('R' + 'AB'[i], 'Дефектнотокова защита тип B с тороид, 300 mA', count, 54, 90, 130, '')]
        return rows

    def block(current):
        size, code = pick(BLOCKS, current)
        return 'XB', f'Разпределителен блок {size} A, 4P' if code else f'Медни шини {current} A, 4P, с изолатори и капак', 1, 292, 185, 80 if code else 0.5 * current, code

    glands = [('', 'Щуцер MG-63 за силов кабел', 2 * (apart + inside) + 2, 0, 0, 3, 'T13020'), ('', 'Щуцер MG-20 за управлението', 6, 0, 0, 0.5, 'T13015')]
    size, code, w, h, cost, motor, release = breaker(total)
    main = f'автоматичен прекъсвач {setting(size, total)}, 4P'
    out.append(board('ac_board', 'Главно AC табло', 1, [
        ('Q0', f'Вход от трафопоста: {main}', 1, w, h, cost, code), ('', 'Моторно задвижване 230 V за входния прекъсвач', 1, 0, 0, 380, motor),
        ('', 'Минималнонапреженов изключвател 230 V, управляван от защитата', 1, 0, 0, 30, release), block(total), *outlets('към инвертор {kw:g} kW (вход GRID)'),
        ('FV', 'Арестер AC тип 1+2, 12,5 kA, 4P', 1, 144, 90, 180, 'N103342'), ('FS', 'Разединител с предпазители 125 A пред арестера', 1, 106, 200, 15, 'DNH1160G'),
        ('', 'Предпазител NH00 125 A', 3, 0, 0, 3, 'DNH00125'), ('PA', 'Мрежов анализатор с Modbus', 1, 96, 96, 210, 'ES200158'), transformers(total),
        ('KU', 'Защита за отделяне от мрежата Schrack URNA0345U1', 1, 106, 90, None, RELAY), ('PW', 'Двупосочен електромер', 1, 72, 90, None, METER),
        ('SF', 'Прекъсвач за собствени нужди C10, 10 kA', 4, 18, 90, 6, 'N100366'), *glands], v))
    if v['batteries']:
        load = rated(1.25 * amps(v['power'] if v['power'] else 1))
        size, code, w, h, cost, *_ = breaker(load)
        switch, swap = pick(CHANGEOVER, load)
        out.append(board('ac_backup', 'Табло за резервирани консуматори', 1, [
            *outlets('от инвертор {kw:g} kW (изход LOAD)'), block(load), ('QM', f'Превключвател 1-0-2 с моторно задвижване {switch} A, 4P: инвертори / мрежа при сервиз', 1, w * 2, h, 2 * cost + 350, swap),
            ('Q1', f'Изход към таблото на халето: автоматичен прекъсвач {setting(size, load)}, 4P', 1, w, h, cost, code), ('FV', 'Арестер AC тип 2, 20 kA, 4P', 1, 72, 90, 90, 'N103357'),
            ('KN', 'Контактор 40 A за заземяване на нулата при работа без мрежа', 1, 72, 90, 60, '31001'), ('HL', 'Лампа зелена: мрежа, батерия', 2, 18, 90, 7, 'N102443'),
            ('HA', 'Лампа червена: авария', 1, 18, 90, 7, 'N102433'), *glands], v))
    size, code, w, h, cost, *_ = breaker(total)
    out.append(board('ac_station', 'Извод в трафопоста', 1, [
        ('Q', f'Автоматичен прекъсвач {setting(size, total)}, 4P', 1, w, h, cost, code), ('', 'Заключване на ръкохватката с катинар', 1, 0, 0, 40, ''), transformers(total),
        ('PW', 'Място за електромера на мрежовия оператор', 1, 180, 260, 45, ''), ('FV', 'Арестер AC тип 1+2, 12,5 kA, 4P', 1, 144, 90, 180, 'N103342'),
        ('FS', 'Разединител с предпазители 125 A пред арестера', 1, 106, 200, 15, 'DNH1160G'), ('', 'Предпазител NH00 125 A', 3, 0, 0, 3, 'DNH00125'),
        ('', 'Щуцер MG-63 за силов кабел', 4, 0, 0, 3, 'T13020')], v))
    out.append(board('network', 'Табло за автоматика и комуникация', 1, [
        ('SF', 'Прекъсвач C6', 3, 18, 90, 5, 'N100094'), ('G1', 'Захранване 24 V DC, 5 A', 1, 66, 126, 60, 'T12001'), ('GB', 'Непрекъсваемо захранване 24 V с батерия', 1, 100, 130, 130, ''),
        ('A1', 'Контролер EMS', 1, 110, 120, None, ''), ('A2', 'Рутер 4G с WiFi', 1, 83, 74, 250, 'EU210330'), ('A3', 'Комутатор, 8 порта', 1, 50, 120, 60, ''),
        ('FV', 'Арестер за RS485 и LAN', 3, 18, 90, 28, ''), ('', 'Щуцер MG-20', 10, 0, 0, 0.5, 'T13015')], v))
    return out
