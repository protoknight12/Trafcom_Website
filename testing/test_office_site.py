"""The office (Офис на Трафком ООД): its site data (sites/office/site.json, solar_site.py) and the Blender model made from it
(blender/build_office.py) belong together: after a change of site.json the model has to be exported again."""
import json
import os
import struct
import tempfile
from datetime import datetime

os.environ['SECRET_KEY'] = 'test-secret-key-not-for-production'
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 'office.db').replace('\\', '/')

import numpy as np

import fusionsolar
import smartlogger
import solar_site
from app import OfficeSolarAlarm, OfficeSolarDay, OfficeSolarReading, SolarDay, User, _office_days_tick, _office_history_tick, _office_live, _office_live_tick, _office_log_sections, _office_months, \
    _office_solar_tick, _office_wait, _horizon, _sun_lit_periods, app, db

OFFICE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'sites', 'office')
site = solar_site.Site(os.path.join(OFFICE, 'site.json'))


def glb():
    with open(os.path.join(OFFICE, 'office.glb'), 'rb') as f:
        f.seek(12)
        return json.loads(f.read(struct.unpack('<II', f.read(8))[0]))


def test_modules():
    assert len(site.modules) == 85 == len({m['key'] for m in site.modules})


def test_racks_stand_above_the_roof_and_roofs_above_the_ground():
    g0, gx, gz = site.data['ground']
    for r in site.data['roofs']:
        for x, y, z in site.corners[r['id']]:
            assert y > g0 + gx * x + gz * z, r['id']
    for m in site.modules:
        x, y, z = m['c']
        under = [site.height(r['id'], x, z) for r in site.data['roofs'] if not r.get('rack') and solar_site.inside(r['poly'], x, z)]
        assert under and y > max(under), m['key']


def test_model_matches_the_site_data():
    g = glb()
    nodes = {n['name']: n for n in g['nodes'] if 'mesh' in n}
    for r in site.data['roofs']:
        if r.get('rack'):
            continue
        node = nodes['Покрив ' + r['name']]
        assert not any(k in node for k in ('translation', 'rotation', 'scale', 'matrix'))      # already in the site's own axes
        acc = [g['accessors'][p['attributes']['POSITION']] for p in g['meshes'][node['mesh']]['primitives']]
        for axis in (0, 2):
            c = [q[axis] for q in site.corners[r['id']]]
            assert abs(min(a['min'][axis] for a in acc) - min(c)) < 0.02 and abs(max(a['max'][axis] for a in acc) - max(c)) < 0.02, r['id']
        assert abs(max(a['max'][1] for a in acc) - max(q[1] for q in site.corners[r['id']])) < 0.02, r['id']
    assert not {m['key'] for m in site.modules} & set(nodes) and 'Терен' not in nodes            # drawn by the page / terrain.glb


def test_page_and_sun_are_separate_from_the_hall():
    app.config.update(TESTING=True)
    with app.app_context():
        db.create_all()
        db.session.add(User(username='boss', password='x', role='admin'))
        db.session.commit()
        uid = User.query.one().id
    browser = app.test_client()
    assert browser.get('/factory3d?site=office').status_code in (302, 401)
    with browser.session_transaction() as s:
        s['_user_id'], s['_fresh'] = str(uid), True
    hall, office = (browser.get('/factory3d' + q).get_data(as_text=True) for q in ('', '?site=office'))
    assert 'site=office' in hall and 'site-file/hall/hall.glb' in hall and 'site-file/office/office.glb' not in hall
    assert 'Офис на Трафком ООД' in office and 'site-file/office/office.glb' in office and 'site-file/hall/hall.glb' not in office and '"B1-2-9"' in office
    a, b = (browser.get('/api/hall/sun?date=2026-12-22' + q).get_json() for q in ('', '&site=office'))
    assert a['day'][72]['alt'] == b['day'][72]['alt'] and a['day'][72]['hz'] > b['day'][72]['hz'] > 5       # one sun, two skylines
    assert _horizon() != _horizon('office') and a['lit'] != b['lit'] and a['lit'] == [list(p) for p in _sun_lit_periods(datetime(2026, 12, 22))[1]]
    assert len(browser.get('/api/hall/sun/year?site=office').get_json()['weeks']) == 53


def test_live_reading(monkeypatch):
    """The answers are the ones FusionSolar gave on 2026-12-22, cut down; the first token is refused, so the client has to log in again."""
    calls, data = [], {
        'stations': {'list': [{'plantCode': 'NE=1'}]}, 'getStationRealKpi': [{'dataItemMap': {'month_power': 314.52, 'day_power': 19.88}}],
        'getDevList': [{'id': 7, 'devTypeId': 1}, {'id': 8, 'devTypeId': 17}, {'id': 9, 'devTypeId': 63}]}
    devices = {1: {'active_power': 1.01, 'total_cap': 207509.13, 'pv1_u': 705.1, 'pv1_i': 0.5, 'pv6_u': 601.0}, 17: {'active_power': -5271.0}}

    def post(name, body, token=None):
        calls.append(name)
        if name == 'login':
            return {'success': True}, {'XSRF-TOKEN': f't{calls.count("login")}'}
        if token == 't1':
            return {'success': False, 'failCode': 305}, {}
        return {'success': True, 'data': [{'dataItemMap': devices[body['devTypeId']]}] if name == 'getDevRealKpi' else data[name]}, {}
    monkeypatch.setattr(fusionsolar, '_post', post)
    client = fusionsolar.Client('u', 'p')
    with app.app_context():
        db.create_all()
        _office_solar_tick(client)
        _office_solar_tick(client)
        assert OfficeSolarReading.query.count() == 2 and calls.count('login') == 2 and calls.count('getDevList') == 1
        for name, role in (('chief', 'admin'), ('visitor', 'regular_user')):
            db.session.add(User(username=name, password='x', role=role))
        db.session.commit()
        ids = [User.query.filter_by(username=n).one().id for n in ('chief', 'visitor')]
    answers = []
    for uid in ids:
        browser = app.test_client()
        with browser.session_transaction() as s:
            s['_user_id'], s['_fresh'] = str(uid), True
        answers.append(browser.get('/api/office/solar'))
    now = answers[0].get_json()['now']
    assert (now['power'], now['load'], now['day'], now['month']) == (1.01, 5.271, 19.88, 314.52)
    assert now['strings'] == [{'n': 1, 'u': 705.1, 'i': 0.5}, {'n': 6, 'u': 601.0, 'i': 0}] and len(answers[0].get_json()['curve']) == 2
    assert answers[1].status_code != 200                                                            # not for customers
    assert fusionsolar.reading({}, {}, {})['load'] is None                                          # the night: nothing reported


def test_direct_reading(monkeypatch):
    """The registers are the ones the SmartLogger gave on 2026-12-23."""
    blocks = {
        'plant': [0, 2429], 'plant_kwh': [31, 43671, 0, 192], 'inverter_link': [0xB001], 'meter_link': [0xB001],
        'inverter': [7165, 10, 7165, 9, 4925, 11, 4925, 4, 6167, 8, 6167, 0, 4203, 4176, 4176, 2428, 2442, 2387, 36, 34, 37, 4997, 999, 9746, 271, 512, 0, 14840, 0, 2429,
                     0, 0, 0, 2492, 27435, 52379, 0, 204, 0, 1928, 0, 33418, 47, 64676, 316, 43503, 7893, 7222, 2770, 61806, 3675, 61712, 3136, 1, 3136, 0, 0, 6, 1, 760],
        'meter': [0, 24200, 0, 23650, 0, 24310, 0, 41439, 0, 41529, 0, 42010, 0, 88, 0, 93, 0, 80, 0, 5938, 0, 361, 44, 26394, 998, 6, 18921, 0, 6303],
        'meter_kwh': [0, 2030, 0, 2132, 0, 1774, 0, 0, 444, 1800, 0, 0, 62, 58146, 0, 0, 3, 29490, 0, 0, 17, 46158, 0, 0, 447, 31292, 0, 0, 45, 11987]}
    assert all(len(blocks[k]) == n for k, (_, _, n) in smartlogger.BLOCKS.items())
    d = smartlogger.decode(blocks)
    assert (d['power'], d['load'], d['day'], d['month'], d['total'], d['used'], d['temperature']) == (2.429, 5.938, 19.28, 334.18, 207528.79, 293258.84, 27.1)
    assert d['strings'][0] == {'n': 1, 'u': 716.5, 'i': 1.0} and d['strings'][6] == {'n': 7, 'u': 313.6, 'i': 0.1} and len(d['strings']) == 8
    assert d['raw']['meter']['active_power_b'] == -2132 and d['raw']['meter']['reverse_reactive_cap'] == 29611.07 and d['raw']['inverter']['ab_u'] == 420.3
    night = smartlogger.decode({**blocks, 'inverter_link': [0xB000], 'plant': [0, 0], 'meter_link': [0xB000]})
    assert (night['power'], night['day'], night['total'], night['load'], night['strings']) == (0, 19.2, None, None, [])
    assert smartlogger._number([0xFFFF, 0xFFFE], 5, 5, 2) == -2 and smartlogger._number([0x7FFF], 5, 5) is None

    class Cloud:
        def read(self):
            if self.down:
                raise fusionsolar.Error(407, 'too often')
            return fusionsolar.reading({'day_power': 1}, {'active_power': 9.9, 'mppt_1_cap': 5.5}, {})
    cloud, stored = Cloud(), lambda: json.loads(OfficeSolarReading.query.order_by(OfficeSolarReading.id.desc()).first().data_json)
    monkeypatch.setattr(smartlogger, 'read', lambda host: d)
    try:
        with app.app_context():
            db.create_all()
            _office_live_tick('logger')
            cloud.down = False
            _office_solar_tick(cloud)
            assert (stored()['power'], stored()['raw']['inverter']['mppt_1_cap']) == (2.429, 5.5)              # both, the direct one on top
            cloud.down = True
            _office_solar_tick(cloud)
            assert stored()['total'] == 207528.79 and _office_wait['cloud'] > 0                                # the cloud refuses: the direct one alone
            _office_live['ts'] -= 100
            cloud.down = False
            _office_solar_tick(cloud)
            assert stored()['power'] == 9.9                                                                    # an old direct reading is not used
            OfficeSolarReading.query.delete()
            db.session.commit()
    finally:
        _office_live.clear()
        _office_wait.clear()


def test_strings_edits_and_expected_production():
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with app.app_context():
        db.create_all()
        for name, role in (('roofer', 'admin'), ('guest', 'quality_control')):
            db.session.add(User(username=name, password='x', role=role))
        db.session.add(OfficeSolarDay(date='2026-06-16', kwh=192.9))
        db.session.commit()
        ids = [User.query.filter_by(username=n).one().id for n in ('roofer', 'guest')]
    browser, guest = app.test_client(), app.test_client()
    for b, uid in zip((browser, guest), ids):
        with b.session_transaction() as s:
            s['_user_id'], s['_fresh'] = str(uid), True
    save = lambda **body: browser.post('/admin/office-roof/save', json=body)
    assert guest.get('/admin/office-roof').status_code != 200 and guest.post('/admin/office-roof/save', json={'watt': 400}).status_code != 200
    assert '"proposal"' not in guest.get('/factory3d?site=office').get_data(as_text=True)
    assert [site.strings.count(n) for n in range(9)] == [0, 19, 19, 12, 12, 16, 0, 7, 0] and site.proposal
    assert [site.best.count(n) for n in range(9)] == [0, 22, 0, 12, 0, 17, 17, 17, 0] and '"best"' not in guest.get('/factory3d?site=office').get_data(as_text=True)
    assert all(len({site.data['roofs'][m['roof']]['down'] for m, s in zip(site.modules, site.best) if s == n}) == 1 for n in (1, 3, 5, 6, 7))     # one direction per string

    june = browser.get('/admin/office-roof/forecast?month=2026-06').get_json()
    assert 3900 < june['total']['kwh'][0] < 4900 and june['total']['actual_kwh'] == [192.9]        # FusionSolar: 4533 kWh
    day = browser.get('/admin/office-roof/forecast?date=2026-06-16').get_json()['day']
    assert day['actual_kwh'] == [192.9] and 130 < day['kwh'][0] < 220
    with app.app_context():
        assert SolarDay.query.count() == 0                                                          # the hall's table
    base = browser.get('/admin/office-roof/forecast').get_json()
    assert len(base['snow']) == 1 and base['peak'] == [34.9] and base['days']

    r = save(keys=['A1-1-1', 'A1-1-2'], string=8).get_json()
    assert r['strings'].count(8) == 2 and r['strings'].count(3) == 10 and r['proposal']
    assert not save(confirm=True).get_json()['proposal']
    r = save(field='B2', n=7, rows=1, start=8.3, top=28.4).get_json()
    assert r['best'] is None and len(r['modules']) == 86 and r['strings'].count(0) == 1 and r['edited'] == ['B2']
    rack = next(q for q in r['roofs'] if q['id'] == 'rack_b2')
    assert max(c[2] for c in rack['corners']) > 15
    assert '"B2-1-7"' in browser.get('/factory3d?site=office').get_data(as_text=True)               # the 3D map follows
    assert len(save(field='B2', reset=True).get_json()['modules']) == 85
    assert save(watt=400).get_json()['module']['watt'] == 400
    more = browser.get('/admin/office-roof/forecast?month=2026-06').get_json()['total']['kwh'][0]
    assert abs(more / june['total']['kwh'][0] - 400 / 410) < 0.01
    for wrong in ({}, {'keys': ['X-1-1'], 'string': 1}, {'keys': ['A1-1-1'], 'string': 9}, {'keys': ['A1-1-1'], 'string': True}, {'watt': 5}, {'watt': 'a'}, {'field': 'B2', 'n': 3},
                  {'field': 'A1', 'n': 30, 'rows': 1, 'start': 12.1, 'top': 10.35}, {'field': 'Q', 'reset': True}):
        assert save(**wrong).status_code == 400, wrong
    assert browser.post('/admin/office-roof/save', json=[1]).status_code == 400
    assert browser.get('/admin/office-roof').status_code == 200


def test_daily_production_is_fetched_once_a_month_back():
    asked = []

    class Cloud:
        def month(self, ts):
            d = datetime.fromtimestamp(ts).date()
            asked.append(d.isoformat()[:7])
            return {d.replace(day=k).isoformat(): {'PVYield': 1.0} for k in range(1, d.day + 1)}
    with app.app_context():
        db.create_all()
        OfficeSolarDay.query.delete()
        _office_months.clear()
        for _ in range(4):
            _office_days_tick(Cloud())
        assert len(set(asked)) == 4 and asked == sorted(asked, reverse=True)
        for _ in range(100):
            _office_days_tick(Cloud())
        assert len(asked) == len(set(asked)) and asked[-1] == '2020-09' and OfficeSolarDay.query.count() > 300


def test_everything_is_logged_and_shown_apart_from_the_factory():
    class Cloud:
        refused = True

        def month(self, ts):
            return {}

        def hours(self, ts):
            if self.refused:
                raise fusionsolar.Error(fusionsolar.TOO_OFTEN, 'too often')
            return [{'h': 12, 'PVYield': 20.5, 'power_profit': 2.0}]

        def alarms(self, since, until):
            return [{'raiseTime': int(since * 1000), 'alarmId': 5, 'causeId': 1, 'alarmName': 'Low insulation', 'lev': 2}]

    def row(power, load, made, used):
        return json.dumps(fusionsolar.reading({'day_power': 9.5}, {'active_power': power, 'total_cap': made, 'a_u': 240.0, 'pv1_u': 700.0, 'pv1_i': 2.5, 'efficiency': None},
                                              {'active_power': -load * 1000, 'reverse_active_cap': used, 'active_power_a': -900.0}))
    noon = int(datetime(2026, 12, 21, 12).timestamp())
    with app.app_context():
        db.create_all()
        for table in (OfficeSolarDay, OfficeSolarReading, OfficeSolarAlarm):
            table.query.delete()
        _office_months.clear()
        _office_wait.clear()
        db.session.add_all([User(username='meterman', password='x', role='admin'), User(username='passer', password='x', role='regular_user'),
                            OfficeSolarDay(date='2026-12-21', kwh=20.5, data_json='{"buyPower": 150.0, "power_profit": 2.07}'),
                            OfficeSolarDay(date='2026-06-16', kwh=192.9, data_json='{"buyPower": 41.87, "power_profit": 19.53}', hours_json='[]')])
        for k, (made, used) in enumerate(((100.0, 500.0), (100.5, 501.0), (None, None), (101.5, 503.0))):       # the third: no counters, no loss
            db.session.add(OfficeSolarReading(ts=noon + 300 * k, data_json=row(6.0 if made else None, 12.0, made, used) if made else json.dumps(
                {'power': None, 'load': None, 'total': None, 'temperature': None, 'strings': []})))
        db.session.commit()
        cloud = Cloud()
        _office_history_tick(cloud)                                                              # a refused log does not stop the others
        assert db.session.get(OfficeSolarDay, '2026-12-21').hours_json is None and _office_wait['hours'] > 0 and OfficeSolarAlarm.query.count() == 1
        cloud.refused, _office_wait['hours'] = False, 0
        _office_history_tick(cloud)
        assert '20.5' in db.session.get(OfficeSolarDay, '2026-12-21').hours_json and OfficeSolarAlarm.query.count() == 1
        boss, guest = (User.query.filter_by(username=n).one().id for n in ('meterman', 'passer'))
    browser, other = app.test_client(), app.test_client()
    for b, uid in ((browser, boss), (other, guest)):
        with b.session_transaction() as s:
            s['_user_id'], s['_fresh'] = str(uid), True
    for url in ('/admin/office-power', '/admin/office-power/history', '/admin/device-log?kind=office'):
        assert browser.get(url).status_code == 200 and other.get(url).status_code != 200, url
    points = lambda q: {p['label']: p for p in browser.get('/admin/office-power/history?' + q).get_json()['points']}
    assert points('view=month&date=2026-12-05')['21'] == {'label': '21', 'made': 20.5, 'used': 150.0}
    assert points('view=year&date=2026-12-05')['06']['used'] == 41.87 and points('view=all')['2026']['made'] >= 213.4
    assert points('view=day&date=2026-12-21')['12'] == {'label': '12', 'made': 20.5, 'used': 3.0}
    assert browser.get('/admin/office-power/history?view=week').status_code == browser.get('/admin/office-power/history?date=x').status_code == 400

    report = lambda part: browser.get(f'/admin/energy-report?key=office:{part}&period=custom&from=2026-12-21&to=2026-12-21').get_json()
    assert report('solar')['cards'][0]['kwh'] == 1.5 and report('strings')['series']['i1'][0][1] == 2.5
    use = report('use')
    assert (use['cards'][0]['kwh'], round(use['cards'][0]['cost'], 4)) == (3.0, 1.02) and use['series']['p_a'][0][1] == 900 and use['series']['power'][0][1] == 12000
    browser.post('/admin/office-power/prices', data={'day': '0,20', 'night': '0,10'})
    income = lambda: round(report('solar')['cards'][0]['cost'], 4)
    assert round(report('use')['cards'][0]['cost'], 3) == 0.6 and income() == 0.1518                # 1.5 kWh sold at the owner's 0.1012
    browser.post('/admin/office-power/prices', data={'sell': '0,2'})
    assert round(report('use')['cards'][0]['cost'], 3) == 0.6 and income() == 0.3
    with app.app_context():
        assert all(len(r) == len(s['head']) for s in _office_log_sections(50) for r in s['rows'])
    assert browser.get('/admin/energy-report?key=office:x').status_code == 404
    log = browser.get('/admin/device-log?kind=office').get_data(as_text=True)
    assert 'Low insulation' in log and '700.0 V' in log and '150.0 kWh' in log
    assert 'office' not in browser.get('/admin/power/data').get_data(as_text=True)                  # the factory's page knows nothing of it


def test_size():
    assert os.path.getsize(os.path.join(OFFICE, 'office.glb')) < 3_000_000


def test_mast_and_trees_shade():
    """The lattice mast and the trees across the street take a part of the light, only on the side away from the sun."""
    site = solar_site.Site(os.path.join(OFFICE, 'site.json'))
    bare = solar_site.Site(os.path.join(OFFICE, 'site.json'))
    bare.veils = [v[:6] + [0] for v in bare.veils]
    loss = lambda azimuth, altitude: bare.light(azimuth, altitude) - site.light(azimuth, altitude)
    x, z = site.data['mast'][:2]
    m = next(q['c'] for q in site.modules if q['group'] == 'B5')
    behind = (np.degrees(np.arctan2(z - m[2], x - m[0])) + site.az) % 360                           # the sun behind the mast, seen from this module
    assert 0.3 < loss(behind, 30).max() < 0.7 and (loss(behind, 30) > 0.05).sum() < 25              # a narrow stripe, not solid
    assert loss(290, 9).max() > 0.5 and loss(290, 40).max() < 0.01                                  # the pine: only the low evening sun
    assert loss(180, 23).max() == 0 or loss(180, 23).sum() < 3
