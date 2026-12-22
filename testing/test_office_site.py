"""The office (Офис на Трафком ООД): its site data (static/hall3d/office/site.json, solar_site.py) and the Blender model made from it
(blender/build_office.py) belong together: after a change of site.json the model has to be exported again."""
import json
import os
import struct
import tempfile
from datetime import datetime

os.environ['SECRET_KEY'] = 'test-secret-key-not-for-production'
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 'office.db').replace('\\', '/')

import solar_site
from app import User, _horizon, _sun_lit_periods, app, db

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


def test_size():
    assert os.path.getsize(os.path.join(OFFICE, 'office.glb')) < 500_000
