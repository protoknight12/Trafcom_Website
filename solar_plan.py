"""The planned installation of a site from sites/<name>/plans.json (sites/build_plans.py): which modules, what the battery does hour by hour, everything that
has to be bought and done, and whether the investment pays. build(site, plans, inputs) -> everything the page, the printed business plan and the offer show.
All money is EUR without VAT. The unit costs in COSTS and the values in FIELDS are estimates until a supplier's quote or the client's bills replace them."""
import heapq
import itertools
import math

import numpy as np

import solar_parts

# key: (default, lowest, highest, label, unit, group); a tuple of choices in place of the limits = a select box
# id: what can be chosen. The real models with the supplier's prices are in the database only (app.py: _velev_catalog); these are the examples without them.
# panel: watts, size = the key in plans.json; inverter: kw, volt = its battery side, phases; battery: kwh usable, kw, volt, outdoor, inverter = kW of the inverters inside
# 'semo': {'kind': 'semo', 'items': {code: {name, cost}}} = the articles for the boards (solar_parts.py) with the prices of shop.semo.bg, the relay of schrack.bg
# 'market': {'kind': 'market', 'name', 'hours': [month][clock hour in Bulgaria] €/MWh} = the prices of the exchange (the charts in the monthly reports of ibex.bg,
# whose hours are CET); the exchange keeps the rights on its data, so they are in the database only
CATALOG = {
    '720': {'kind': 'panel', 'name': '720 Wp', 'cost': 93.6, 'watts': 720, 'size': '2384x1303'},
    '600': {'kind': 'panel', 'name': '600 Wp', 'cost': 78, 'watts': 600, 'size': '2382x1134'},
    '50': {'kind': 'inverter', 'name': '50 kW', 'cost': 5550, 'kw': 50, 'volt': 'HV', 'phases': 3},
    '100': {'kind': 'battery', 'name': 'външен шкаф 100 kWh', 'cost': 19000, 'kwh': 100, 'kw': 50, 'volt': 'HV', 'outdoor': True},
}
FIELDS = {
    'kwp': (200, 1, 900, 'Мощност', 'kWp', 'Централа'),
    'panel': ('720', {}, None, 'Панел', '', 'Централа'),
    'where': ('road', {'road': 'халето до пътя', 'river': 'сградата до реката', 'all': 'двете, където е най-добре'}, None, 'Сграда', '', 'Централа'),
    'mount': ('south', {'south': 'на юг, постоянен ъгъл', 'adjust': 'на юг, два ъгъла в годината', 'flush': 'легнали върху покрива'}, None, 'Монтаж', '', 'Централа'),
    'cut': ('no', {'no': 'остават', 'yes': 'отрязани тези, които пречат'}, None, 'Дърветата край реката', '', 'Централа'),
    'inverter': ('50', {}, None, 'Хибриден инвертор', '', 'Централа'),
    'string': (16, 4, 30, 'Панели в един стринг', 'бр', 'Централа'),
    'battery_model': ('100', {}, None, 'Батерия', '', 'Батерия'),
    'batteries': (2, 0, 100, 'Брой батерии', 'бр', 'Батерия'),
    'efficiency': (90, 50, 100, 'КПД заряд и разряд', '%', 'Батерия'),
    'charge_grid': ('yes', {'yes': 'да', 'no': 'не, само от слънцето'}, None, 'Заряд от мрежата', '', 'Батерия'),
    'spare': (50, 0, 100, 'Неприкосновен запас за спиране на тока', '% от батерията', 'Прекъсвания'),
    'critical': (100, 1, 100, 'Дял от товара, който остава включен', '%', 'Прекъсвания'),
    'outages': (0, 0, 1000, 'Спирания в работно време', 'на година', 'Прекъсвания'),
    'outage_h': (2, 0.1, 24, 'Средна продължителност', 'ч', 'Прекъсвания'),
    'outage_cost': (0, 0, 100000, 'Загуба при един час без ток', '€/ч', 'Прекъсвания'),
    'load': (250, 0, 20000, 'Потребление на година', 'MWh', 'Потребление'),
    'peak': (0, 0, 5000, 'Върхова мощност на консуматорите (0 = приета 1,5 x средната)', 'kW', 'Потребление'),
    'days': (5, 1, 7, 'Работни дни в седмицата', 'дни', 'Потребление'),
    'shift_from': (8, 0, 23, 'Начало на смяната', 'ч', 'Потребление'),
    'shift_to': (17, 1, 24, 'Край на смяната', 'ч', 'Потребление'),
    'base': (15, 0, 100, 'Дял, който работи денонощно', '%', 'Потребление'),
    'market': ('own', {'own': 'трите цени отдолу'}, None, 'Борсови цени', '', 'Ток'),
    'price_noon': (0.06, -0.5, 2, 'Борсова цена 9-17 ч', '€/kWh', 'Ток'),
    'price_evening': (0.18, -0.5, 2, 'Борсова цена 17-23 ч', '€/kWh', 'Ток'),
    'price_night': (0.11, -0.5, 2, 'Борсова цена 23-9 ч', '€/kWh', 'Ток'),
    'trader': (0, 0, 1, 'Надбавка на търговеца над цената на БНЕБ', '€/kWh', 'Ток'),
    'grid_fee': (0.07, 0, 1, 'Пренос, достъп до ЕСО, акциз и добавки', '€/kWh', 'Ток'),
    'access': (0, 0, 1000000, 'Такса за предоставена мощност (не намалява)', '€/г.', 'Ток'),
    'reactive': (0, 0, 1000000, 'Спестена надбавка за реактивна енергия', '€/г.', 'Ток'),
    'sell_fee': (0.01, 0, 1, 'Удръжка на търговеца при продажба', '€/kWh', 'Ток'),
    'export': (200, 0, 5000, 'Разрешена мощност към мрежата', 'kW', 'Ток'),
    'frame': ('ready', {'ready': 'готова система: къси релси и скоби', 'own': 'наши детайли: лазер и абкант'}, None, 'Конструкция за легналите панели', '', 'Конструкция'),
    'minirail': (4.2, 0, 1000, 'Готова къса релса', '€/бр', 'Конструкция'),
    'clamp_price': (0.75, 0, 1000, 'Готова скоба с болт', '€/бр', 'Конструкция'),
    'alu': (4.8, 0, 50, 'Алуминиева ламарина 5754', '€/kg', 'Конструкция'),
    'inox': (3.8, 0, 50, 'Неръждаема ламарина 1.4301', '€/kg', 'Конструкция'),
    'waste': (12, 0, 100, 'Отпадък от разкроя', '%', 'Конструкция'),
    'laser': (150, 0, 1000, 'Лазер', '€/ч', 'Конструкция'),
    'brake': (60, 0, 1000, 'Абкант', '€/ч', 'Конструкция'),
    'snow': (1.5, 0, 10, 'Сняг върху земята', 'kN/m²', 'Конструкция'),
    'wind': (0.8, 0, 5, 'Върхов натиск на вятъра', 'kN/m²', 'Конструкция'),
    'markup': (15, 0, 200, 'Надценка върху нашите разходи', '%', 'Инвестиция'),
    'rate': (18, 0, 500, 'Наш разход за човекочас', '€/ч', 'Инвестиция'),
    'reserve': (5, 0, 50, 'Непредвидени', '%', 'Инвестиция'),
    'subsidy': (0, 0, 100, 'Безвъзмездна помощ', '%', 'Инвестиция'),
    'loan': (0, 0, 100, 'Дял с кредит', '%', 'Инвестиция'),
    'interest': (4.5, 0, 50, 'Лихва', '% г.', 'Инвестиция'),
    'loan_years': (7, 1, 25, 'Срок на кредита', 'г.', 'Инвестиция'),
    'years': (20, 5, 30, 'Период на плана', 'г.', 'Инвестиция'),
    'growth': (2, -10, 20, 'Поскъпване на тока', '% г.', 'Инвестиция'),
    'discount': (6, 0, 30, 'Норма на дисконтиране', '%', 'Инвестиция'),
    'upkeep': (1.2, 0, 20, 'Поддръжка и застраховка', '% от инвестицията', 'Инвестиция'),
    'fade': (0.4, 0, 5, 'Спад на панелите', '% г.', 'Инвестиция'),
    'battery_fade': (2, 0, 10, 'Спад на батерията', '% г.', 'Инвестиция'),
    'inverter_life': (12, 1, 40, 'Смяна на инверторите след', 'г.', 'Инвестиция'),
    'battery_life': (15, 1, 40, 'Смяна на батерията след', 'г.', 'Инвестиция'),
}
CHOSEN = {'panel': 'panel', 'inverter': 'inverter', 'battery_model': 'battery'}                       # field: kind in the catalogue
WHOLE = {'batteries', 'string', 'days', 'shift_from', 'shift_to', 'years', 'loan_years', 'inverter_life', 'battery_life'}
SHOW = {'yield': 'Производство и сравнение на монтажа', 'battery': 'Работа на батерията', 'equipment': 'Материали и труд (без цени)', 'parts': 'Детайли на конструкцията и чертежи на таблата', 'prices': 'Цена на всеки ред',
        'compare': 'Сравнение на двете сгради', 'total': 'Обща цена', 'business': 'Бизнес план'}
MOUNTS = {'flush': 'легнали върху покрива', 'south': 'на юг, постоянен ъгъл', 'adjust': 'на юг, два ъгъла'}
SIZES = 0, 1, 2, 3, 4, 6                       # batteries compared, times 50 kWh when one is smaller
PEAK = 1.5                                     # assumed: the highest power over the average of the shift, until it is measured
LEVELS = 20                                    # steps of charge in the battery's day


def fields(catalog):
    """FIELDS with the choices of the catalogue; the labels have our prices, so they are for the admins."""
    def label(m):
        return f"{m['name']} - {m['cost']:,.2f} €".replace(',', ' ').replace('.00 €', ' €') + (f" ({m['cost'] / m['watts']:.3f} €/Wp)" if m['kind'] == 'panel' else f" ({m['cost'] / m['kwh']:.0f} €/kWh)" if m['kind'] == 'battery' else '')
    out = {k: (f[0], {i: label(m) for i, m in catalog.items() if m['kind'] == CHOSEN[k]}, *f[2:]) if k in CHOSEN else f for k, f in FIELDS.items()}
    if 'market' in catalog:                    # the exchange's prices come first when we have them
        f = FIELDS['market']
        out['market'] = ('month', {'month': catalog['market']['name'], **f[1]}, *f[2:])
    return out


def chosen(v, catalog):
    """Clean inputs with the chosen models in p, i, b and what follows from them: inverters (count), battery (usable kWh) and power (kW).
    With a battery the site has to work without the grid: the inverters and the batteries are each as many as the highest power of the consumers (`need`) takes."""
    p, i, b = (catalog[v[k]] for k in CHOSEN)
    average = float(demand(v)[0][v['shift_from']])
    need = max(v['peak'] or PEAK * average, average) * v['critical'] / 100
    least = min(max(1, math.ceil(need / b['kw'] - 1e-9)), FIELDS['batteries'][2])
    v = {**v, 'asked': v.get('asked', v['batteries']), 'batteries': max(v['batteries'], least) if v['batteries'] else 0, 'need': need, 'least': least}
    inside = v['batteries'] * b.get('inverter', 0)
    work = need if v['batteries'] else 0
    count = max(0 if inside else 1, math.ceil((max(v['kwp'] / 1.3, work) - inside) / i['kw'] - 1e-9))
    count = v['rows'].get('inverter', {}).get('q', count)
    return {**v, 'semo': catalog.get('semo', {}).get('items', {}), 'hours': catalog['market']['hours'] if v['market'] == 'month' else None, 'market_name': catalog.get('market', {}).get('name'), 'p': p, 'i': i, 'b': b, 'inverters': count, 'inside': inside, 'battery': v['batteries'] * b['kwh'], 'power': min(v['batteries'] * b['kw'], count * i['kw'] + inside)}


def warnings(v):
    """What does not fit together in the choice `v` = chosen()."""
    i, b, out = v['i'], v['b'], []
    if v['batteries'] and v['inverters'] and i['volt'] != b['volt']:
        out.append('Инверторът и батерията не пасват: едното е високоволтово (HV), другото нисковолтово (LV).')
    if v['inverters'] and i['phases'] == 1:
        out.append('Инверторът е монофазен, а халето е трифазно.')
    if v['inverters'] + (v['batteries'] if v['inside'] else 0) > 10:
        out.append(f"Нужни са {v['inverters']:g} инвертора; обикновено паралелно работят най-много 10. Изберете по-голям.")
    if v['batteries'] > v['asked']:
        out.append(f"Батериите са {v['batteries']} вместо {v['asked']}: толкова са нужни за {v['need']:.0f} kW консуматори.")
    if v['batteries'] and v['power'] < v['need'] - 1e-9:
        out.append(f"Инверторите и батериите дават {v['power']:.0f} kW, а консуматорите искат {v['need']:.0f} kW.")
    if v['batteries'] and not b['outdoor']:
        out.append('Батерията е само за закрито: в цената е добавено помещение.')
    return out


def clean(raw, catalog=CATALOG):
    """The inputs with every missing, unknown or impossible value replaced: numbers inside their limits, choices from their list, rows checked."""
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for key, (default, low, high, *_) in fields(catalog).items():
        v = raw.get(key, default)
        if isinstance(low, dict):
            out[key] = v if isinstance(v, str) and v in low else default
        else:
            v = number(v)
            v = default if v is None else min(max(v, low), high)
            out[key] = int(round(v)) if key in WHOLE else v
    if out['shift_to'] <= out['shift_from']:
        out['shift_to'] = out['shift_from'] + 1
    rows, extra = raw.get('rows'), raw.get('extra')
    out['rows'] = {k: {f: max(0, number(r.get(f))) for f in ('q', 'cost') if number(r.get(f)) is not None}
                   for k, r in (rows.items() if isinstance(rows, dict) else ()) if k in ROW_KEYS and isinstance(r, dict)}
    out['extra'] = [{'name': str(r.get('name') or '')[:200].strip(), 'unit': str(r.get('unit') or 'бр')[:20], 'q': max(0, number(r.get('q')) or 0), 'cost': max(0, number(r.get('cost')) or 0)}
                    for r in (extra if isinstance(extra, list) else [])[:100] if isinstance(r, dict) and str(r.get('name') or '').strip()]
    return out


def number(v):
    try:
        v = float(str(v).replace(',', '.'))
    except ValueError:
        return None
    return v if math.isfinite(v) else None


# ---- modules ----
def layout(plans, v, mount=None):
    """The best mix of at most one field per slope: [(field, [module index, ...])], and its kWh a year. Frames are used only where they give more than `flush`."""
    mount, key, kw = mount or v['mount'], 'cut' if v['cut'] == 'yes' else 'trees', v['p']['watts'] / 1000
    want = max(1, round(v['kwp'] / kw))
    fields = [f for f in plans[v['p']['size']] if v['where'] in ('all', f['building']) and f['mount'] in ('flush', mount)]
    roofs = dict.fromkeys(f['roof'] for f in fields)
    falling = {id(f): sorted(f[key], reverse=True) for f in fields}              # sorted once: joining sorted lists is quick
    mixes = []
    for mix in itertools.product(*[[None] + [f for f in fields if f['roof'] == r] for r in roofs]):
        mix = [f for f in mix if f]
        if mix:
            best = sorted(itertools.chain.from_iterable(falling[id(f)] for f in mix), reverse=True)[:want]
            mixes.append((len(best), sum(best), len(mix), mix))
    full = max(m[0] for m in mixes)
    most = max(m[1] for m in mixes if m[0] == full)
    # the fewest slopes within 1 % of the most energy: a handful of modules on one more roof is not worth its frames and cables
    mix = min((m for m in mixes if m[0] == full and m[1] >= most * 0.99), key=lambda m: (m[2], -m[1]))[3]
    chosen = heapq.nlargest(want, ((y, i, j) for i, f in enumerate(mix) for j, y in enumerate(f[key])))
    parts = [(f, sorted(j for _, i, j in chosen if i == n)) for n, f in enumerate(mix)]
    return {'parts': [p for p in parts if p[1]], 'n': len(chosen), 'want': want, 'kw': kw, 'key': key, 'kwh': sum(c[0] for c in chosen) * kw}


def production(lay):
    """kW of the whole field in [month][kind of day][hour]."""
    out = np.zeros((12, len(lay['parts'][0][0]['day'][0]), 24))
    for f, on in lay['parts']:
        share = sum(f[lay['key']][i] for i in on) * lay['kw'] / (sum(f['trees']) / len(f['trees']))
        months = np.array(f['months'][lay['key']]) / np.array(f['months']['trees'])
        out += np.array(f['day']) * months[:, None, None] * share / 1000
    return out


# ---- electricity ----
MONTH_DAYS = np.array([31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])


def prices(v):
    """(buy, sell) in [month][hour of the day], €/kWh. The trader's addition belongs to the exchange's prices; the three typed ones are what is paid for the energy."""
    market = np.array(v['hours']) / 1000 if v['hours'] else np.array([[v['price_noon'] if 9 <= h < 17 else v['price_evening'] if 17 <= h < 23 else v['price_night'] for h in range(24)]] * 12)
    buy = market + v['grid_fee'] + (v['trader'] if v['hours'] else 0)
    return buy, np.minimum(market - v['sell_fee'], buy)


def market_table(v):
    """[(average, 9-17, 17-23, 23-9)] of the exchange's prices for every month and then for the year, €/MWh; None with the three typed prices."""
    if not v['hours']:
        return None
    hours = np.array(v['hours'])
    hours = np.vstack([hours, np.average(hours, axis=0, weights=MONTH_DAYS)])
    return [[float(x.mean()) for x in (row, row[9:17], row[17:23], np.roll(row, 1)[:10])] for row in hours]


def demand(v):
    """kW in [working day, day off][hour]."""
    base = v['load'] * 1000 * v['base'] / 100 / 8766
    shift = v['load'] * 1000 * (1 - v['base'] / 100) / (365.25 * v['days'] / 7) / (v['shift_to'] - v['shift_from'])
    on = np.array([v['shift_from'] <= h < v['shift_to'] for h in range(24)])
    return np.array([base + on * shift, np.full(24, base)])


def flows(made, v, size, power):
    """A year with a battery of `size` kWh: every kind of day is run from 6:00 to 6:00 with the cheapest use of the battery (it starts and ends empty)."""
    use = demand(v)
    kinds = made.shape[1]
    buy, sell = (p.repeat(2 * kinds, 0) for p in prices(v))                            # a row for every kind of day, like `sun` and `load`
    sun = np.repeat(made.reshape(-1, 24), 2, axis=0)                                   # each day once as a working day, once as a day off
    load = np.tile(use, (12 * kinds, 1))
    days = np.outer(np.repeat(MONTH_DAYS / kinds, kinds), [v['days'] / 7, 1 - v['days'] / 7]).ravel()
    hours = [(h + 6) % 24 for h in range(24)]
    step, eff = size / LEVELS, math.sqrt(v['efficiency'] / 100)
    level = np.arange(LEVELS + 1)
    move = (level[None, :] - level[:, None]) * step                                    # kWh into the battery, [from][to]
    ac = np.where(move > 0, move / eff, move * eff)
    allowed = abs(move) <= max(power, step) + 1e-9 if size else move == 0

    def hour(h):
        """(cost, bought, sold, thrown away) for each day and every move."""
        net = (load[:, h] - sun[:, h])[:, None, None] + ac[None]
        bought, over = np.maximum(net, 0), np.maximum(-net, 0)
        sold = np.where(sell[:, h, None, None] > 0, np.minimum(over, v['export']), 0)
        cost = bought * buy[:, h, None, None] - sold * sell[:, h, None, None] + abs(ac)[None] * 0.002                # a small price on every move, so that the battery does not work for nothing
        bad = ~allowed[None] | ((ac[None] > np.maximum(sun[:, h] - load[:, h], 0)[:, None, None] + 1e-9) & (ac[None] > 0) if v['charge_grid'] == 'no' else False)
        return np.where(bad, np.inf, cost), bought, sold, over - sold
    table = [hour(h) for h in hours]
    value = np.where(level == 0, 0.0, np.inf)[None].repeat(len(sun), 0)
    choice = []
    for cost, *_ in reversed(table):
        total = cost + value[:, None, :]
        choice.append(total.argmin(2))
        value = np.take_along_axis(total, choice[-1][:, :, None], 2)[:, :, 0]
    at, row = np.zeros(len(sun), int), np.arange(len(sun))
    out = dict.fromkeys(('bought', 'sold', 'lost', 'paid', 'earned', 'charged'), 0.0)
    picture = np.zeros((4, 24))                                                        # average kW of a working day: sun, load, battery, grid
    working = np.arange(len(sun)) % 2 == 0
    for h, (_, bought, sold, lost), to in zip(hours, table, reversed(choice)):
        nxt = to[row, at]
        b, s, w, m = bought[row, at, nxt], sold[row, at, nxt], lost[row, at, nxt], ac[at, nxt]
        for key, x in (('bought', b), ('sold', s), ('lost', w), ('paid', b * buy[:, h]), ('earned', s * sell[:, h]), ('charged', np.maximum(move[at, nxt], 0))):
            out[key] += float((x * days).sum())
        for q, x in enumerate((sun[:, h], load[:, h], -m, b - s)):
            picture[q, h] = np.average(x[working], weights=days[working])
        at = nxt
    out['made'], out['load'] = float((sun.sum(1) * days).sum()), float((load.sum(1) * days).sum())
    out['before'] = float(((load * buy).sum(1) * days).sum())
    out['saved'] = out['before'] - out['paid'] + out['earned'] + v['reactive']
    out['fees'] = [out['load'] * v['grid_fee'], out['bought'] * v['grid_fee']]           # the part of `before` and `paid` for the grid, taxes and additions
    out['cycles'] = out['charged'] / size if size else 0
    out['own'] = 1 - (out['sold'] + out['lost']) / out['made'] if out['made'] else 0     # share of the production used on site (with the battery's losses)
    out['cover'] = 1 - out['bought'] / out['load'] if out['load'] else 0
    out['picture'] = picture.round(2).tolist()
    return out


def backup(made, v, size, power):
    """Hours of work without the grid when it stops at an hour of the shift and only the reserve is in the battery: by night (no sun), and the average outage of a working day
    in December, in June and in the whole year; `share` = the part of an outage of `outage_h` hours that is covered. The hours are with the average load; the highest power has to fit (`need`), starting currents are not in it."""
    need = demand(v)[0] * v['critical'] / 100
    work = need[v['shift_from']]
    store, eff = size * v['spare'] / 100, math.sqrt(v['efficiency'] / 100)
    if not size or not work:
        return None
    lasts = np.zeros(made.shape[:2])
    share = 0.0
    starts = range(v['shift_from'], v['shift_to'])
    for start in starts:
        charge, hours, on = np.full(made.shape[:2], store), np.zeros(made.shape[:2]), np.full(made.shape[:2], power >= v['need'] - 1e-9)
        for h in range(start, start + 24):
            net = made[:, :, h % 24] - work                                             # the shift goes on until the battery is empty
            draw = np.maximum(-net, 0) / eff
            part = np.where(on, np.minimum(1, np.divide(charge, draw, out=np.ones_like(draw), where=draw > 0)), 0)
            hours += part
            charge = np.minimum(np.maximum(charge - draw, 0) + np.maximum(net, 0) * eff, size)
            on &= part >= 1
        lasts += hours / len(starts)
        share += float((np.minimum(hours / v['outage_h'], 1).mean(1) * MONTH_DAYS).sum() / MONTH_DAYS.sum()) / len(starts)
    return {'load': work, 'night': store * eff / work if power >= v['need'] - 1e-9 else 0.0, 'december': float(lasts[11].mean()), 'june': float(lasts[5].mean()),
            'year': float((lasts.mean(1) * MONTH_DAYS).sum() / MONTH_DAYS.sum()), 'share': share, 'enough': power >= v['need'] - 1e-9,
            'worth': share * v['outages'] * v['outage_h'] * v['outage_cost']}


# ---- what has to be bought and done: (key, group, name, unit, our cost for one; None = from the hourly rate) ----
COSTS = [
    ('panel', 'Панели и конструкция', 'Фотоволтаичен панел {panel}', 'бр', 0),
    ('frame', 'Панели и конструкция', 'Конструкция за един панел, {mount}: {frame}', 'к-т', 0),
    ('hook', 'Панели и конструкция', 'Самонарезен винт от неръждаема стомана A2 с EPDM шайба към покрива', 'бр', 0.25),
    ('clamp', 'Панели и конструкция', 'Болт M8 A2 с гайка и шайби, при скобите със заземителна шайба', 'бр', 0.45),
    ('inverter', 'Инвертори и батерии', 'Хибриден инвертор {inverter}', 'бр', 0),
    ('battery', 'Инвертори и батерии', 'Батерия {battery}', 'бр', 0),
    ('battery_base', 'Инвертори и батерии', 'Бетонова основа, ограда и защита от удар за батериен шкаф', 'бр', 450),
    ('battery_room', 'Инвертори и батерии', 'Помещение за батериите: отопление, вентилация, пожарогасене', 'к-т', 6000),
    ('shelter', 'Инвертори и батерии', 'Навес и стойки за инверторите и таблата, алуминий и неръждаема стомана', 'к-т', 1400),
    ('dc_board', 'Табла DC', 'DC табло към инвертор: предпазители gPV, товарови прекъсвачи, арестери тип 1+2', 'бр', 0),
    ('dc_battery', 'Табла DC', 'DC табло към батерия: прекъсвач, предпазители, арестер', 'бр', 0),
    ('dc_cable', 'Табла DC', 'Соларен кабел H1Z2Z2-K 1x6 mm², UV устойчив', 'm', 0.95),
    ('mc4', 'Табла DC', 'Конектор MC4, чифт', 'бр', 2.2),
    ('fire_switch', 'Табла DC', 'Аварийно изключване на DC страната при пожар с бутон', 'к-т', 380),
    ('ac_board', 'Табла AC', 'Главно AC табло: моторизиран прекъсвач, изводи към инверторите, арестери тип 1+2, мрежов анализатор', 'бр', 0),
    ('ac_backup', 'Табла AC', 'Табло за резервирани консуматори с превключвател', 'бр', 0),
    ('ac_station', 'Табла AC', 'Табло в трафопоста: извод, прекъсвач, мерене', 'к-т', 0),
    ('ac_change', 'Табла AC', 'Преустройство на таблото НН в трафопоста', 'к-т', 900),
    ('ac_cable', 'Табла AC', 'Кабел от инвертор до главното табло, мед 5x35 mm²', 'm', 19),
    ('ac_main', 'Табла AC', 'Кабел от главното табло до трафопоста, NAYY 4x240 mm²', 'm', 15),
    ('relay', 'Автоматика', 'Защита за отделяне от мрежата Schrack URNA0345U1: напрежение, честота, ROCOF', 'бр', 0),
    ('ems', 'Автоматика', 'Контролер EMS: батерия, ограничаване на износа, работа по борсови цени', 'бр', 1600),
    ('meter', 'Автоматика', 'Двупосочен електромер с токови трансформатори', 'бр', 0),
    ('network', 'Автоматика', 'Табло за автоматика и комуникация: рутер, комутатор, резервно захранване', 'к-т', 0),
    ('weather', 'Автоматика', 'Датчици за слънчево греене и температура на панела', 'к-т', 320),
    ('data_cable', 'Автоматика', 'Кабел за комуникация RS485/LAN, външен', 'm', 1.1),
    ('monitor', 'Автоматика', 'Наблюдение на централата и батерията с аларми, настройка', 'к-т', 500),
    ('tray', 'Кабелни трасета', 'Кабелна скара с капак, горещо поцинкована', 'm', 14),
    ('pipe', 'Кабелни трасета', 'Защитна тръба, UV устойчива', 'm', 2.4),
    ('trench', 'Кабелни трасета', 'Изкоп 0,8 m, пясък, лента, обратен насип и възстановяване', 'm', 18),
    ('earth', 'Заземяване и безопасност', 'Заземител и изравняване на потенциалите', 'к-т', 850),
    ('lightning', 'Заземяване и безопасност', 'Мълниезащита: мачти, проводник, спускане', 'к-т', 2400),
    ('fire', 'Заземяване и безопасност', 'Пожарогасители, датчик за дим, знаци и етикети', 'к-т', 450),
    ('walkway', 'Заземяване и безопасност', 'Пътека за обслужване и осигурително въже на покрива', 'm', 17),
    ('small', 'Заземяване и безопасност', 'Дребни материали: кабелни обувки, превръзки, болтове, маркировка', 'к-т', 1200),
    ('work_roof', 'Труд', 'Монтаж на конструкция и панели', 'ч', None),
    ('work_dc', 'Труд', 'DC окабеляване, конектори и DC табла', 'ч', None),
    ('work_ac', 'Труд', 'Инвертори, батерии, AC табла и кабели', 'ч', None),
    ('work_auto', 'Труд', 'Автоматика: програмиране, настройка и проби', 'ч', None),
    ('work_lead', 'Труд', 'Технически ръководител и безопасност на обекта', 'ч', None),
    ('crane', 'Транспорт и механизация', 'Кран или телескопичен товарач', 'ден', 380),
    ('lift', 'Транспорт и механизация', 'Вишка или скеле', 'ден', 110),
    ('transport', 'Транспорт и механизация', 'Доставка на материалите до обекта', 'к-т', 1500),
    ('travel', 'Транспорт и механизация', 'Път и нощувки на екипа', 'ден', 140),
    ('survey', 'Проект и документи', 'Оглед, заснемане и конструктивно становище за покрива', 'к-т', 1500),
    ('design', 'Проект и документи', 'Технически проект: електро, конструктивна, пожарна безопасност, ПБЗ', 'к-т', 4500),
    ('permits', 'Проект и документи', 'Становище за присъединяване, разрешение за строеж, такси', 'к-т', 2500),
    ('supervision', 'Проект и документи', 'Строителен надзор и авторски надзор', 'к-т', 2200),
    ('tests', 'Проект и документи', 'Измервания, протоколи, 72-часови проби и въвеждане в експлоатация', 'к-т', 1400),
    ('training', 'Проект и документи', 'Екзекутиви, инструкции и обучение', 'к-т', 400),
]
ROW_KEYS = {c[0] for c in COSTS}
HOURS = {'flush': 0.7, 'south': 1.2, 'adjust': 1.4}              # to mount one module with its frame


def equipment(site, lay, v):
    """[{key, group, name, unit, auto, q, cost, price, sum, changed}]; `auto` = the calculated quantity, `price` = what the client pays for one."""
    n = lay['n']
    strings = math.ceil(n / v['string'])
    cabinets, outdoor = v['batteries'], v['b']['outdoor']
    inverters = math.ceil(v['inverters']) + (cabinets if v['inside'] else 0)
    centres = np.array([f['at'][i] for f, on in lay['parts'] for i in on])
    room = float(np.median(centres[:, 0])), max(float(centres[:, 2].max()), -200)         # the inverters stand by the middle of the field, on the side of the yard
    run = float(np.mean(abs(centres[:, 0] - room[0]) + abs(centres[:, 2] - room[1]))) + 10
    station = (abs(room[0] - site['substation'][0]) + abs(room[1] - site['substation'][1])) * 1.1 + 10
    total = (v['inverters'] * v['i']['kw'] + v['inside']) * 1000 / (math.sqrt(3) * 400)
    lines = math.ceil(total / 300)       # 300 A for one NAYY 4x240 in the ground
    long = float(np.ptp(centres[:, 0]))
    frames, boards = solar_parts.frames(site, lay, v), {b['key']: b for b in solar_parts.boards(lay, v)}
    count = {k: b['count'] for k, b in boards.items()}
    roof = sum(HOURS[f['mount']] * len(on) for f, on in lay['parts'])
    mounts = {f['mount'] for f, _ in lay['parts']}
    auto = dict(panel=n, frame=n, hook=frames['screws'], clamp=frames['bolts'], inverter=v['inverters'], battery=cabinets, battery_base=cabinets if outdoor else 0, battery_room=1 if cabinets and not outdoor else 0, shelter=1,
                dc_board=count['dc_board'], dc_battery=count.get('dc_battery', 0), dc_cable=round(strings * run * 2 * 1.1 + n * 1.5, -1), mc4=strings * 3, fire_switch=1,
                ac_board=1, ac_backup=count.get('ac_backup', 0), ac_station=1, ac_change=1, ac_cable=inverters * 15, ac_main=round(station * lines, -1),
                relay=1, ems=1, meter=2, network=1, weather=1, data_cable=round(station + inverters * 10 + cabinets * 10, -1), monitor=1,
                tray=round(long + 20, -1), pipe=round(strings * 5, -1), trench=round(station), earth=1, lightning=1, fire=1, walkway=round(long, -1), small=1,
                work_roof=round(roof), work_dc=round(strings * 4 + inverters * 6), work_ac=inverters * 16 + cabinets * 12 + 90, work_auto=40 + cabinets * 4,
                work_lead=round((roof + strings * 4) / 6), crane=2 + math.ceil(cabinets / 4), lift=math.ceil(n / 25), transport=1, travel=math.ceil(n / 14),
                survey=1, design=1, permits=1, supervision=1, tests=1, training=1)
    cost = {'panel': v['p']['cost'], 'frame': frames['cost'] / n, **{k: b['cost'] for k, b in boards.items()}, 'inverter': v['i']['cost'], 'battery': v['b']['cost'],
            'relay': solar_parts.worth(v, solar_parts.RELAY, 650)[0], 'meter': solar_parts.worth(v, '+'.join([solar_parts.METER] + [solar_parts.transformers(solar_parts.rated(1.25 * total))[-1]] * 3), 240)[0]}
    words = {'panel': v['p']['name'], 'mount': ' и '.join(MOUNTS[m] for m in mounts), 'frame': ' и '.join(t for t, on in (('готови алуминиеви къси релси и скоби', frames['ready']), ('наши детайли от алуминий и неръждаема стомана', frames['parts'])) if on), 'inverter': v['i']['name'], 'battery': v['b']['name']}
    out = []
    for key, group, name, unit, one in COSTS:
        mine = v['rows'].get(key, {})
        out.append({'key': key, 'group': group, 'name': name.format(**words), 'unit': unit, 'auto': auto[key], 'q': mine.get('q', auto[key]),
                    'cost': mine.get('cost', v['rate'] if one is None else cost.get(key, one)), 'changed': 'cost' in mine})
    out += [{'key': '', 'group': 'Добавени', 'name': r['name'], 'unit': r['unit'], 'auto': r['q'], 'q': r['q'], 'cost': r['cost'], 'changed': True} for r in v['extra']]
    spare = sum(r['q'] * r['cost'] for r in out) * v['reserve'] / 100
    if spare:
        out.append({'key': '', 'group': 'Непредвидени', 'name': 'Резерв за непредвидени работи', 'unit': 'к-т', 'auto': 1, 'q': 1, 'cost': spare, 'changed': True})
    for r in out:
        r['cost'] = round(r['cost'], 2)
        r['price'] = round(r['cost'] * (1 + v['markup'] / 100), 2)
        r['sum'], r['own'] = round(r['q'] * r['price'], 2), r['q'] * r['cost']
    return [r for r in out if r['q'] or r['auto']]


# ---- money ----
def irr(cash):
    """The yearly return of the cash flow, None when it never pays back."""
    def worth(r):
        return sum(c / (1 + r) ** i for i, c in enumerate(cash))
    low, high = -0.9, 5.0
    if not (cash[0] < 0 and worth(0) > 0):
        return None
    if worth(high) > 0:
        return high
    for _ in range(80):
        mid = (low + high) / 2
        low, high = (mid, high) if worth(mid) > 0 else (low, mid)
    return low


def finance(v, rows, made, without, with_):
    """The years of the plan. `without` / `with_` = the first year without and with the battery."""
    capex = sum(r['sum'] for r in rows)
    own = capex * (1 - v['subsidy'] / 100)
    again = {k: sum(r['sum'] for r in rows if r['key'] == k) for k in ('inverter', 'battery')}
    debt, i = own * v['loan'] / 100, v['interest'] / 100
    pay = debt * (i / (1 - (1 + i) ** -v['loan_years']) if i else 1 / v['loan_years'])
    sun, store = without['saved'], with_['saved'] - without['saved']
    years, cash, equity, total, energy, spent = [], [-own], [debt - own], -own, 0, own
    age = 0
    for y in range(1, v['years'] + 1):
        grow, age = (1 + v['growth'] / 100) ** (y - 1), age + 1
        income = (sun * (1 - v['fade'] / 100) ** (y - 1) + store * (1 - v['battery_fade'] / 100) ** (age - 1)) * grow
        keep = capex * v['upkeep'] / 100 * 1.02 ** (y - 1)
        swap = 0
        if y % v['inverter_life'] == 0 and y < v['years']:
            swap += again['inverter']
        if y % v['battery_life'] == 0 and y < v['years'] and again['battery']:
            swap += again['battery']
            age = 0
        net = income - keep - swap
        total += net
        loan = pay if y <= v['loan_years'] else 0
        cash.append(net)
        equity.append(net - loan)
        factor = (1 + v['discount'] / 100) ** y
        energy += made * (1 - v['fade'] / 100) ** (y - 1) / factor
        spent += (keep + swap) / factor
        years.append({'year': y, 'income': income, 'keep': keep, 'swap': swap, 'loan': loan, 'net': net - loan, 'total': total})
    pays, left = None, -own
    for y, c in enumerate(cash[1:], 1):
        if left < 0 <= left + c and pays is None:
            pays = y - 1 + -left / c
        left += c
    if left < 0:                            # a late replacement took it all back
        pays = None
    return {'capex': capex, 'own': own, 'debt': debt, 'pay': pay, 'payback': pays, 'irr': irr(cash), 'irr_equity': irr(equity) if debt else None,
            'npv': sum(c / (1 + v['discount'] / 100) ** k for k, c in enumerate(cash)), 'lcoe': spent / energy if energy else None, 'profit': total, 'years': years}


def one_year(made, v, size, power):
    """The year with a battery whose reserve only waits for an outage; what an avoided outage is worth counts as saved."""
    year = flows(made, v, size * (1 - v['spare'] / 100), power)
    year['backup'] = backup(made, v, size, power)
    year['cycles'] = year['charged'] / size if size else 0
    year['saved'] += year['backup']['worth'] if year['backup'] else 0
    return year


def by_month(lay):
    """kWh of the whole field in each month."""
    return [sum(f['months'][lay['key']][m] * sum(f[lay['key']][i] for i in on) * lay['kw'] for f, on in lay['parts']) for m in range(12)]


def others(v):
    """The inputs for a variant next to the chosen one: a quantity typed for the chosen one says nothing about it, but a row that was taken out (0) stays out."""
    return {**v, 'rows': {k: {f: x for f, x in r.items() if f == 'cost' or not x} for k, r in v['rows'].items()}}


PARTS = {'Панели и конструкция': 'roof', 'Инвертори и батерии': 'machines', 'Труд': 'work'}      # groups of COSTS shown on their own in the comparison


def compare(site, plans, v, catalog=CATALOG):
    """The buildings side by side with the same prices, consumption, inverter model and battery: each with the wanted power, then every roof as full as it gets."""
    out = []
    for full in (False, True):
        for where in ('road', 'river', 'all') if full else ('road', 'river'):
            w = {**others(v), 'where': where}
            lay = layout(plans, {**chosen(w, catalog), 'kwp': 1e6 if full else v['kwp']})
            w = chosen({**w, 'kwp': lay['n'] * lay['kw']}, catalog)                    # as many inverters as the modules that fit need
            made = production(lay)
            without, with_ = one_year(made, w, 0, 0), one_year(made, w, w['battery'], w['power'])
            rows, houses = equipment(site, lay, w), [b for k, b in site['buildings'].items() if where in ('all', k)]
            money, clear = finance(w, rows, lay['kwh'], without, with_), layout(plans, {**chosen(w, catalog), 'cut': 'yes'})
            sums = dict.fromkeys((*PARTS.values(), 'rest'), 0)
            for r in rows:
                sums[PARTS.get(r['group'], 'rest')] += r['sum']
            sides = {}
            for f, on in lay['parts']:
                sides[f['roof']] = {'roof': f['roof'], 'n': len(on), 'mount': f['mount'], 'tilt': f['tilt']}
            out.append({'where': where, 'full': full, 'n': lay['n'], 'want': lay['want'], 'kwp': lay['n'] * lay['kw'], 'kwh': lay['kwh'], 'per': lay['kwh'] / lay['n'] / lay['kw'],
                        'area': sum((b['x'][1] - b['x'][0]) * (b['z'][1] - b['z'][0]) / math.cos(math.radians(b['tilt'])) for b in houses),
                        'taken': lay['n'] * math.prod(site['panels'][v['p']['size']]), 'trees': 1 - lay['kwh'] / clear['kwh'] if v['cut'] == 'no' else 0,
                        'months': by_month(lay), 'sides': list(sides.values()), 'inverters': w['inverters'] + (w['batteries'] if w['inside'] else 0), 'year': with_, 'sums': sums, 'money': money})
    for full in (False, True):                                               # the most profit over the period among the variants of the same kind
        max((c for c in out if c['full'] == full), key=lambda c: c['money']['npv'])['best'] = True
    return out


def build(site, plans, v, catalog=CATALOG):
    """Everything for clean inputs `v`."""
    v = chosen(v, catalog)
    lay = layout(plans, v)
    made = production(lay)
    run = lambda size, power: one_year(made, v, size, power)
    without, with_ = run(0, 0), run(v['battery'], v['power'])
    rows, calc = equipment(site, lay, v), others(v)
    mounts = []
    for m in MOUNTS:
        other = lay if m == v['mount'] else layout(plans, v, m)
        w, sun = chosen({**calc, 'batteries': 0}, catalog), production(other)
        year = flows(sun, w, 0, 0)
        mounts.append({'name': MOUNTS[m], 'on': m == v['mount'], 'n': other['n'], 'kwh': other['kwh'], 'per': other['kwh'] / other['n'] / other['kw'],
                       **{k: finance(w, equipment(site, other, w), other['kwh'], year, year)[k] for k in ('capex', 'payback', 'npv')}})
    sizes = []
    for count in sorted({*(max(s * max(1, round(50 / v['b']['kwh'])), v['least']) if s else 0 for s in SIZES), v['batteries']}):
        w = v if count == v['batteries'] else chosen({**calc, 'batteries': count}, catalog)
        size = w['battery']
        year = run(size, w['power']) if size else without
        sizes.append({'size': size, 'count': count, 'on': w is v, 'inverters': w['inverters'], 'power': w['power'], 'cycles': year['cycles'], 'own': year['own'], 'saved': year['saved'], 'backup': year['backup'],
                      **{k: finance(w, equipment(site, lay, w), lay['kwh'], without, year)[k] for k in ('capex', 'payback', 'npv')}})
    top = max(sizes, key=lambda s: s['npv'])
    top['best'] = True
    months = by_month(lay)
    parts = solar_parts.frames(site, lay, v)
    weak = [f'{name}: {value:.1f} при допустими {limit:.1f} {unit}. Конструкцията трябва да се усили.' for name, value, limit, unit in parts['checks'] if value > limit]
    return {'v': v, 'market': market_table(v), 'warnings': warnings(v) + weak, 'frames': parts, 'boards': solar_parts.boards(lay, v), 'layout': lay, 'months': months, 'rows': rows, 'without': without, 'with': with_, 'mounts': mounts, 'sizes': sizes, 'best_size': top['size'], 'compare': compare(site, plans, v, catalog),
            'finance': finance(v, rows, lay['kwh'], without, with_)}
