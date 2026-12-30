"""pytest: expected solar production - solar.py (geometry shared with static/js/sun_shade.js, clouds, shadows, the mountain), the stored met.no
forecast (WeatherHour) and /admin/solar-roof/forecast (expected next to the inverters' log, snow, a full battery, roles).

    python -m pytest testing/test_solar_forecast.py -q
"""
import json
import os
import re
import shutil
import subprocess
import time
from datetime import date, datetime, timedelta

import pytest

from flask import g

import app as appmod
import solar
from app import app, db, ModbusDevice, SolarPanel, SolarPanelModel, SolarDay, SolisReadingLog, User, WeatherHour, _solar_days, _solar_forecast, _solar_sum, _weather_store

app.config['WTF_CSRF_ENABLED'] = False
PANELS = tuple((s, r, c, 1, 575.0) for s in (0, 1) for r in range(1, 6) for c in range(1, 18))
NOON = {'azimuth': 175, 'altitude': 45}


def total(sun=NOON, cloud=0.0, temp=10, **kw):
    out = solar.power(PANELS, sun, 100, cloud, temp, **kw)
    return [sum(w for (s, _), w in out.items() if s == i) for i in (0, 1)]


def test_geometry_is_the_same_as_in_the_maps():
    js = open(os.path.join(app.static_folder, 'js', 'sun_shade.js'), encoding='utf-8').read()
    nums = lambda pat: [float(x) for x in re.search(pat, js).groups()]
    assert nums(r'RISE = ([\d.]+), HALL_AZ = (\d+)') == [solar.RISE, solar.HALL_AZ]
    back1, front1 = nums(r'\(back \? ([\d.]+) : ([\d.]+)\) \+ \(col - 1\)')
    back2, front2 = nums(r'\(back \? ([\d.]+) : ([\d.]+)\) \+ \(col - 12\)')
    assert [solar.solar_x(b, 1, c, 2) for b, c in ((True, 1), (False, 1), (True, 12), (False, 12))] == [back1, front1, back2, front2]
    assert [solar.solar_x(True, 1, 15, 2)] == nums(r'return ([\d.]+) \+ \(col - 15 - eave\)')
    x, = nums(r'body\.position\.x = ([\d.]+)')
    depth, = nums(r'depth: ([\d.]+)')
    assert solar.CAP[:2] == (x, x + depth)
    cx, = nums(r'chimney\.position\.set\(([\d.]+)')
    assert abs(sum(solar.CHIMNEY[:2]) / 2 - cx) < 0.01


def test_planned_modules_lie_on_the_roof_clear_of_the_mounted_ones():
    """plannedPanels() of sun_shade.js: 10 + 24, inside the gables, over no mounted module, the cap or the chimney; the future strings add up."""
    if not shutil.which('node'):
        pytest.skip('node is not installed')
    js = open(os.path.join(app.static_folder, 'js', 'sun_shade.js'), encoding='utf-8').read()
    code = ''.join(re.search(r'export (function %s\(.*?\n\})' % f, js, re.S).group(1) + '\n' for f in ('plannedPanels', 'solarX'))
    plan, rewired = json.loads(subprocess.run(['node', '-e', code + re.search(r'export (const REWIRED = .*)', js).group(1) + '\nconsole.log(JSON.stringify([plannedPanels(2.278), REWIRED]))'],
                                              capture_output=True, text=True, check=True).stdout)
    assert [len(p) for p in plan] == [10, 24]
    L = 2.278
    strings = [{1: 14, 2: 14, 3: 14, 4: 14, 5: 15, 6: 15}, {1: 15, 2: 15, 3: 15, 4: 15, 5: 15, 7: 11}]       # as wired on 2026-12-22
    for s in (0, 1):
        cols = lambda r: range(1, 18 + (r == 5))
        taken = {r: [solar.solar_x(s == 0, r, c, L) for c in cols(r)] for r in range(1, 6)}
        for r, x, n in plan[s]:
            assert 0.3 <= x and x + L <= solar.W - 0.3
            assert all(abs(x - t) > L - 0.01 for t in taken[r]), (s, r, x)
            assert s == 1 or x + L < solar.CHIMNEY[0] or x > solar.CAP[1]
            taken[r].append(x)
            strings[s][n] = strings[s].get(n, 0) + 1
        for r, c, n in rewired[s]:
            assert c in cols(r)
            strings[s][{0: 5, 1: 7}[s]] -= 1
            strings[s][n] += 1
    assert strings == [{n: 16 for n in range(1, 7)}, {1: 15, 2: 15, 3: 15, 4: 15, 5: 15, 6: 15, 7: 10, 8: 10}]


def test_power_physics():
    clear, peak = total(), 85 * 575
    assert 0.5 * peak < clear[1] < clear[0] < peak                       # noon sun: the south-west slope gives more
    assert clear[0] > total(cloud=0.7)[0] > total(cloud=1)[0] > 0.1 * clear[0]
    behind = total(open_=0)
    assert 0 < behind[0] < 0.25 * clear[0] and behind[0] == pytest.approx(behind[1])       # only diffuse light, the same on both slopes
    assert total(temp=30)[0] < clear[0] and total({'azimuth': 175, 'altitude': -1}) == [0, 0]
    assert solar.sun_open(180, -1) == 0 and solar.sun_open(180, 3.5) == 0.5 and solar.sun_open(120, 1) == solar.sun_open(165, 2) == 0 and solar.sun_open(120, 4) == solar.sun_open(200, 9) == 1
    # the cap shades its neighbours when the low sun stands behind it, not at noon; a block next to the hall can shade too
    near = ((0, 3, 13, 1, 575.0), (0, 3, 14, 1, 575.0))
    low = {'azimuth': 307, 'altitude': 5}                                # along the ridge, from the far gable
    assert solar.strings_light(near, 307, 5, 2.278, 1.134)[(0, 1)][1] <= 0.5 < 1 == solar.strings_light(near, 175, 45, 2.278, 1.134)[(0, 1)][1]
    assert solar.power(near, low, 100, 0, 10)[(0, 1)] > 0
    assert solar.strings_light(near, 217, 10, 2.278, 1.134, ((20, 45, -10, -5, 0, 30),))[(0, 1)][1] == 0


def raw_forecast(start, cloud=20, temp=5.0, rain=0.0, hours=60):
    rows = []
    for h in list(range(hours)) + list(range(hours, hours + 72, 6)):
        rows.append({'time': datetime.utcfromtimestamp(start + h * 3600).strftime('%Y-%m-%dT%H:%M:%SZ'), 'data': {
            'instant': {'details': {'cloud_area_fraction': cloud, 'air_temperature': temp}},
            ('next_1_hours' if h < hours else 'next_6_hours'): {
                'summary': {'symbol_code': 'cloudy'}, 'details': {'precipitation_amount': rain}}}})
    return {'properties': {'timeseries': rows}}


@pytest.fixture
def roof():
    with app.app_context():
        db.drop_all()
        db.create_all()
        model = SolarPanelModel(name='T', rated_power_w=575, length_mm=2278, width_mm=1134, thickness_mm=30)
        db.session.add(model)
        db.session.flush()
        invs = [ModbusDevice(name=f'Inv {i}', host=f'10.0.0.{i}', device_type='solis_s6', panel_model_id=model.id) for i in (1, 2)]
        db.session.add_all(invs)
        db.session.flush()
        for inv in invs:
            db.session.add_all([SolarPanel(inverter_device_id=inv.id, row=r, col=c, string_number=r) for r in range(1, 6) for c in range(1, 18)])
        db.session.commit()
        yield [i.id for i in invs]
        db.session.remove()


NOW = datetime(2026, 11, 7, 15, 0).timestamp()


def log_day(ids, day, part, soc=50):
    """The inverters' log of the hours 8-15: `part` of the expected clear-sky watts of each."""
    setup = appmod._solar_setup(ModbusDevice.query.order_by(ModbusDevice.id).all())
    for m in range(8 * 60, 15 * 60, 10):
        ts = (day + timedelta(minutes=m)).timestamp()
        w = appmod._solar_expected(setup, ts, 20, 5)
        for i, d in enumerate(ids):
            db.session.add(SolisReadingLog(device_id=d, ts=int(ts), pv_power=part * sum(v for (s, _), v in w.items() if s == i), battery_soc=soc, snapshot_json='{}'))
    db.session.commit()


def test_forecast_days_and_actual(roof):
    start = datetime(2026, 11, 7).timestamp()
    assert _weather_store(raw_forecast(start), now=start) == 72
    log_day(roof, datetime(2026, 11, 7), 1.0)
    f = _solar_forecast(NOW)
    days = {d['date']: d for d in f['days']}
    assert list(days)[-1] == '2026-11-11' and len(days) == 12                                  # a week back (satellite weather) + today + 4
    assert not days['2026-11-03']['typical'] and days['2026-11-03']['actual_kwh'] is None
    d = days[f['today']]
    assert f['snow'] == [1, 1] and d['limited'] == 0 and not d['snow'] and d['cloud'] == 20 and f['peak'] == [48.9, 48.9]
    assert 60 < d['kwh'][0] < d['clear_kwh'][0] * 1.05 and d['kwh'][1] < d['kwh'][0]
    assert sum(d['actual_kwh']) == pytest.approx(sum(d['kwh']), rel=0.12) and days['2026-11-08']['actual_kwh'] is None
    assert d['curve'][0][3] is None and any(p[3] for p in d['curve']) and d['curve'][-1][3] is None      # nothing after "now"
    assert set(f['now']) == {f'{i}-{m}' for i in roof for m in (1, 2, 3)} and min(f['now'].values()) > 0


def test_full_battery_and_snow(roof):
    start = datetime(2026, 11, 7).timestamp()
    _weather_store(raw_forecast(start, rain=0.5, temp=-3.0), now=start)
    log_day(roof, datetime(2026, 11, 7), 0.4, soc=99)
    f = _solar_forecast(NOW)
    today, tomorrow = f['days'][7], f['days'][8]
    assert today['limited'] > 200 and f['snow'] == [1, 1]            # held back, but more than any overcast day: not snow
    assert tomorrow['snow']                                             # snowfall in the forecast
    plain = tomorrow['kwh']
    db.session.query(SolisReadingLog).delete()
    log_day(roof, datetime(2026, 11, 7), 0.03, soc=99)
    f = _solar_forecast(NOW)
    assert max(f['snow']) < 0.05 and f['days'][8]['kwh'][0] < 0.05 * plain[0]
    WeatherHour.query.update({'temp': 12.0})
    db.session.commit()
    assert _solar_forecast(NOW)['snow'] == [1, 1]                           # too warm for snow


def test_weather_store_replaces_only_the_future(roof):
    start = datetime(2026, 11, 7).timestamp()
    _weather_store(raw_forecast(start), now=start)
    n = WeatherHour.query.count()
    _weather_store(raw_forecast(start, cloud=90), now=start + 5 * 3600 + 60)
    rows = {r.ts: r.cloud for r in WeatherHour.query}
    assert len(rows) == n and rows[start + 4 * 3600] == 20 and rows[start + 5 * 3600] == 90
    assert _weather_store({'properties': {'timeseries': []}}) == 0 and WeatherHour.query.count() == n


def test_weather_tick_never_raises(roof, monkeypatch):
    monkeypatch.setattr(appmod, '_hvac_weather', {'raw': {'broken': 1}, 'next': time.time() + 999, 'busy': False})
    appmod._weather_tick()
    monkeypatch.setitem(appmod._hvac_weather, 'raw', raw_forecast(time.time()))
    appmod._weather_tick()
    assert WeatherHour.query.count() > 60


def test_route_roles_and_no_data(roof):
    with app.app_context():
        for role in ('admin', 'worker'):
            db.session.add(User(username=role, password='x', role=role))
        db.session.commit()
        ids = {u.role: u.id for u in User.query}
    for role, ok in (('worker', False), ('admin', True)):
        g.pop('_login_user', None)                                         # the fixture's app context outlives a request
        c = app.test_client()
        with c.session_transaction() as s:
            s['_user_id'], s['_fresh'] = str(ids[role]), True
        r = c.get('/admin/solar-roof/forecast')
        assert (r.status_code == 200) == ok
        if ok:
            assert [d['typical'] for d in r.get_json()['days'][-1:]] == [True]                 # no forecast at all: today is a typical day
            for bad in ('date=x', 'date=2024-12-31', 'month=2026-13', 'year=2099', 'year=x'):
                assert c.get('/admin/solar-roof/forecast?' + bad).status_code == 400, bad
            assert c.get('/admin/solar-roof/forecast?date=2026-06-21').get_json()['day']['kwh'][0] > 100


def test_months_years_and_stored_days(roof):
    log_day(roof, datetime(2026, 11, 3), 0.5)
    first, last = date(2026, 11, 1), date(2026, 11, 30)
    days, missing = _solar_days(first, last, NOW)
    assert len(days) == 30 and missing == 0 and SolarDay.query.count() == 6             # only finished days are stored
    third = days['2026-11-03']
    assert third['actual_kwh'][0] > 0 and third['logged_kwh'][0] <= third['kwh'][0] and not third['typical']
    assert days['2026-11-20']['typical'] and days['2026-11-20']['actual_kwh'] is None
    total = _solar_sum(days.values())
    assert total['logged_days'] == 1 and total['actual_kwh'] == third['actual_kwh'] and total['logged_kwh'] == third['logged_kwh']
    assert total['kwh'][0] == pytest.approx(sum(d['kwh'][0] for d in days.values()), abs=0.1) and total['typical_days'] == 19
    # a stored day is not computed again; a long range is filled a few days at a time, the newest first
    db.session.get(SolarDay, '2026-11-03').data_json = json.dumps({**third, 'kwh': [1, 1]})
    db.session.commit()
    assert _solar_days(first, last, NOW)[0]['2026-11-03']['kwh'] == [1, 1]
    days, missing = _solar_days(date(2026, 10, 1), date(2026, 10, 31), NOW, limit=4)
    assert missing == 27 and list(days) == ['2026-10-28', '2026-10-29', '2026-10-30', '2026-10-31']


def test_year_is_plausible(roof):
    setup = appmod._solar_setup(ModbusDevice.query.order_by(ModbusDevice.id).all())
    year = [sum(appmod._solar_typical(setup, 2, m)[0]) * 30.4 for m in range(1, 13)]
    assert max(year) == max(year[4:8]) and min(year) in (year[0], year[11])             # summer high, midwinter low
    assert 900 < sum(year) / (2 * 85 * 0.575) < 1450                                    # kWh per kWp a year at this latitude
    h = appmod._solar_history()
    assert h['first'] == '2025-01-01' and len(h['typical']) == 12 and all(len(t['cloud']) == 8 for t in h['typical'])
    assert all(d is None or (0 <= d[0] <= 100 and -30 < d[1] < 45) for d in h['days'])


def test_high_clouds_let_the_sun_through():
    """met.no's total counts thin cirrus like a grey sky (30 December 2026: 60 % "clouds", all of them high, full sun)."""
    d = lambda low, medium, high: appmod._sun_cloud({'cloud_area_fraction': 99, 'cloud_area_fraction_low': low, 'cloud_area_fraction_medium': medium, 'cloud_area_fraction_high': high})
    assert d(0, 0, 60) == pytest.approx(18) and d(100, 0, 0) == 100 and d(50, 50, 0) == 75 and appmod._sun_cloud({'cloud_area_fraction': 40}) == 40
