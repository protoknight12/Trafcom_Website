"""The mounting frames of ВЕЛЕВ as sheet metal parts of our own (laser + press brake) with what they cost us, and the electrical boards with what is
in them. Flask-free; solar_plan.py puts the sums in its list, templates/partials/velev_parts.html draws both.

A preliminary design: the loads are inputs, the roof and its purlins are not measured yet. Dimensions in millimetres."""
import math

from bending import timing

RADIUS, K = 1.0, 0.42                          # inner bend radius in thicknesses, neutral axis
SPEED = {2: 25.0, 3: 12.0}                     # laser on galvanised sheet, m/min (3 mm is assumed)
STEEL = 'S250GD+Z275'
FY = 250.0                                     # MPa
PULL = 0.5                                     # kN one 6.3 mm screw holds in the sheeting (assumed until the roof is seen)
RAIL, LEG, FOOT, HAT = (50, 50, 50), (30, 45, 30), (50, 50, 50), (30, 40, 40, 40, 30)
AT, SPREAD = 0.42, 0.28                        # legs from the middle of the module: share of its short side / of its long side


# ---- sheet metal ----
def part(name, t, outs, dirs, length, q, holes=()):
    """One part: `outs` = outside dimensions of its flanges, `dirs` = u / d for every bend of 90 degrees, holes = (flange, from its first outside
    corner, along the length, diameter or (across, along)). `flat` has the shape _flashing_dxf() in app.py writes."""
    loss = 2 * (RADIUS * t + t) - math.pi / 2 * (RADIUS + K) * t if dirs else 0
    width = sum(outs) - loss * len(dirs)
    start = [sum(outs[:j]) - loss * j for j in range(len(outs))]
    cut = [{'kind': 'rect', 'cx': start[j] + u, 'cy': y, 'w': d[0], 'h': d[1]} if isinstance(d, tuple) else {'kind': 'circle', 'cx': start[j] + u, 'cy': y, 'd': d}
           for j, u, y, d in holes]
    lines = [start[j + 1] + loss / 2 for j in range(len(dirs))]
    around = 2 * (width + length) + sum(2 * (h['w'] + h['h']) if h['kind'] == 'rect' else math.pi * h['d'] for h in cut)
    return {'name': name, 't': t, 'outs': outs, 'length': length, 'width': width, 'q': q, 'bends': len(dirs), 'kg': (width * length) * t * 7.85e-6, 'cut': around / 1000, 'pierce': 1 + len(cut),
            'flat': {'length': length, 'contour': [(0, 0), (width, 0), (width, length), (0, length)], 'holes': cut,
                     'bends': [{'line': x, 'line_end': x, 'dir': {'u': 'up', 'd': 'down'}[d], 'angle': 90, 'radius': RADIUS * t, 'y0': 0, 'y1': length} for x, d in zip(lines, dirs)]}}


def price(p, v):
    """Our cost of one part: sheet with the waste, laser (30 % on top of the cutting for moves and loading), press brake with a share of its setting."""
    bend = timing.estimate(p['bends'], 0, 0)
    p['sheet'] = p['kg'] * (1 + v['waste'] / 100) * v['steel']
    p['laser'] = (p['cut'] / SPEED[p['t']] * 1.3 + p['pierce'] * 0.5 / 60) * v['laser'] / 60
    p['brake'] = (bend['per_part_min'] + bend['batch_setup_min'] / p['q']) * v['brake'] / 60
    p['cost'] = p['sheet'] + p['laser'] + p['brake']
    return p


def channel(outs, t):
    """(area, smallest radius of gyration, resistance moment for loads on the web) of a U profile, thin walls."""
    a, b = outs[0] - t / 2, outs[1] - t
    area = (2 * a + b) * t
    e = 2 * a * t * a / 2 / area                                             # centre of gravity from the web
    across = 2 * (t * a ** 3 / 12 + a * t * (a / 2 - e) ** 2) + b * t * e ** 2      # bending that opens or closes the flanges' ends
    along = t * b ** 3 / 12 + 2 * a * t * (b / 2) ** 2
    return area, math.sqrt(min(across, along) / area), across / (a - e)


def runs(at, size, down, az):
    """Modules without a neighbour on one side of their row = the number of unbroken rows."""
    a, step = math.radians(down - az), size[1] + 0.02
    dx, dz = -math.sin(a) * step, math.cos(a) * step
    taken = {(round(x * 5), round(z * 5)) for x, _, z in at}
    near = lambda x, z: any((round(x * 5) + i, round(z * 5) + j) in taken for i in (-1, 0, 1) for j in (-1, 0, 1))
    return sum(not near(x + dx, z + dz) for x, _, z in at)


def frames(site, lay, v):
    """{parts, screws, bolts, cost, kg, checks: [(what, value, limit, unit)]} for all modules of the layout."""
    parts, screws, bolts, checks, side = [], 0, 0, [], None
    long, short = site['panels'][v['p']['size']]
    snow, wind, dead = 0.8 * v['snow'], v['wind'], 0.16                      # kN/m2: snow on the slope, peak wind pressure, module with its frame
    for f, on in lay['parts']:
        n, at, b, t = len(on), [f['at'][i] for i in on], site['buildings'][f['building']], math.radians(max(f['tilt']))
        lift = (1.5 * wind * (1.0 if f['mount'] == 'flush' else 1.5) - 0.9 * dead) * long * short / 4         # kN on one of the four fixings
        each = max(2, 2 * math.ceil(lift / PULL / 2 - 1e-9))
        checks.append((f"Изтръгване на едно закрепване, {each} винта", lift, each * PULL, 'kN'))
        if f['mount'] == 'flush':
            rows, bar = runs(at, f['size'], f['down'], site['az']), short * 1000 + 20
            hole = [(j, 15, y, 7) for j in (0, 4) for y in [bar * (i + 0.5) / each for i in range(each)]]
            parts += [part('Омега релса', 2, HAT, 'uddu', bar, 2 * n, hole + [(2, 20, 10, (9, 14)), (2, 20, bar - 10, (9, 14))]),
                      part('Средна скоба', 3, (60,), '', 50, 2 * (n - rows), [(0, 30, 25, 9)]), part('Крайна скоба', 3, (20, 35, 25), 'ud', 50, 4 * rows, [(0, 10, 25, 9)])]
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
        parts.append(part('Носач под панела', 2, RAIL, 'uu', bar, 2 * n, grip + [(1, 25, 12, (9, 18)), (1, 25, bar - 12, (9, 18))]))
        for (u, w), h in above.items():
            size = max(60, 5 * round((h - 45) / 5))                          # from the foot to the rail; the slot takes up an uneven roof
            parts.append(part('Предна стойка' if u > 0 else 'Задна стойка', 2, LEG, 'uu', size, n, [(j, 15, p, (9, 25)) for j in (0, 2) for p in (20, size - 20)]))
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
        parts += [part('Пета', 3, FOOT, 'uu', foot, feet * n, [(j, 30, foot / 2, 9) for j in (0, 2)] + spots[:each]),
                  part('Долна връзка', 2, (40, 40), 'u', tie, 2 * n, [(0, 20, p, 9) for p in (40, tie - 40, *more) if 10 < p < tie - 10]),
                  part('Диагонал', 2, (30, 30), 'u', math.hypot(2 * SPREAD * long * 1000, max(above.values()) - 90) + 40, n, [(0, 15, 15, 9)]),
                  part('Крайна скоба', 3, (20, 35, 25), 'ud', 50, 4 * n, [(0, 10, 25, 9)])]
        parts[-2]['flat']['holes'].append({**parts[-2]['flat']['holes'][0], 'cy': parts[-2]['length'] - 15})
        parts[-2]['pierce'] += 1
        screws, bolts = screws + feet * n * each, bolts + n * (8 + 4 + 4 + 2 + 2 * len(more))
        load = (1.35 * dead + 1.5 * snow * math.cos(t)) * math.cos(t) + 0.9 * wind            # kN/m2 square to the module
        line = load * long / 2                                               # kN/m on one of its two rails
        _, _, moment = channel(RAIL, 2)
        area, turn, _ = channel(LEG, 2)
        slim = max(above.values()) / turn / (93.9 * math.sqrt(235 / FY))
        phi = 0.5 * (1 + 0.49 * (slim - 0.2) + slim ** 2)
        checks += [('Огъване на носача', line * (2 * AT * short) ** 2 / 8 * 1e6 / moment, FY, 'MPa'),
                   ('Натиск в най-дългата стойка', line * short / 2, min(1, 1 / (phi + math.sqrt(max(0, phi ** 2 - slim ** 2)))) * area * FY / 1000, 'kN')]
    same = {}
    for p in parts:                                                          # both slopes use many parts of the same size
        if p['q']:
            key = p['name'], p['t'], round(p['length']), str(p['flat']['holes'])
            same[key] = {**p, 'q': p['q'] + (same[key]['q'] if key in same else 0)}
    out = [{**price(p, v), 'mark': f'VK-{i:02}'} for i, p in enumerate(sorted(same.values(), key=lambda p: [x['name'] for x in parts].index(p['name'])), 1)]
    worst = {}
    for c in checks:
        worst[c[0]] = max(worst.get(c[0], c), c, key=lambda q: q[1] / q[2])
    return {'parts': out, 'side': side, 'screws': screws, 'bolts': bolts, 'cost': sum(p['cost'] * p['q'] for p in out), 'kg': sum(p['kg'] * p['q'] for p in out),
            **{k: sum(p[k] * p['q'] for p in out) for k in ('sheet', 'laser', 'brake')}, 'checks': list(worst.values())}


# ---- electrical boards ----
STEPS = 16, 20, 25, 32, 40, 50, 63, 80, 100, 125, 160, 200, 250, 320, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3200
BOXES = [(w, h, d) for w, h, d in ((400, 500, 200), (400, 600, 200), (600, 600, 200), (600, 800, 250), (800, 800, 250), (800, 1000, 300), (800, 1200, 300), (800, 1600, 400),
                                   (1000, 1800, 400), (1200, 2000, 400), (1600, 2000, 400), (2400, 2000, 400), (3600, 2000, 400))]


def rated(amps):
    return next((s for s in STEPS if s >= amps - 1e-9), STEPS[-1])


def breaker(amps, poles=4):
    """(width, height, our cost) of a moulded case breaker, assumed; the usual frames 160 / 250 / 630 / 1600 A."""
    w, h = next((s for top, s in ((160, (90, 140)), (250, (105, 170)), (630, (140, 260)), (1600, (210, 330))) if amps <= top), (300, 400))
    return w * poles / 3, h, 45 + 0.9 * amps * poles / 3


def board(key, title, count, place, items, v):
    """items = [(mark, name, quantity, width, height, our cost for one or None = a row of its own in the list)]. Finds the enclosure and puts every piece on its place."""
    for w, h, d in BOXES:
        x, y, tall, spots = 40, 40, 0, []
        for mark, _, q, iw, ih, _ in items:
            for i in range(math.ceil(q)):
                if x + iw > w - 40 and x > 40:
                    x, y, tall = 40, y + tall + 50, 0                        # the next rail, with a cable duct above it
                spots.append({'mark': mark + (str(i + 1) if q > 1 else ''), 'x': x, 'y': y, 'w': iw, 'h': ih})
                x, tall = x + iw + 6, max(tall, ih)
        if y + tall + 90 <= h and max(s['x'] + s['w'] for s in spots) <= w - 20:       # 90 mm for the terminals and the glands
            break
    rows = [{'mark': m, 'name': n, 'q': q, 'cost': c} for m, n, q, _, _, c in items]
    rows += [{'mark': '', 'name': f'Кутия {w} x {h} x {d} mm, {place}, с монтажна плоча', 'q': 1, 'cost': 60 + 280 * w * h / 1e6},
             {'mark': '', 'name': 'Клеми, шини, канали, щуцери и надписи', 'q': 1, 'cost': 25 + 4 * len(spots)},
             {'mark': '', 'name': 'Сглобяване и изпитване, часа', 'q': round(2 + 0.2 * len(spots), 1), 'cost': v['rate']}]
    return {'key': key, 'title': title, 'count': count, 'w': w, 'h': h, 'd': d, 'spots': spots, 'rows': rows, 'cost': sum(r['q'] * r['cost'] for r in rows if r['cost'])}


def boards(lay, v):
    """[board] for the chosen inverters, batteries and modules, one entry for each kind."""
    strings, apart, inside = math.ceil(lay['n'] / v['string']), math.ceil(v['inverters']), v['batteries'] if v['inside'] else 0
    units = [(apart, v['i']['kw'])] * (apart > 0) + [(inside, v['b'].get('inverter', 0))] * (inside > 0)
    each = math.ceil(strings / (apart + inside))
    short = 18.6 if v['p']['size'].endswith('1303') else 16.0                # A, short circuit of the 210 mm / the narrower modules
    fuse, amps = rated(1.5 * short), lambda kw: kw * 1000 / (math.sqrt(3) * 400)
    total = rated(1.25 * amps(apart * v['i']['kw'] + v['inside']))
    out = [board('dc_board', 'DC табло към инвертор', apart + inside, 'IP65 за открито', [
        ('FU', f'Разединител с два предпазителя gPV {fuse} A, 1000 V DC, за един стринг', each, 36, 90, 16),
        ('QS', 'Товаров прекъсвач DC 1000 V, 63 A, за два стринга (един MPPT)', math.ceil(each / 2), 72, 90, 38),
        ('FV', 'Арестер DC тип 1+2, 1000 V, за един MPPT', math.ceil(each / 2), 54, 90, 48),
        ('XT', 'Клема за изравняване на потенциалите 16 mm²', 1, 40, 60, 6)], v)]
    if v['batteries'] and not v['inside']:
        volts = 600 if v['b']['volt'] == 'HV' else 51
        flow = rated(1.25 * v['b']['kw'] * 1000 / volts)
        w, h, cost = breaker(flow, 2)
        out.append(board('dc_battery', 'DC табло към батерия', v['batteries'], 'IP65 за открито' if v['b']['outdoor'] else 'IP54', [
            ('Q', f"Автоматичен прекъсвач DC {flow} A, {'1000' if volts > 100 else '80'} V, 2P", 1, w, h, cost * (1.8 if volts > 100 else 1)),
            ('FU', f'Предпазител gBat {flow} A с основа', 2, 60, 150, 45),
            ('FV', 'Арестер DC тип 2', 1, 54, 90, 55), ('KM', 'Помощен контакт и изключвателна бобина за пожарния бутон', 1, 18, 90, 35)], v))
    w, h, cost = breaker(total)
    lines = []
    for i, (count, kw) in enumerate(units):
        size = rated(1.25 * amps(kw))
        a, b, one = breaker(size)
        lines += [('Q' + 'AB'[i], f'Автоматичен прекъсвач {size} A, 4P, към инвертор {kw:g} kW (вход GRID)', count, a, b, one),
                  ('R' + 'AB'[i], 'Дефектнотокова защита тип B с тороид, 300 mA', count, 54, 90, 130)]
    out.append(board('ac_board', 'Главно AC табло', 1, 'IP54', [
        ('Q0', f'Вход от трафопоста: автоматичен прекъсвач {total} A, 4P, с моторно задвижване', 1, w, h, cost + 380), *lines,
        ('FV', 'Арестер AC тип 1+2, 4P, с предпазители 125 A', 1, 120, 120, 190), ('PA', f'Мрежов анализатор с три токови трансформатора {total}/5 A', 1, 96, 96, 210),
        ('KU', 'Защита за отделяне от мрежата: напрежение, честота, ROCOF', 1, 72, 90, None), ('PW', 'Двупосочен електромер', 1, 126, 90, None),
        ('SF', 'Прекъсвачи за собствени нужди 10 A', 4, 18, 90, 6)], v))
    if v['batteries']:
        load = rated(1.25 * amps(v['power'] if v['power'] else 1))
        w, h, cost = breaker(load)
        many = []
        for i, (count, kw) in enumerate(units):
            size = rated(1.25 * amps(kw))
            a, b, one = breaker(size)
            many.append(('Q' + 'AB'[i], f'Автоматичен прекъсвач {size} A, 4P, от инвертор {kw:g} kW (изход LOAD)', count, a, b, one))
        out.append(board('ac_backup', 'Табло за резервирани консуматори', 1, 'IP54', [
            *many, ('QM', f'Превключвател 1-0-2 с моторно задвижване {load} A: инвертори / мрежа при сервиз', 1, w * 2, h, 2 * cost + 350),
            ('Q1', f'Изход към таблото на халето: автоматичен прекъсвач {load} A, 4P', 1, w, h, cost), ('FV', 'Арестер AC тип 2, 4P', 1, 72, 90, 70),
            ('KN', 'Контактор за заземяване на нулата при работа без мрежа', 1, 72, 90, 60), ('HL', 'Лампи: мрежа, батерия, авария', 3, 30, 60, 5)], v))
    w, h, cost = breaker(total)
    out.append(board('ac_station', 'Извод в трафопоста', 1, 'IP54', [
        ('Q', f'Автоматичен прекъсвач {total} A, 4P, със заключване', 1, w, h, cost + 60), ('TA', f'Токови трансформатори {total}/5 A, клас 0,5S', 3, 80, 100, 30),
        ('PW', 'Място за електромера на мрежовия оператор', 1, 180, 260, 45), ('FV', 'Арестер AC тип 1+2, 4P', 1, 72, 90, 150)], v))
    out.append(board('network', 'Табло за автоматика и комуникация', 1, 'IP54', [
        ('SF', 'Прекъсвач 6 A', 3, 18, 90, 6), ('G1', 'Захранване 24 V DC, 5 A', 1, 60, 120, 45), ('GB', 'Непрекъсваемо захранване 24 V с батерия', 1, 100, 130, 130),
        ('A1', 'Контролер EMS', 1, 110, 120, None), ('A2', 'Рутер 4G', 1, 60, 110, 110), ('A3', 'Комутатор, 8 порта', 1, 50, 120, 60), ('FV', 'Арестер за RS485 и LAN', 3, 18, 90, 28)], v))
    return out
