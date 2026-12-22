"""The office (Офис на Трафком ООД): its site data (static/hall3d/office/site.json, solar_site.py) and the Blender model made from it
(blender/build_office.py) belong together: after a change of site.json the model has to be exported again."""
import json
import os
import struct
import tempfile
from datetime import datetime

os.environ['SECRET_KEY'] = 'test-secret-key-not-for-production'
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 'office.db').replace('\\', '/')

import fusionsolar
import solar_site
from app import OfficeSolarDay, OfficeSolarReading, SolarDay, User, _office_days_tick, _office_months, _office_solar_tick, _horizon, _sun_lit_periods, app, db

OFFICE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static', 'hall3d', 'office')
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
    assert 'site=office' in hall and 'hall3d/hall.glb' in hall and 'office/office.glb' not in hall
    assert 'Офис на Трафком ООД' in office and 'office/office.glb' in office and 'hall3d/hall.glb' not in office and '"B1-2-9"' in office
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


def test_strings_edits_and_expected_production():
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with app.app_context():
        db.create_all()
        for name, role in (('roofer', 'admin'), ('guest', 'regular_user')):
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
    assert len(base['snow']) == 1 and base['peak'] == [30.0] and base['days']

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
    assert abs(more / june['total']['kwh'][0] - 400 / 353) < 0.01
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
            return {d.replace(day=k).isoformat(): 1.0 for k in range(1, d.day + 1)}
    with app.app_context():
        db.create_all()
        OfficeSolarDay.query.delete()
        _office_months.clear()
        for _ in range(4):
            _office_days_tick(Cloud())
        assert len(set(asked)) == 4 and asked == sorted(asked, reverse=True)
        for _ in range(60):
            _office_days_tick(Cloud())
        assert len(asked) == len(set(asked)) and OfficeSolarDay.query.count() > 300


def test_size():
    assert os.path.getsize(os.path.join(OFFICE, 'office.glb')) < 500_000
