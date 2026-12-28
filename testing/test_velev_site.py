"""The planned site ВЕЛЕВ (sites/velev/): its files belong together, the sums add up, and only admins and chosen users see it."""
import json
import math
import io
import os
import re
import struct
import tempfile
import zipfile

os.environ['SECRET_KEY'] = 'test-secret-key-not-for-production'
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 'velev.db').replace('\\', '/')

import ezdxf
from flask import url_for

import solar_parts
import solar_plan
import solar_site
import solar_views
from app import SOLAR_CLIENT_ENDPOINTS, EditableText, Offer, User, _horizon, _velev_catalog, _velev_plans, app, db

FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'sites', 'velev')
SITE = solar_site.Site(os.path.join(FOLDER, 'site.json'))


def test_every_module_lies_whole_on_its_roof_away_from_the_light_sheets():
    with open(os.path.join(FOLDER, 'plans.json')) as f:
        plans = json.load(f)
    roofs = {r['id']: r for r in SITE.data['roofs']}
    assert set(plans) == set(SITE.data['panels']) and all(m['size'] in plans for m in solar_plan.CATALOG.values() if m['kind'] == 'panel')
    for f in sum(plans.values(), []):
        a, (l, w) = math.radians(f['down'] - SITE.az), f['size']
        for t in map(math.radians, f['tilt']):
            for x, y, z in f['at']:
                for i, j in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
                    u, v = i * l / 2 * math.cos(t), j * w / 2
                    px, pz = x + math.cos(a) * u - math.sin(a) * v, z + math.sin(a) * u + math.cos(a) * v
                    xs, zs = zip(*roofs[f['roof']]['poly'])
                    assert min(xs) <= px <= max(xs) and min(zs) <= pz <= max(zs), (f['roof'], f['mount'])
                    assert y - i * l / 2 * math.sin(t) > SITE.height(f['roof'], px, pz) + 0.05, (f['roof'], f['mount'], f['tilt'])
                    assert not any(k[0] + 0.02 < px < k[1] - 0.02 and k[2] + 0.02 < pz < k[3] - 0.02 for k in SITE.data['keep_out'])
        assert len(f['at']) == len(f['trees']) == len(f['cut']) and all(p <= q + 0.11 for p, q in zip(f['trees'], f['cut']))
        assert all(600 < v < 1300 for v in f['cut']) and abs(sum(f['months']['cut']) - 1) < 0.001


def test_only_the_trees_in_the_way_are_felled():
    d = SITE.data
    fell = [d['trees'][i] for i in d['fell']]
    assert len(fell) == 15 and all(0 < z < 12 for _, z, *_ in fell)          # the row along the river; the yard, the street and the rows behind it stay
    with open(os.path.join(FOLDER, 'plans.json')) as f:
        plans = json.load(f)
    for f in plans['2384x1303']:
        if f['roof'] == 'sw' and f['mount'] == 'flush':
            assert 0.03 < 1 - sum(f['trees']) / sum(f['cut']) < 0.1
        if f['building'] == 'road':
            assert abs(sum(f['trees']) - sum(f['cut'])) < 0.001 * sum(f['cut'])
    with open(os.path.join(FOLDER, 'velev.glb'), 'rb') as f:
        f.seek(12)
        names = [n['name'] for n in json.loads(f.read(struct.unpack('<II', f.read(8))[0]))['nodes']]
    assert sum(n.startswith('Дърво за отсичане') for n in names) == 1 and sum(n.startswith('Дърво') for n in names) == 2


def test_model_has_the_roofs_of_the_site_data():
    with open(os.path.join(FOLDER, 'velev.glb'), 'rb') as f:
        f.seek(12)
        g = json.loads(f.read(struct.unpack('<II', f.read(8))[0]))
    node = next(n for n in g['nodes'] if n['name'].startswith('Покрив'))
    acc = [g['accessors'][p['attributes']['POSITION']] for p in g['meshes'][node['mesh']]['primitives']]
    corners = [c for r in SITE.corners.values() for c in r]
    for axis in range(3):
        assert abs(max(a['max'][axis] for a in acc) - max(c[axis] for c in corners)) < 0.02


WEAK = {'kind': 'battery', 'name': 'weak', 'cost': 1, 'kwh': 100, 'kw': 10, 'volt': 'LV', 'outdoor': False}
MODELS = {**solar_plan.CATALOG, 'weak': WEAK, 'whole': {**WEAK, 'name': 'whole', 'kw': 50, 'volt': 'HV', 'outdoor': True, 'inverter': 50}}


def plan(**inputs):
    with open(os.path.join(FOLDER, 'plans.json')) as f:
        v = solar_plan.clean(inputs, MODELS)
        return v, solar_plan.build(SITE.data, json.load(f), v, MODELS)


def test_the_electricity_adds_up():
    v, r = plan(batteries=2, spare=0)
    for year, size in ((r['without'], 0), (r['with'], 200)):
        lost = year['charged'] * (1 / math.sqrt(0.9) - math.sqrt(0.9))
        assert abs(year['made'] + year['bought'] - year['load'] - year['sold'] - year['lost'] - lost) < 1
        assert abs(year['load'] - 250000) < 500 and abs(year['made'] - r['layout']['kwh']) < r['layout']['kwh'] * 0.01
    assert r['with']['saved'] >= r['without']['saved']                       # the battery is used only where it helps
    flat = plan(batteries=2, price_noon=0.1, price_evening=0.1, price_night=0.1, load=0)[1]
    assert flat['with']['cycles'] == 0                                      # nothing to gain with one price and no consumption
    sun_only = plan(charge_grid='no', load=2000)[1]['with']
    assert sun_only['charged'] < r['with']['charged']
    assert plan(export=0, batteries=0)[1]['without']['sold'] == 0


def test_the_prices_of_the_exchange():
    """Made-up prices: the real ones are in the database only."""
    three = [60] * 9 + [40] * 8 + [180] * 6 + [60]
    v, own = plan(price_noon=0.04, price_evening=0.18, price_night=0.06)
    assert own['market'] is None and 'month' not in solar_plan.fields(MODELS)['market'][1]

    def with_market(hours, **inputs):
        models = {**MODELS, 'market': {'kind': 'market', 'name': 'test', 'hours': hours}}
        w = solar_plan.clean(inputs, models)
        with open(os.path.join(FOLDER, 'plans.json')) as f:
            return w, solar_plan.build(SITE.data, json.load(f), w, models)
    w, same = with_market([three] * 12)
    assert w['market'] == 'month' and v['market'] == 'own'                  # used as soon as they are there
    assert all(abs(same['with'][k] - own['with'][k]) < 0.01 for k in ('saved', 'bought', 'sold', 'before', 'cycles'))        # the same prices, the same money
    assert [round(x) for x in same['market'][12]] == [round(sum(three) / 24), 40, 180, 60] and len(same['market']) == 13
    summer = with_market([[p * (2 if m in (5, 6) else 1) for p in three] for m in range(12)], batteries=0, load=0)[1]['without']
    plain = with_market([three] * 12, batteries=0, load=0)[1]['without']
    assert abs(summer['sold'] - plain['sold']) < 0.01 and 1.2 < summer['earned'] / plain['earned'] < 1.9                      # dear months count only for their own sun
    below = with_market([[-10] * 24] + [three] * 11, batteries=0, load=0)[1]['without']
    assert below['lost'] > 0 and below['earned'] < plain['earned']           # nothing is sold below zero
    assert with_market([three] * 12, market='own')[1]['market'] is None


def test_the_bill():
    with open(os.path.join(FOLDER, 'plans.json')) as f:
        plans = json.load(f)
    models = {**MODELS, 'market': {'kind': 'market', 'name': 'test', 'hours': [[100] * 24] * 12}}
    def year(**inputs):
        return solar_plan.build(SITE.data, plans, solar_plan.clean({'grid_fee': 0.02, 'batteries': 0, **inputs}, models), models)['without']
    a, b, c = year(), year(trader=0.03), year(reactive=500, access=900)
    assert abs(a['fees'][0] - a['load'] * 0.02) < 0.01 and abs(a['fees'][1] - a['bought'] * 0.02) < 0.01
    assert abs(b['saved'] - a['saved'] - (a['load'] - a['bought']) * 0.03) < 0.01 and abs(b['earned'] - a['earned']) < 0.01      # only what is not bought any more
    assert abs(c['saved'] - a['saved'] - 500) < 0.01                         # the charge for the power does not change
    assert abs(year(market='own', trader=0.03)['saved'] - year(market='own')['saved']) < 0.01


def test_the_drawings_have_every_module_on_its_roof():
    for inputs in ({'where': 'river', 'mount': 'flush', 'kwp': 240}, {'where': 'all', 'mount': 'south', 'kwp': 900}, {'where': 'road', 'mount': 'adjust'}):
        lay = plan(**inputs)[1]['layout']
        d = solar_views.views(SITE.data, lay)
        assert len(d['plans']) == len({f['building'] for f, _ in lay['parts']})
        for drawings in ([d['iso']], d['plans']):
            assert sum(s.count(f'fill="{solar_views.PANEL}"') for s in drawings) == lay['n']
            for s in drawings:
                width, high = map(float, re.search(r'viewBox="0 0 (\S+) (\S+)"', s).groups())
                xy = [tuple(map(float, p.split(','))) for group in re.findall(r'points="([^"]+)"', s) for p in group.split()]
                assert all(0 <= x <= width and 0 <= y <= high for x, y in xy), inputs
        for roof, corners in solar_views.modules(SITE.data, lay):
            assert all(y > SITE.height(roof, x, z) for x, y, z in corners)


def test_an_outage():
    use = dict(batteries=2, load=250, base=15, peak=1)                       # peak below the average: the average counts, 95 kW
    half, full = plan(**use, spare=50)[1]['with'], plan(**use, spare=100)[1]['with']
    b = half['backup']
    assert abs(b['night'] - 100 * math.sqrt(0.9) / b['load']) < 1e-9 and b['night'] < b['december'] < b['year'] < b['june']
    assert full['cycles'] == 0 and abs(full['backup']['night'] - 2 * b['night']) < 1e-9 and half['cycles'] > 0
    paid = plan(**use, outages=10, outage_h=1, outage_cost=100)[1]['with']
    assert abs(paid['saved'] - half['saved'] - paid['backup']['share'] * 1000) < 0.01 and 0.9 < paid['backup']['share'] < 1.001
    weak = plan(**use, rows={'inverter': {'q': 1}})[1]['with']['backup']      # 50 kW
    assert not weak['enough'] and weak['share'] == weak['night'] == 0
    assert plan(batteries=0)[1]['with']['backup'] is None


def test_the_batteries_and_inverters_carry_the_consumers():
    for change in ({'peak': 300}, {'peak': 300, 'battery_model': 'whole'}, {'peak': 0}, {'peak': 300, 'critical': 50}, {'peak': 1}):
        v, r = plan(batteries=1, load=250, **change)
        v, b = r['v'], r['with']['backup']
        assert v['power'] >= v['need'] >= b['load'] - 1e-9 and b['enough'] and v['inverters'] * v['i']['kw'] + v['inside'] >= v['need']
        assert all(s['power'] >= v['need'] for s in r['sizes'] if s['count']) and any(s['count'] == 0 for s in r['sizes'])
        assert (v['batteries'] - 1) * v['b']['kw'] < v['need'] or v['batteries'] == 1                 # not more than it takes
        assert any('вместо 1' in w for w in r['warnings']) == (v['batteries'] > 1)
    assert plan(batteries=1, peak=300)[1]['v']['batteries'] == 6 and plan(batteries=0, peak=300)[1]['v']['batteries'] == 0
    short = plan(batteries=1, peak=300, rows={'inverter': {'q': 2}})[1]                              # a typed count is kept, with a warning
    assert not short['with']['backup']['enough'] and any('искат 300 kW' in w for w in short['warnings'])


def test_the_models_of_the_price_list():
    def count(r):
        return {x['key']: x['q'] for x in r['rows']}
    whole = plan(battery_model='whole', batteries=2, peak=1)[1]
    assert count(whole)['inverter'] == 2 and count(whole)['battery'] == 2 and whole['v']['power'] == 100 and not whole['warnings']       # 154 kW needed, 100 inside the batteries
    weak = plan(battery_model='weak')[1]
    assert count(weak)['battery_room'] == 1 and 'battery_base' not in count(weak) and len([w for w in weak['warnings'] if 'вместо' not in w]) == 2       # LV with an HV inverter, indoors
    assert 'battery_room' not in count(whole) and any(s['on'] and s['count'] == 2 for s in whole['sizes'])
    assert solar_plan.clean({'panel': 'weak', 'battery_model': '720'}, MODELS)['panel'] == '720'                    # a model of another kind is not taken


def test_the_parts_of_the_frames_and_the_boards():
    for mount in solar_plan.MOUNTS:
        v, r = plan(mount=mount, frame='own')
        assert not r['frames']['ready'] and {p['mat'] for p in r['frames']['parts']} == {solar_parts.ALU, solar_parts.INOX}
        f, rows = r['frames'], {x['key']: x for x in r['rows']}
        n = r['layout']['n']
        assert abs(rows['frame']['own'] - f['cost']) < n * 0.01 and rows['hook']['q'] == f['screws'] >= 8 * n and all(value <= limit for _, value, limit, _ in f['checks'])
        assert sum(p['q'] for p in f['parts'] if 'скоба' in p['name']) == (4 * n if mount != 'flush' else 2 * n + sum(p['q'] for p in f['parts'] if p['name'] == 'Крайна скоба') / 2)
        for p in f['parts']:
            assert p['length'] < 2500 and p['width'] < 1250 and p['cost'] > p['sheet'] > 0        # fits a sheet of 1250 x 2500
            for h in p['flat']['holes']:
                x, y = (h['w'] / 2, h['h'] / 2) if h['kind'] == 'rect' else (h['d'] / 2,) * 2
                assert x < h['cx'] < p['width'] - x and y < h['cy'] < p['length'] - y, (mount, p['name'])
                assert all(abs(h['cx'] - b['line']) > x for b in p['flat']['bends']), (mount, p['name'])
        for b in r['boards']:
            assert rows[b['key']]['q'] == b['count'] and abs(rows[b['key']]['cost'] - b['cost']) < 0.01
            assert len(b['spots']) == sum(x['q'] for x in b['rows'] if x['mark'])
            for i, s in enumerate(b['spots']):
                assert s['x'] + s['w'] <= b['w'] and s['y'] + s['h'] <= b['h']
                assert not any(s['x'] < o['x'] + o['w'] and o['x'] < s['x'] + s['w'] and s['y'] < o['y'] + o['h'] and o['y'] < s['y'] + s['h'] for o in b['spots'][:i])
    assert any('Огъване' in w for w in plan(snow=6)[1]['warnings'])
    whole = {b['key'] for b in plan(battery_model='whole')[1]['boards']}
    assert 'dc_battery' not in whole and 'ac_backup' in whole and 'ac_backup' not in {b['key'] for b in plan(batteries=0)[1]['boards']}
    p = solar_parts.part('U', 2, (50, 50, 50), 'uu', 100, 1, mat=solar_parts.INOX)
    assert abs(p['width'] - (150 - 2 * (8 - math.pi / 2 * 2.84))) < 1e-9


def test_the_ready_frames():
    v, r = plan(mount='flush')
    f, rows, n = r['frames'], {x['key']: x for x in r['rows']}, r['layout']['n']
    rail, middle, end = (x['q'] for x in f['ready'])
    assert not f['parts'] and rail == middle + end and middle / 2 + end / 4 == n and end % 4 == 0       # a module is held at four points, neighbours share
    assert f['screws'] == rows['hook']['q'] == 4 * rail and 'clamp' not in rows and all(value <= limit for _, value, limit, _ in f['checks'])
    assert abs(f['cost'] - rail * (v['minirail'] + v['clamp_price'])) < 0.01 and abs(rows['frame']['own'] - f['cost']) < n * 0.01
    assert 'готови' in rows['frame']['name'] and any('къса релса' in w for w in plan(mount='flush', wind=3)[1]['warnings'])
    assert not plan(mount='south')[1]['frames']['ready']                     # the ready triangles do not fit a roof that falls to the side
    assert not any('цинкован' in x['name'] for x in r['rows'] if x['key'] in ('frame', 'hook', 'shelter'))


def test_the_boards_take_the_prices_of_the_shop():
    class Shop(dict):                                                        # sells every article for 7
        def __missing__(self, code):
            return {'name': 'type ' + code, 'cost': 7}

        def get(self, code, default=None):
            return self[code] if code else default
    catalog = {**solar_plan.CATALOG, 'semo': {'kind': 'semo', 'items': Shop()}}
    for change in ({}, {'panel': '600'}, {'batteries': 0}, {'kwp': 700}):
        v = solar_plan.clean({**solar_plan.clean({}), **change}, catalog)
        with open(os.path.join(FOLDER, 'plans.json')) as f:
            r = solar_plan.build(SITE.data, json.load(f), v, catalog)
        rows = {x['key']: x for x in r['rows']}
        assert rows['relay']['cost'] == 7 and rows['meter']['cost'] == 28       # the meter and its three transformers
        for b in r['boards']:
            assert all(x['shop'] == bool(x['code']) and (not x['code'] or x['cost'] == 7 * len(x['code'].split(', ')) or 'Кутия' in x['name'] or x['mark'] == 'FU') for x in b['rows'] if x['cost'] is not None), b['title']
            assert next(x for x in b['rows'] if 'Кутия' in x['name'])['shop'] and 0 < b['shop'] < b['cost']
    assert not any(x['shop'] for b in plan()[1]['boards'] for x in b['rows'])     # without the prices of the shop everything is an estimate
    assert solar_parts.breaker(320)[:2] == (400, 'N111969') and solar_parts.breaker(1000)[:2] == (1000, '')


def test_the_money_adds_up():
    v, r = plan(markup=10, reserve=0, rows={'panel': {'q': 100, 'cost': 50}, 'nothing': {'q': 1}}, extra=[{'name': 'Ред', 'q': 2, 'cost': 10}])
    rows = {x['key'] or x['name']: x for x in r['rows']}
    assert rows['panel']['sum'] == 5500 and rows['Ред']['sum'] == 22 and 'nothing' not in rows
    assert abs(r['finance']['capex'] - sum(x['sum'] for x in r['rows'])) < 0.01
    assert abs(solar_plan.irr([-100, 60, 60]) - 0.1307) < 0.001 and solar_plan.irr([-100, 10]) is None
    f = plan(loan=100, interest=0, loan_years=5)[1]['finance']
    assert abs(f['pay'] * 5 - f['own']) < 0.01
    odd = solar_plan.clean({'kwp': 'nan', 'batteries': -5, 'panel': 'x', 'mount': ['a'], 'rows': 7, 'extra': [3], 'shift_from': 20, 'shift_to': 5})
    assert odd['kwp'] == 200 and odd['batteries'] == 0 and odd['panel'] == '720' and odd['shift_to'] == 21
    plan(kwp=1, batteries=0, load=0), plan(kwp=900, where='all', mount='flush', panel='600')


def test_the_two_buildings_side_by_side():
    v, r = plan(rows={'travel': {'q': 0}, 'panel': {'q': 5}})
    all_ = r['compare']
    assert [(c['where'], c['full']) for c in all_] == [('road', False), ('river', False), ('road', True), ('river', True), ('all', True)]
    road, river, *full = all_
    assert road['n'] == river['n'] == road['want'] and full[2]['n'] == full[0]['n'] + full[1]['n'] and abs(full[2]['kwh'] - full[0]['kwh'] - full[1]['kwh']) < 1
    for c in all_:
        assert abs(sum(c['sums'].values()) - c['money']['capex']) < 0.01 and abs(sum(c['months']) - c['kwh']) < c['kwh'] * 0.002 and c['taken'] < c['area'] and 0 <= c['trees'] < 0.2
        assert sum(s['n'] for s in c['sides']) == c['n'] and c['sums']['roof'] > c['n'] * 50            # the typed 5 modules belong to the chosen variant only
    assert sum('best' in c for c in all_[:2]) == sum('best' in c for c in full) == 1
    alone = plan(where='river', rows={'travel': {'q': 0}})[1]
    assert abs(alone['finance']['capex'] - river['money']['capex']) < 0.01 and abs(alone['with']['saved'] - river['year']['saved']) < 0.01


def test_who_sees_what():
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with app.app_context():
        db.create_all()
        db.session.add_all([User(username='boss', password='x', role='admin'), User(username='guest', password='x'), User(username='velev', password='x')])
        db.session.commit()
        ids = {u.username: u.id for u in User.query}

    def browser(who):
        b = app.test_client()
        if who:
            with b.session_transaction() as s:
                s['_user_id'], s['_fresh'] = str(ids[who]), True
        return b
    urls = ['/factory3d?site=velev', '/api/hall/sun?site=velev', '/site-file/velev/velev.glb', '/velev/plan', '/velev/print']

    def opened(who):
        return [browser(who).get(u).status_code == 200 for u in urls]
    assert opened(None) == opened('guest') == opened('velev') == [False] * 5 and opened('boss') == [True] * 5
    with app.app_context():
        db.session.add(EditableText(key='settings.velev_catalog', content=json.dumps({'models': {'secret': {**WEAK, 'name': 'Модел Х', 'cost': 4321.5}, 'semo': {'kind': 'semo', 'items': {'ES200158': {'name': 'Анализатор Z', 'cost': 219}}}}, 'others': [{'name': 'Артикул У', 'cost': 5}]})))
        db.session.commit()
    assert '4 321.50' in browser('boss').get('/factory3d?site=velev').get_data(as_text=True)
    body = {'save': True, 'inputs': {'markup': 37, 'battery_model': 'secret'}, 'viewers': [ids['velev'], ids['boss']], 'show': ['yield', 'equipment', 'parts', 'compare', 'x']}
    for who in (None, 'guest', 'velev'):
        browser(who).post('/admin/velev/plan', json=body)
        assert browser(who).post('/admin/velev/offer').headers['Location'].find('/admin/offers') < 0
    assert opened('velev') == [False] * 5                                    # none of them could let anybody in
    full = browser('boss').post('/admin/velev/plan', json=body).get_json()
    assert 'Наш разход' in full['html'] and 'Артикул У' in full['html'] and 'Анализатор Z' in full['html'] and 'Модел Х' in full['html'] and 'kwh' in full['fields'][0]
    assert opened('velev') == [True] * 5 and opened('guest') == [False] * 5
    client = browser('velev')
    seen = client.get('/velev/plan').get_json()
    assert seen['cut'] is False and browser('boss').post('/admin/velev/plan', json={'inputs': {'cut': 'yes'}}).get_json()['cut'] is True      # the 3D page fells the trees
    page = client.get('/factory3d?site=velev').get_data(as_text=True)
    paper = client.get('/velev/print').get_data(as_text=True)
    assert ('Пренос, достъп до ЕСО' in paper) == ('Бизнес план' in paper)
    assert 'Изометричен изглед' in paper and 'Изглед отгоре' in paper
    assert 'Производство' in seen['html'] and 'Хибриден инвертор' in seen['html'] and 'kwh' not in seen['fields'][0]
    for text in (seen['html'], page, paper):
        assert not any(word in text for word in ('Наш разход', 'Надценка', 'Ед. цена', 'Обща цена', 'Инвестиция, €', 'Изплащане', '<input type="number"', 'data-field', '4321', '4 321', 'Артикул У', 'shop.semo.bg', 'Анализатор Z', 'ES200158', 'Наша цена', 'приета цена', 'не пасват', 'Себест', 'Абкант, €', 'Наш', 'parts.zip'))
    assert all('Главно AC табло' in text and 'Носач под панела' in text and 'Сградата до реката' in text and 'Извод при' not in text for text in (seen['html'], paper))
    assert client.get('/admin/velev/parts.zip').headers.get('Content-Type') != 'application/zip'
    with zipfile.ZipFile(io.BytesIO(browser('boss').get('/admin/velev/parts.zip').data)) as z:
        rail = next(k for k in z.namelist() if 'Носач' in k)
        drawing = ezdxf.read(io.StringIO(z.read(rail).decode('utf-8'))).modelspace()
        assert sum(e.dxf.layer == 'BEND_UP_90_R6' for e in drawing) == 2 and sum(e.dxf.layer == 'CUT' for e in drawing) == 7
        assert len(z.read('spisak.csv').decode('utf-8-sig').splitlines()) == len(z.namelist())
    client.post('/admin/velev/plan', json={**body, 'show': list(solar_plan.SHOW)})
    assert client.get('/velev/plan').get_json() == seen                       # and the client changed nothing
    assert client.get('/factory3d').headers['Location'].endswith('site=velev') and browser('guest').get('/factory3d').status_code == 403
    assert browser('boss').get('/site-file/velev/site.json').status_code == 404
    assert _horizon('velev') != _horizon('office') and len(_horizon('velev')) == 720
    assert browser('boss').post('/admin/velev/offer').status_code == 302
    with app.app_context():
        offer = Offer.query.one()
        models = _velev_catalog()[0]
        total = solar_plan.build(SITE.data, _velev_plans(), solar_plan.clean(body['inputs'], models), models)['finance']['capex']
        assert abs(offer.total - total) < 0.05 and offer.items[0].name == 'Панели и конструкция'


def test_the_role_of_a_solar_client():
    """Only the project and the own account; the company's buildings in 3D are for its employees."""
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    people = {'sunny': 'solar_client', 'shopper': 'regular_user', 'welder': 'worker', 'tester': 'quality_control', 'chief': 'admin'}
    with app.app_context():
        db.create_all()
        db.session.add_all([User(username=k, password='x', role=r) for k, r in people.items()])
        db.session.commit()
        ids = {k: User.query.filter_by(username=k).one().id for k in people}
    browsers = {k: app.test_client() for k in people}
    for k, b in browsers.items():
        with b.session_transaction() as s:
            s['_user_id'], s['_fresh'] = str(ids[k]), True
    sunny, shopper, chief = (browsers[k] for k in ('sunny', 'shopper', 'chief'))
    for url in ('/factory3d', '/factory3d?site=office', '/api/hall/sun', '/api/hall/sun?site=office', '/api/hall/sun/year?site=x'):
        assert {k: b.get(url).status_code for k, b in browsers.items()} == {'sunny': 403, 'shopper': 403, 'welder': 200, 'tester': 200, 'chief': 200}, url
    for url in ('/site-file/hall/hall.glb', '/site-file/hall/terrain.glb', '/site-file/office/office.glb', '/site-file/office/terrain.glb'):
        assert {k: b.get(url).status_code for k, b in browsers.items()} == {'sunny': 403, 'shopper': 403, 'welder': 200, 'tester': 200, 'chief': 200}, url
        assert app.test_client().get(url).status_code == 302, url              # without a login
    assert chief.get('/site-file/office/site.json').status_code == chief.get('/site-file/other/terrain.glb').status_code == 404
    assert not [f for _, _, names in os.walk(app.static_folder) for f in names if f.endswith(('.glb', '.gltf'))]      # nginx gives static/ to anybody
    assert 'href="/factory3d' not in shopper.get('/services').get_data(as_text=True) and 'href="/factory3d' in browsers['welder'].get('/services').get_data(as_text=True)
    assert sunny.get('/').headers['Location'] == '/account'                    # nobody has let them into a project yet
    assert 'Още няма проект' in sunny.get('/account').get_data(as_text=True)
    assert 'Клиент фотоволтаици' in chief.get('/admin/users').get_data(as_text=True)
    chief.post('/admin/velev/plan', json={'save': True, 'inputs': {}, 'viewers': [ids['sunny']], 'show': ['yield']})
    assert 'Производство' in sunny.get('/velev/plan').get_json()['html'] and sunny.get('/velev/print').status_code == sunny.get('/api/hall/sun?site=velev').status_code == 200
    for url in ('/factory3d?site=velev', '/account'):
        links = set(re.findall(r'href="(/[^"]*)"', sunny.get(url).get_data(as_text=True)))
        assert {x for x in links if not x.startswith(('/static/', '/set-language/'))} <= {'/', '/account', '/logout', '/factory3d?site=velev', '/velev/print', '/account/2fa/setup'}, url
    with app.test_request_context():
        rest = [(r, url_for(r.endpoint, **{a: min(getattr(r._converters.get(a), 'items', [1])) for a in r.arguments})) for r in app.url_map.iter_rules() if r.endpoint not in SOLAR_CLIENT_ENDPOINTS]
    assert len(rest) > 300
    for rule, url in rest:                                                      # every other page of the site
        r = sunny.get(url) if 'GET' in rule.methods else sunny.post(url)
        assert r.status_code == 403 or 'GET' in rule.methods and r.headers.get('Location') == '/factory3d?site=velev', (rule.endpoint, r.status_code)
    chief.post(f"/admin/users/{ids['shopper']}/update", data={'role': 'solar_client'})
    assert shopper.get('/services').headers['Location'] == '/account'
