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

    def read(self):
        """One reading, see reading()."""
        if not self.devices:
            self.plant = self._call('stations', pageNo=1)['list'][0]['plantCode']
            self.devices = {d['devTypeId']: d['id'] for d in self._call('getDevList', stationCodes=self.plant) if d['devTypeId'] in (INVERTER, METER)}
        plant = self._call('getStationRealKpi', stationCodes=self.plant)
        return reading(plant[0]['dataItemMap'] if plant else {}, self._device(INVERTER), self._device(METER))

    def month(self, ts):
        """{ISO date: kWh made} of the finished days of the month that `ts` (unix s) is in."""
        if not self.plant:
            self.plant = self._call('stations', pageNo=1)['list'][0]['plantCode']
        days = {datetime.fromtimestamp(r['collectTime'] / 1000).date().isoformat(): r['dataItemMap'].get('PVYield')
                for r in self._call('getKpiStationDay', stationCodes=self.plant, collectTime=int(ts * 1000))}
        return {d: kwh for d, kwh in days.items() if kwh is not None and d < date.today().isoformat()}


def reading(plant, inv, meter):
    """{power, load: kW; day, month, total: kWh; temperature; strings: [{n, u, i}]}; None = not reported.
    All that the panels make is sold to the grid; the meter measures only what the office uses (the owner, 2026-12-22), so the two are never
    added or subtracted. The meter reports the use as W with a minus."""
    power, watts = inv.get('active_power'), meter.get('active_power')
    return {'power': power, 'load': None if watts is None else round(-watts / 1000, 3),
            'day': plant.get('day_power'), 'month': plant.get('month_power'), 'total': inv.get('total_cap'), 'temperature': inv.get('temperature'),
            'strings': [{'n': n, 'u': inv[f'pv{n}_u'], 'i': inv.get(f'pv{n}_i') or 0} for n in range(1, 9) if inv.get(f'pv{n}_u') is not None]}
