"""Reads the office's solar installation from Huawei's cloud (FusionSolar "northbound" API). Reading only - nothing is ever set.
The account is made in FusionSolar > System > Company Management > Northbound Management, and the plant's owner has to switch on
"API Access" for the plant (else error 20056). Name and password: FUSIONSOLAR_USER / FUSIONSOLAR_PASSWORD in .env.

ponytail: one plant with one inverter and one power meter, which is what the office has."""
import json
import urllib.request
from datetime import date, datetime

BASE = 'https://eu5.fusionsolar.huawei.com/thirdData/'
INVERTER, METER = 1, 17          # Huawei's devTypeId
NOT_LOGGED_IN, TOO_OFTEN = 305, 407


class Error(Exception):
    def __init__(self, code, message):
        super().__init__(f'FusionSolar {code}: {message}')
        self.code = code


def _post(name, body, token=None):
    """(answer, headers) of one call."""
    req = urllib.request.Request(BASE + name, json.dumps(body).encode(), {'Content-Type': 'application/json', **({'XSRF-TOKEN': token} if token else {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read()), r.headers


class Client:
    def __init__(self, user, password):
        self.user, self.password = user, password
        self.token = self.plant = self.devices = None

    def _login(self):
        answer, headers = _post('login', {'userName': self.user, 'systemCode': self.password})
        if not answer.get('success') or not headers.get('XSRF-TOKEN'):
            raise Error(answer.get('failCode'), 'login refused')
        self.token = headers['XSRF-TOKEN']

    def _call(self, name, **body):
        for fresh in (False, True):
            if fresh or not self.token:
                self._login()
            answer, _ = _post(name, body, self.token)
            if answer.get('success'):
                return answer.get('data')
            if answer.get('failCode') != NOT_LOGGED_IN:
                break
        raise Error(answer.get('failCode'), answer.get('message') or name)

    def _device(self, kind):
        rows = self._call('getDevRealKpi', devIds=str(self.devices[kind]), devTypeId=kind) if kind in self.devices else None
        return rows[0]['dataItemMap'] if rows else {}

    def _station(self, name, **body):
        self.plant = self.plant or self._call('stations', pageNo=1)['list'][0]['plantCode']
        return self._call(name, stationCodes=self.plant, **body) or []

    def read(self):
        """One reading, see reading()."""
        if not self.devices:
            self.devices = {d['devTypeId']: d['id'] for d in self._station('getDevList') if d['devTypeId'] in (INVERTER, METER)}
        plant = self._station('getStationRealKpi')
        return reading(plant[0]['dataItemMap'] if plant else {}, self._device(INVERTER), self._device(METER))

    def month(self, ts):
        """{ISO date: its whole daily report} of the finished days of the month that `ts` (unix s) is in. PVYield = kWh made, buyPower = kWh the
        meter counted (what the office used), power_profit = the income at the price set in FusionSolar, currency unknown."""
        days = {datetime.fromtimestamp(r['collectTime'] / 1000).date().isoformat(): _known(r['dataItemMap'])
                for r in self._station('getKpiStationDay', collectTime=int(ts * 1000))}
        return {d: report for d, report in days.items() if 'PVYield' in report and d < date.today().isoformat()}

    def hours(self, ts):
        """[{h: hour, ...its report}] of the day that `ts` (unix s) is in; the consumption is not in it."""
        return [{'h': datetime.fromtimestamp(r['collectTime'] / 1000).hour, **_known(r['dataItemMap'])}
                for r in self._station('getKpiStationHour', collectTime=int(ts * 1000))]

    def alarms(self, since, until):
        """The active alarms raised between two unix times (s), as Huawei gives them."""
        return self._station('getAlarmList', beginTime=int(since * 1000), endTime=int(until * 1000), language='en_US')


def _known(report):
    return {k: v for k, v in report.items() if v is not None}


def reading(plant, inv, meter):
    """{power, load: kW; day, month, total, used: kWh; temperature; strings: [{n, u, i}]; raw: all that was reported}; None = not reported.
    `total` and `used` are the counters of the inverter and of the meter.
    All that the panels make is sold to the grid; the meter measures only what the office uses (the owner, 2026-12-22), so the two are never
    added or subtracted. The meter reports the use as W with a minus."""
    power, watts = inv.get('active_power'), meter.get('active_power')
    return {'power': power, 'load': None if watts is None else round(-watts / 1000, 3),
            'day': plant.get('day_power'), 'month': plant.get('month_power'), 'total': inv.get('total_cap'), 'temperature': inv.get('temperature'),
            'used': meter.get('reverse_active_cap'), 'raw': {'plant': _known(plant), 'inverter': _known(inv), 'meter': _known(meter)},
            'strings': [{'n': n, 'u': inv[f'pv{n}_u'], 'i': inv.get(f'pv{n}_i') or 0} for n in range(1, 9) if inv.get(f'pv{n}_u') is not None]}
