"""
pytest for the Heliotherm heat pump module: admin-only routes, converter-host
validation, the history endpoint, and _heatpump_fast()'s "-50 = no sensor"
mapping. The poller itself talks to real hardware and is not exercised here.

Run with:
    pytest testing/test_heatpump.py -v
"""
import atexit
import json
import os
import tempfile
import time

_db_fd, _db_path = tempfile.mkstemp(suffix='.db')
os.close(_db_fd)


def _cleanup():
    try:
        os.remove(_db_path)
    except OSError:
        pass  # Windows keeps it locked while SQLAlchemy's pool is open


atexit.register(_cleanup)
os.environ['SECRET_KEY'] = 'test-secret-key-not-for-production'
os.environ['DATABASE_URL'] = f'sqlite:///{_db_path}'

import pytest
from werkzeug.security import generate_password_hash

import app as appmod
from app import app as flask_app, db, User, HeatPumpReading, limiter


@pytest.fixture
def client():
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    limiter.reset()
    with flask_app.app_context():
        db.create_all()
        for name, role in (('hp_admin', 'admin'), ('hp_worker', 'worker')):
            if not User.query.filter_by(username=name).first():
                db.session.add(User(username=name, password=generate_password_hash('x123456'), role=role))
        db.session.commit()
        db.session.remove()
    return flask_app.test_client()


def _login(c, name):
    c.post('/login', data={'username': name, 'password': 'x123456'})


def test_admin_only(client):
    _login(client, 'hp_worker')
    for url in ('/admin/heatpump', '/admin/heatpump/data', '/admin/heatpump/history'):
        assert client.get(url).status_code == 302


def test_page_data_and_host_validation(client):
    _login(client, 'hp_admin')
    assert client.get('/admin/heatpump').status_code == 200
    assert 'online' in client.get('/admin/heatpump/data').get_json()

    client.post('/admin/heatpump/host', data={'host': 'not a host'})
    with flask_app.app_context():
        assert appmod.get_text(appmod.HEATPUMP_HOST_KEY, '') == ''
    client.post('/admin/heatpump/host', data={'host': '192.168.18.123:23'})
    with flask_app.app_context():
        assert appmod.get_text(appmod.HEATPUMP_HOST_KEY, '') == '192.168.18.123:23'


def test_history_series(client):
    _login(client, 'hp_admin')
    with flask_app.app_context():
        db.session.add(HeatPumpReading(ts=int(time.time()) - 60,
                                       data_json=json.dumps({'Temp. Aussen': 15.3, 'Temp. Vorlauf': 38.6})))
        db.session.commit()
    series = client.get('/admin/heatpump/history?hours=1').get_json()
    assert series['Temp. Aussen'][0][1] == 15.3
    assert series['Temp. Brauchwasser'][0][1] is None


def test_fast_query_maps_missing_sensor():
    class FakeHp:
        def fast_query(self):
            return {'Temp. Brauchwasser': -50.0, 'Temp. Aussen': 15.3, 'Verdichter': True}
    assert appmod._heatpump_fast(FakeHp()) == {'Temp. Brauchwasser': None, 'Temp. Aussen': 15.3, 'Verdichter': True}


def _post_set(c, name, value):
    return c.post('/admin/heatpump/set', data={'name': name, 'value': value})


def test_set_validation(client, monkeypatch):
    _login(client, 'hp_admin')
    monkeypatch.setitem(appmod._heatpump_live, 'online', True)
    assert _post_set(client, 'Verdichter', '1').status_code == 400         # not whitelisted
    assert _post_set(client, 'HKR Soll_Raum', 'abc').status_code == 400    # not a number
    assert _post_set(client, 'HKR Soll_Raum', '40').status_code == 400     # above pump limit (25)
    assert _post_set(client, 'WW Normaltemp.', '48.5').status_code == 400  # INT parameter
    assert _post_set(client, 'HKP_Nachlaufzeit (Sec)', '10801').status_code == 400   # HKP run-on: 0..10800 s
    monkeypatch.setitem(appmod._heatpump_live, 'online', False)
    assert _post_set(client, 'HKR Soll_Raum', '22').status_code == 503     # offline: nothing queued
    assert not appmod._heatpump_cmds


def test_set_requires_admin(client):
    _login(client, 'hp_worker')
    assert _post_set(client, 'HKR Soll_Raum', '22').status_code == 302


def test_run_cmds_applies_confirms_and_drops_stale(monkeypatch):
    import threading
    class FakeHp:
        def __init__(self): self.sent = []
        def set_param(self, n, v): self.sent.append((n, v))
        def get_param(self, n): return self.sent[-1][1]
    def cmd(value, **kw):
        return dict({'name': 'HKR Soll_Raum', 'value': value, 'cancelled': False, 'done': threading.Event(),
                     'result': None, 'deadline': time.monotonic() + 30}, **kw)
    ok, cancelled, expired = cmd(22.0), cmd(21.0, cancelled=True), cmd(20.0, deadline=time.monotonic() - 1)
    appmod._heatpump_cmds.extend([cancelled, expired, ok])
    hp = FakeHp()
    appmod._heatpump_run_cmds(hp)
    assert hp.sent == [('HKR Soll_Raum', 22.0)]
    assert ok['done'].is_set() and ok['result'] == {'ok': True, 'value': 22.0}
    assert not cancelled['done'].is_set() and not expired['done'].is_set()


def _cfg(**kw):
    return dict({'meter': 'm', 'price_day': 0.20, 'price_night': 0.10, 'night_from': 22, 'night_to': 6}, **kw)


def test_tariff_day_night_and_wrap():
    from datetime import datetime
    ts = lambda h: int(datetime(2026, 1, 15, h, 30).timestamp())
    assert appmod._heatpump_tariff(ts(12), _cfg()) == 0.20
    assert appmod._heatpump_tariff(ts(23), _cfg()) == 0.10   # night window wraps midnight
    assert appmod._heatpump_tariff(ts(3), _cfg()) == 0.10
    assert appmod._heatpump_tariff(ts(6), _cfg()) == 0.20    # end hour is day again
    assert appmod._heatpump_tariff(ts(1), _cfg(night_from=0, night_to=5)) == 0.10  # non-wrapping window


def test_cost_split_by_pump_state():
    from datetime import datetime
    t0 = int(datetime(2026, 1, 15, 12, 0).timestamp())
    energy = [(t0 + 60 * i, 100 + 0.1 * i) for i in range(7)]          # 0.1 kWh per minute
    on = {'Verdichter': True, 'Betriebsart': 1}
    # an interval takes the pump sample at (or just before) its END
    pump = [(t0, on), (t0 + 60, on), (t0 + 120, on),                    # intervals ending +60, +120: heating
            (t0 + 180, {'Verdichter': True, 'Betriebsart': 2}),         # ending +180: cooling
            (t0 + 240, {'Verdichter': False, 'Betriebsart': 2}),        # ending +240: standby
            (t0 + 300, {'Verdichter': False, 'Betriebsart': 1})]        # ending +300, +360: standby
    r = appmod._heatpump_cost(energy, pump, _cfg())
    assert round(r['heating']['kwh'], 3) == 0.2 and round(r['cooling']['kwh'], 3) == 0.1
    assert round(r['standby']['kwh'], 3) == 0.3
    assert round(r['heating']['cost'], 4) == round(0.2 * 0.20, 4)
    # a hole in the meter log keeps its (real) energy as 'unknown'; a counter reset adds nothing negative
    gap = appmod._heatpump_cost([(t0, 100), (t0 + 3600, 105), (t0 + 3660, 1)], pump, _cfg())
    assert gap['unknown']['kwh'] == 5 and sum(gap[k]['kwh'] for k in ('heating', 'cooling', 'standby', 'unknown')) == 5


def test_cost_split_grid_vs_solar():
    t0 = 1_000_000
    energy = [(t0 + 60 * i, 0.1 * i) for i in range(4)] + [(t0 + 60 * 3 + 600, 0.3 + 0.1)]   # last step: 10 min after any sample
    pump = [(t0 + 60 * i, {'Verdichter': True, 'Betriebsart': 1}) for i in range(4)] + [(t0 + 60 * 3 + 600, {'Verdichter': True, 'Betriebsart': 1})]
    shares = [(t0 + 60, 1.0), (t0 + 120, 0.25)]       # a share holds for HEATPUMP_COST_GAP after its sample
    r = appmod._heatpump_cost(energy, pump, _cfg(), shares)
    assert round(r['grid']['kwh'], 3) == 0.15 and round(r['solar']['kwh'], 3) == 0.15   # 0.1 + 0.025 + 0.025 / 0 + 0.075 + 0.075
    assert round(r['src_unknown']['kwh'], 3) == 0.1                                    # the step after the long hole
    # the same split per category (all heating here): the page puts a pole / a panel + battery next to it
    assert round(r['heating']['grid_kwh'], 3) == 0.15 and round(r['heating']['solar_kwh'], 3) == 0.15
    assert r['cooling']['grid_kwh'] == r['cooling']['solar_kwh'] == 0
    assert round(r['grid']['cost'], 4) == round(0.15 * 0.20, 4)                        # all in the day tariff
    assert round(r['solar']['cost'], 4) == round(0.15 * 0.20, 4)                       # the saving is priced the same way


def test_energy_series_falls_back_to_power():
    from types import SimpleNamespace as R
    flat = [R(ts=60 * i, total_energy=0.0, total_power=6000.0) for i in range(11)]   # 10 min at 6 kW
    assert round(appmod._heatpump_energy_series(flat)[-1][1], 3) == 1.0
    moving = [R(ts=60 * i, total_energy=5.0 + 0.1 * i, total_power=1.0) for i in range(3)]
    assert abs(appmod._heatpump_energy_series(moving)[-1][1] - 0.2) < 1e-9
    # one impossible counter jump (rows in different units) is replaced by the logged power, not counted
    jump = [R(ts=60 * i, total_energy=(19000.0 if i >= 5 else 300.0 + 0.1 * i), total_power=6000.0) for i in range(11)]
    assert round(appmod._heatpump_energy_series(jump)[-1][1], 3) == 0.5   # 4 real steps of 0.1 + the jump minute at 6 kW


def test_billing_period():
    from datetime import date
    bp = appmod._billing_period
    assert bp(15, date(2026, 10, 20)) == (date(2026, 10, 15), date(2026, 11, 15))
    assert bp(15, date(2026, 10, 7)) == (date(2026, 9, 15), date(2026, 10, 15))              # before this month's reading
    assert bp(15, date(2026, 10, 7), back=1) == (date(2026, 8, 15), date(2026, 9, 15))
    assert bp(15, date(2026, 1, 3)) == (date(2025, 12, 15), date(2026, 1, 15))               # across New Year
    assert bp(15, date(2026, 12, 20)) == (date(2026, 12, 15), date(2027, 1, 15))
    assert bp(31, date(2026, 3, 5)) == (date(2026, 2, 28), date(2026, 3, 31))                # short month: last day
    assert bp(1, date(2026, 10, 7)) == (date(2026, 10, 1), date(2026, 11, 1))


def test_cost_settings_route(client):
    _login(client, 'hp_admin')
    assert client.get('/admin/heatpump/cost').get_json() == {'configured': False}
    good = {'meter': '', 'price_day': '0,25', 'price_night': '0.12', 'night_from': '22', 'night_to': '6'}
    client.post('/admin/heatpump/cost-settings', data=dict(good, meter='10.9.9.9'))   # unknown meter
    client.post('/admin/heatpump/cost-settings', data=dict(good, night_from='24'))    # bad hour
    with flask_app.app_context():
        assert appmod._heatpump_cost_cfg()['price_day'] == 0.0
    client.post('/admin/heatpump/cost-settings', data=good)
    with flask_app.app_context():
        cfg = appmod._heatpump_cost_cfg()
        assert (cfg['price_day'], cfg['price_night'], cfg['night_from'], cfg['night_to']) == (0.25, 0.12, 22, 6)
        assert cfg['reading_day'] == 1                                                  # blank = the 1st
    client.post('/admin/heatpump/cost-settings', data=dict(good, reading_day='15'))
    client.post('/admin/heatpump/cost-settings', data=dict(good, reading_day='40'))   # out of range: kept
    with flask_app.app_context():
        assert appmod._heatpump_cost_cfg()['reading_day'] == 15
        appmod._heatpump_save_setting(appmod._HP_PREFIX + 'meter', '10.1.1.1')           # any key: the log is just empty
        appmod.db.session.commit()
    for q in ('period=billing', 'period=billing_prev', 'period=custom&from=2026-01-01&to=2026-01-31'):
        j = client.get('/admin/heatpump/cost?' + q).get_json()
        assert j['configured'] and j['until'] > j['since'] and j['categories']['grid']['kwh'] == 0
    assert 'error' in client.get('/admin/heatpump/cost?period=custom&from=2026-02-01&to=2026-01-01').get_json()
    assert 'error' in client.get('/admin/heatpump/cost?period=custom').get_json()


def test_heatpump_on_hall_plan(client, monkeypatch):
    _login(client, 'hp_admin')
    r = client.post('/admin/hall/equipment/save', json={'kind': 'heatpump', 'name': 'Термопомпа', 'x': 5, 'z': 3,
                                                        'width': 1, 'depth': 0.8, 'height': 1.4, 'elevation': 0, 'rotation': 0})
    assert r.status_code == 200 and r.get_json()['kind'] == 'heatpump' and r.get_json()['ref_id'] is None
    monkeypatch.setitem(appmod._heatpump_live, 'online', True)
    monkeypatch.setitem(appmod._heatpump_live, 'data', {'Temp. Vorlauf': 38.4, 'Temp. Ruecklauf': 36.1, 'Verdichter': True})
    live = client.get('/admin/hall/live').get_json()['heatpump']
    assert live['online'] and live['vorlauf'] == 38.4 and live['compressor'] is True and live['power'] is None
    assert 'power' in client.get('/admin/heatpump/data').get_json()


def test_convector_circuit_makes_pipe_links(client):
    _login(client, 'hp_admin')
    with flask_app.app_context():
        c = appmod.Convector(name='QA конвектор', host='10.0.0.9')
        db.session.add(c)
        db.session.commit()
        cid = c.id
    base = {'name': 'QA конвектор', 'connection_type': 'ip', 'host': '10.0.0.9', 'device_type': 'shelly_gen1', 'relay_channel': '0'}
    assert client.get(f'/admin/convectors/{cid}/edit').status_code == 200

    def pipes():
        with flask_app.app_context():
            return sorted(l['kind'] for l in appmod._hall_links() if l['a'] == ['heatpump', None] and l['b'] == ['convector', cid])

    assert pipes() == []
    client.post(f'/admin/convectors/{cid}/update', data=dict(base, heatpump_circuit='heating'))
    assert pipes() == ['heat']
    client.post(f'/admin/convectors/{cid}/update', data=dict(base, heatpump_circuit='both'))
    assert pipes() == ['cool', 'heat']
    client.post(f'/admin/convectors/{cid}/update', data=dict(base))                     # field absent: unchanged
    assert pipes() == ['cool', 'heat']
    client.post(f'/admin/convectors/{cid}/update', data=dict(base, heatpump_circuit='x'))   # invalid -> cleared
    assert pipes() == []


def test_cost_settings_mqtt_meter(client):
    _login(client, 'hp_admin')
    with flask_app.app_context():
        db.session.add(appmod.ShellyDevice(name='tp', host=None, mqtt_topic='shellies/tp_em3', connection_type='mqtt'))
        db.session.commit()
    data = {'meter': 'shellies/tp_em3', 'price_day': '0.17', 'price_night': '0.17', 'night_from': '22', 'night_to': '6'}
    r = client.post('/admin/heatpump/cost-settings', data=data, follow_redirects=True)
    with flask_app.app_context():
        assert appmod._heatpump_cost_cfg()['meter'] == 'shellies/tp_em3', r.get_data(as_text=True)[:3000]


def test_central_supply_relay_and_fault_banner(client, monkeypatch):
    """The meter's relay is the pump's central supply: state + switching (Gen1 over HTTP), refused for non-admins, logged; an active pump fault
    shows a banner on every page for admins."""
    from app import ShellyDevice, EditableText
    with flask_app.app_context():
        if not ShellyDevice.query.filter_by(host='10.9.9.9').first():
            db.session.add(ShellyDevice(name='Помпа', host='10.9.9.9', connection_type='ip'))
        row = EditableText.query.filter_by(key='settings.heatpump_meter').first() or EditableText(key='settings.heatpump_meter')
        row.content = '10.9.9.9'
        db.session.add(row)
        db.session.commit()
    state = {'on': True}
    seen = []
    monkeypatch.setattr(appmod, '_shelly_get_status', lambda host, timeout=None: {'relays': [{'ison': state['on']}]})
    monkeypatch.setitem(appmod._shelly_gen_cache, '10.9.9.9', 'gen1')

    class _R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b''

    def fake_open(url, timeout=None):
        seen.append(url)
        state['on'] = url.endswith('turn=on')
        return _R()
    monkeypatch.setattr(appmod.urllib.request, 'urlopen', fake_open)
    _login(client, 'hp_worker')
    assert client.post('/admin/heatpump/relay', data={'on': '0'}).status_code == 302
    client.get('/logout')
    _login(client, 'hp_admin')
    assert client.get('/admin/heatpump/relay').get_json() == {'available': True, 'is_on': True, 'error': None}
    r = client.post('/admin/heatpump/relay', data={'on': '0'})
    assert r.get_json()['is_on'] is False and seen == ['http://10.9.9.9/relay/0?turn=off']
    assert client.post('/admin/heatpump/relay', data={'on': '1'}).get_json()['is_on'] is True
    monkeypatch.setattr(appmod, '_shelly_get_status', lambda host, timeout=None: {'relays': []})
    assert client.get('/admin/heatpump/relay').get_json()['available'] is False
    # fault banner on any page
    monkeypatch.setitem(appmod._heatpump_live, 'online', True)
    monkeypatch.setitem(appmod._heatpump_live, 'data', {'Stoerung': False})
    assert 'АВАРИЯ' not in client.get('/admin/heatpump').get_data(as_text=True)
    monkeypatch.setitem(appmod._heatpump_live, 'data', {'Stoerung': True})
    monkeypatch.setitem(appmod._heatpump_live, 'slow', {'last_fault': {'text': 'Hochdruck'}})
    page = client.get('/dashboard').get_data(as_text=True)
    assert 'Термопомпа: АВАРИЯ - Hochdruck' in page


def test_notifications_in_one_field_under_main_menu(client, monkeypatch):
    """Flash messages and alerts are printed once, in the field under the main menu (above the section bar), never again in the page itself."""
    _login(client, 'hp_admin')
    monkeypatch.setitem(appmod._heatpump_live, 'online', True)
    monkeypatch.setitem(appmod._heatpump_live, 'data', {'Stoerung': True})
    with client.session_transaction() as s:
        s['_flashes'] = [('success', 'Тест-съобщение-123')]
    page = client.get('/admin/heatpump').get_data(as_text=True)
    assert page.count('Тест-съобщение-123') == 1
    assert page.index('notify-field') < page.index('Тест-съобщение-123') < page.index('class="subnav"')
    assert page.index('АВАРИЯ') < page.index('class="subnav"')
    assert 'Тест-съобщение-123' not in client.get('/admin/heatpump').get_data(as_text=True)      # consumed
    # never printed: hidden for print on every page, print documents included
    assert '<div class="notify-field no-print">' in page
    assert '@media print { .notify-field { display: none !important; } }' in page


def test_history_on_periods_for_pumps_and_compressor(client):
    """Compressor / pumps as on-periods: every minute row (not thinned), a gap > 5 min ends a period, only keys the pump
    reports, a period still running ends at the last row."""
    R = lambda ts, **d: HeatPumpReading(ts=ts, data_json=json.dumps(d))
    rows = [R(0, Verdichter=False, Heizkreispumpe=True), R(60, Verdichter=True, Heizkreispumpe=True),
            R(120, Verdichter=True, Heizkreispumpe=False), R(180, Verdichter=False, Heizkreispumpe=False),
            R(240, Verdichter=True, Heizkreispumpe=True), R(1000, Verdichter=True, Heizkreispumpe=True),
            R(1060, Verdichter=True, Heizkreispumpe=True)]
    on = appmod._heatpump_on_periods(rows)
    assert on == {'Verdichter': [[60, 180], [240, 240], [1000, 1060]],
                  'Heizkreispumpe': [[0, 120], [240, 240], [1000, 1060]]}
    assert appmod._heatpump_on_periods([]) == {}
    _login(client, 'hp_admin')
    assert 'On' in client.get('/admin/heatpump/history?hours=1').get_json()


# ---------------- Restart of the RS232 -> Ethernet converter (2026-11-29) ----------------
@pytest.fixture
def conv(client, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv('NETWORK_API_ENCRYPTION_KEY', Fernet.generate_key().decode())
    calls = []
    state = {'login_page': 'ok', 'reset_raises': False, 'down': False, 'cookies': []}

    def fake_http(host, path, cookie=None):
        """Like the real TX1022: the login sets ICPlusCookie, reset.cgi without it says "Invalid User name or Password"."""
        calls.append((host, path))
        state['cookies'].append(cookie)
        if state['down']:
            raise OSError('timed out')
        if path.startswith('/cgi/login.cgi'):
            if state['login_page'] == 'bad':
                return 'Invalid User name or Password', cookie
            return '<frameset>', 'ICPlusCookie=abc'
        if cookie != 'ICPlusCookie=abc':
            return 'Error Invalid User name or Password', cookie
        if path == '/cgi/reset.cgi':                              # the confirmation form only
            return '<FORM ACTION="/cgi/reset.cgi"><input name="reset" value="ture">', cookie
        if state['reset_raises']:
            raise ConnectionResetError()
        return 'ok', cookie
    monkeypatch.setattr(appmod, '_heatpump_conv_http', fake_http)
    monkeypatch.setitem(appmod._heatpump_conv, 'last', None)
    monkeypatch.setitem(appmod._heatpump_restart, 'running', False)
    monkeypatch.setitem(appmod._heatpump_relay_cache, 'is_on', None)
    _login(client, 'hp_admin')
    with flask_app.app_context():
        appmod._heatpump_save_setting(appmod.HEATPUMP_HOST_KEY, '10.0.0.5:23')
        db.session.commit()
    return client, calls, state


CFG = {'conv_after_min': '5', 'conv_attempts': '2', 'conv_every_min': '10'}


def test_converter_settings_and_manual_restart(conv):
    c, calls, state = conv
    c.post('/admin/heatpump/converter', data={'user': 'adm', 'password': 's3cret', 'auto': '1', **CFG})
    with flask_app.app_context():
        raw = appmod.get_text(appmod.HEATPUMP_CONV_PW_KEY, '')
        assert raw and 's3cret' not in raw                       # stored encrypted
        assert appmod._heatpump_conv_creds() == ('adm', 's3cret')
        assert appmod._heatpump_conv_cfg() == {'conv_after_min': 5, 'conv_attempts': 2, 'conv_every_min': 10}
    c.post('/admin/heatpump/converter', data={'user': 'adm', 'password': '', **CFG})   # blank = unchanged, auto off
    with flask_app.app_context():
        assert appmod._heatpump_conv_creds() == ('adm', 's3cret')
        assert appmod.get_text(appmod.HEATPUMP_CONV_AUTO_KEY, '') == '0'
    c.post('/admin/heatpump/converter', data={'user': 'zzz', 'password': 'new', **CFG, 'conv_attempts': '0'})
    with flask_app.app_context():                                 # out of range: nothing saved
        assert appmod._heatpump_conv_creds() == ('adm', 's3cret') and appmod._heatpump_conv_cfg()['conv_attempts'] == 2
    state['reset_raises'] = True                                  # the device reboots before it answers
    c.post('/admin/heatpump/converter/restart')
    assert [p for _, p in calls][1:] == ['/cgi/reset.cgi', '/cgi/reset.cgi?back=Reset&reset=ture'] and calls[0][0] == '10.0.0.5'
    assert state['cookies'] == [None, 'ICPlusCookie=abc', 'ICPlusCookie=abc']   # the login cookie goes with the reset
    assert appmod._heatpump_conv['ok'] is True
    state['login_page'] = 'bad'
    c.post('/admin/heatpump/converter/restart')
    assert appmod._heatpump_conv['ok'] is False and 's3cret' not in appmod._heatpump_conv['error']
    assert c.get('/admin/heatpump').status_code == 200


def test_converter_restart_requires_admin_and_credentials(conv):
    c, calls, _ = conv
    c.post('/admin/heatpump/converter/restart')
    assert calls == []                                            # no credentials yet
    c.get('/logout')
    _login(c, 'hp_worker')
    assert c.post('/admin/heatpump/converter', data={'user': 'x', 'password': 'y', **CFG}).status_code == 302
    with flask_app.app_context():
        assert appmod._heatpump_conv_creds() is None


def test_converter_watchdog_rules(conv):
    """after 5 min, every 10 min, 2 attempts per outage; a new outage starts the count over."""
    c, calls, _ = conv
    c.post('/admin/heatpump/converter', data={'user': 'adm', 'password': 's3cret', 'auto': '1', **CFG})
    now, out = 1_000_000.0, 1_000_000.0 - 400
    wd = lambda since, t: appmod._heatpump_conv_watchdog('10.0.0.5:23', since, t)
    wd(now - 200, now)                                           # offline only 200 s
    assert calls == []
    appmod._heatpump_relay_cache['is_on'] = False                # supply off: the pump is just unpowered
    wd(out, now)
    assert calls == []
    appmod._heatpump_relay_cache['is_on'] = None
    wd(out, now)
    assert len(calls) == 3 and appmod._heatpump_conv['auto'] is True and appmod._heatpump_conv['tries'] == 1
    wd(out, now + 300)                                           # inside the 10 min spacing
    assert len(calls) == 3
    wd(out, now + 700)                                           # attempt 2
    assert len(calls) == 6
    wd(out, now + 2000)                                          # attempts used up for this outage
    assert len(calls) == 6
    wd(now + 2500, now + 2700)                                   # new outage, but only 200 s long
    assert len(calls) == 6
    wd(now + 2500, now + 2900)                                   # new outage, 400 s: counts again
    assert len(calls) == 9 and appmod._heatpump_conv['tries'] == 1
    c.post('/admin/heatpump/converter', data={'user': 'adm', 'password': '', **CFG})
    wd(now + 9000, now + 20000)                                  # switched off
    assert len(calls) == 9
