"""
pytest tests for the server power monitoring (SERVER POWER section of app.py): reading order ipmitool -> ACPI power meter ->
offline, one ShellyReadingLog row per poll under host 'server', the energy report / "Виж лог" over those rows, and the room
it belongs to (marker on the hall plan, else the room "Кухня") without being added to any meter total.

Run with:
    pytest testing/test_server_power.py -v
"""
import subprocess
import time
import types

import pytest

import app as appmod
from app import app as flask_app, db, Building, HallEquipment, HallShape, Room, ShellyReadingLog, User

DCMI = """
    Instantaneous power reading:                   112 Watts
    Minimum during sampling period:                  9 Watts
"""


@pytest.fixture
def app(monkeypatch, tmp_path):
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    monkeypatch.setattr(appmod, 'LIVE_CACHE_TTL', 0)
    monkeypatch.setattr(appmod, '_server_ipmi_failed', 0.0)
    monkeypatch.setattr(appmod, 'SERVER_HWMON_GLOB', str(tmp_path / 'power1_average'))
    with flask_app.app_context():
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


def _ipmitool(monkeypatch, returncode=0, stdout=DCMI):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return types.SimpleNamespace(returncode=returncode, stdout=stdout)
    monkeypatch.setattr(subprocess, 'run', run)
    return calls


def _admin_client():
    user = User(username='boss', role='admin', password='x')
    db.session.add(user)
    db.session.commit()
    client = flask_app.test_client()
    with client.session_transaction() as s:
        s['_user_id'] = str(user.id)
        s['_fresh'] = True
    return client


def _kitchen():
    b = Building(name='Сграда')
    db.session.add(b)
    db.session.flush()
    room = Room(name='Кухня', building_id=b.id)
    db.session.add(room)
    db.session.commit()
    return room


def test_ipmitool_reading_wins(app, monkeypatch):
    calls = _ipmitool(monkeypatch)
    assert appmod._server_power_read() == {'online': True, 'power': 112.0, 'source': 'ipmitool'}
    assert calls == [['sudo', '-n', '/usr/bin/ipmitool', 'dcmi', 'power', 'reading']]


def test_refused_sudo_falls_back_to_acpi_and_is_not_retried_at_once(app, monkeypatch, tmp_path):
    (tmp_path / 'power1_average').write_text('108000000\n')
    calls = _ipmitool(monkeypatch, returncode=1, stdout='')
    for _ in range(3):
        assert appmod._server_power_read() == {'online': True, 'power': 108.0, 'source': 'acpi'}
    assert len(calls) == 1


def test_no_source_is_offline_and_logs_nothing(app, monkeypatch):
    def missing(cmd, **kw):
        raise OSError('no sudo here')
    monkeypatch.setattr(subprocess, 'run', missing)
    appmod._shelly_history_poll_tick()
    assert appmod._server_power()['online'] is False
    assert ShellyReadingLog.query.count() == 0


def test_poll_logs_a_row_and_report_and_log_show_it(app, monkeypatch):
    _ipmitool(monkeypatch)
    appmod._shelly_history_poll_tick()
    row = ShellyReadingLog.query.one()
    assert (row.host, row.total_power, row.total_energy) == ('server', 112.0, None)

    db.session.add(ShellyReadingLog(host='server', ts=int(time.time()) - 60, total_power=112.0, channels_json='[]'))
    db.session.commit()
    client = _admin_client()
    report = client.get('/admin/energy-report?key=server&period=today').get_json()
    assert [p[1] for p in report['series']['power']] == [112, 112]
    page = client.get('/admin/device-log?kind=server').get_data(as_text=True)
    assert 'data-key="server"' in page and '112 W' in page
    assert client.get('/admin/server-power/data').get_json()['power'] == 112.0


def test_server_belongs_to_the_kitchen_until_its_marker_is_placed_elsewhere(app, monkeypatch):
    _ipmitool(monkeypatch)
    kitchen = _kitchen()
    assert appmod._server_room_id() == kitchen.id

    office = Room(name='Офис', building_id=kitchen.building_id)
    db.session.add(office)
    db.session.flush()
    db.session.add(HallShape(kind='room', name='Офис', x=2, z=2, width=4, depth=4, height=3, room_id=office.id))
    db.session.add(HallEquipment(kind='server', name='Сървър', x=3, z=3, width=0.45, depth=0.7, height=0.09))
    db.session.commit()
    assert appmod._server_room_id() == office.id

    client = _admin_client()
    data = client.get(f'/admin/factory-map/room/{office.id}/data').get_json()
    assert data['server']['power'] == 112.0
    assert data['machines'] == {} and data['panels'] == {}          # shown beside the totals, never inside them
    assert client.get(f'/admin/factory-map/room/{kitchen.id}/data').get_json()['server'] is None
    assert 'id="serverPower"' in client.get(f'/admin/factory-map/room/{office.id}').get_data(as_text=True)
    assert client.get('/admin/hall/live').get_json()['server']['power'] == 112.0
