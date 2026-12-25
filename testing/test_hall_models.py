"""The realistic /factory3d models: sites/hall/hall.glb holds every model the page can ask for, stays small enough for a
phone, and the web-specs data step only adds what a card does not have. Run: python -m testing.test_hall_models"""
import json
import os
import re
import struct
from datetime import datetime

from app import app, db, HALL_FIXTURE_MODELS, HALL_MODELS, HallMachine, ServiceMachineCard, _horizon, _horizon_altitude, _sun_lit_periods, _sun_year
from migration import data_machine_web_specs

HALL3D = os.path.join(app.static_folder, 'hall3d')
SITE = os.path.join(app.root_path, 'sites', 'hall')


def glb_dims():
    with open(os.path.join(SITE, 'hall.glb'), 'rb') as f:
        magic, _, _, length, kind = struct.unpack('<4sII I4s', f.read(20))
        assert magic == b'glTF' and kind == b'JSON'
        nodes = json.loads(f.read(length))['nodes']
    return {n['name']: n.get('extras', {}).get('dim') for n in nodes}


def test_glb_has_every_model():
    dims = glb_dims()
    with open(os.path.join(app.static_folder, 'js', 'hall_models.js'), encoding='utf-8') as f:
        looks = re.findall(r"/i?, '(\w+)'\]", f.read().split('const LOOKS')[1].split('];')[0])
    assert len(looks) == 11, looks
    wanted = [f'machine:{k}' for k in [*HALL_MODELS, *looks]] + [f'fixture:{k}' for k in HALL_FIXTURE_MODELS] + ['acc:bar', 'acc:table']
    missing = [k for k in wanted if len(dims.get(k) or ()) != 3]
    assert not missing, missing


def test_size():
    assert sum(e.stat().st_size for folder in (HALL3D, SITE) for e in os.scandir(folder)) < 10_000_000


def test_web_specs_only_add():
    with app.app_context():
        db.create_all()
        db.session.add_all([ServiceMachineCard(page='services', kind='machine', title='HURCO BMC 4020 HT', specs_text='Тегло: 1 кг'),
                            ServiceMachineCard(page='services', kind='machine', title='FANUC ROBODRILL α-T21iFLa'),
                            HallMachine(name='CNC фреза Fanuc Robodrill', category='mill', x=0, z=0, width=2, depth=2, height=2)])
        db.session.commit()
    data_machine_web_specs.main()
    data_machine_web_specs.main()                       # a second run changes nothing
    with app.app_context():
        text = ServiceMachineCard.query.filter_by(title='HURCO BMC 4020 HT').one().specs_text
        assert text.startswith('Тегло: 1 кг\n') and text.count('Тегло:') == 1 and text.count('Габарити') == 1
        assert HallMachine.query.filter_by(name='CNC фреза Fanuc Robodrill').one().card.title.startswith('FANUC')


def test_mountain_horizon():
    """The skyline table and the sunlit hours made from it (dates and times checked against Google Earth's skyline, 2026-12-22)."""
    assert len(_horizon()) == 720 and 35 < _horizon_altitude(225) < 45 and _horizon_altitude(299) < 5      # the steep ridge SW, the open valley NW
    assert abs(_horizon_altitude(359.75) - (_horizon()[719] + _horizon()[0]) / 2) < 0.01                     # wraps around north
    day, lit = _sun_lit_periods(datetime(2026, 12, 22))
    assert len(day) == len(lit) == 1 and day[0][0] < lit[0][0] < 12 * 60 and lit[0][1] < 12 * 60 + 15        # gone behind the mountain at noon
    summer = _sun_lit_periods(datetime(2026, 6, 21))[1]
    assert sum(b - a for a, b in summer) > 4 * sum(b - a for a, b in lit)
    assert len(_sun_year(2026)) == 53


if __name__ == '__main__':
    test_mountain_horizon()
    test_glb_has_every_model()
    test_size()
    test_web_specs_only_add()
    print('ok')
