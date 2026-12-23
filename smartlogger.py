"""Reads the office's solar installation straight from its Huawei SmartLogger3000 over Modbus TCP (port 502). Only function 03 (read holding
registers) is used - registers 404xx control the inverters and must never be written.

The answer has the shape and the names of fusionsolar.reading(), so everything that shows the cloud's readings shows these too. Compared with
the cloud on 2026-12-23: the counters, voltages and signs agree. The cloud has more (energy per MPPT, alarms, history), see app.py.

The inverter answers with the OLD SUN2000 register map (322xx); the one in today's documents (32016, 32080, 32106 ...) gives exception 3.
An address with no device behind it does not answer at all."""
from pymodbus.client import ModbusTcpClient

import fusionsolar

PLANT, INVERTER, METER = 0, 1, 11        # Modbus unit = the RS485 address of the device, 0 = the logger itself
ONLINE = 0xB001                          # register 65534 of every device
BLOCKS = {'plant': (PLANT, 40525, 2), 'plant_kwh': (PLANT, 40560, 4), 'inverter_link': (INVERTER, 65534, 1), 'inverter': (INVERTER, 32262, 60),
          'meter_link': (METER, 65534, 1), 'meter': (METER, 32260, 29), 'meter_kwh': (METER, 32335, 30)}


def _number(regs, first, address, size=1, gain=1, signed=True):
    """The value at a register address, None when the device marks it as not available."""
    value = 0
    for word in regs[address - first:address - first + size]:
        value = value << 16 | word
    top = 1 << 16 * size
    if value in (top - 1, top // 2 - 1) and size < 4 or value == top // 2:
        return None
    if signed and value >= top // 2:
        value -= top
    return value if gain == 1 else round(value / gain, 3)


def decode(blocks):
    """fusionsolar.reading() from {name of a block: its registers}."""
    plant = {'power': _number(blocks['plant'], 40525, 40525, 2, 1000), 'day': _number(blocks['plant_kwh'], 40560, 40562, 2, 10, False)}
    inv, meter = {'run_state': 0}, {}
    if blocks['inverter_link'][0] == ONLINE:
        get = lambda *a, **k: _number(blocks['inverter'], 32262, *a, **k)
        inv = {'run_state': 1, 'inverter_state': get(32287), 'elec_freq': get(32283, 1, 100), 'power_factor': get(32284, 1, 1000),
               'efficiency': get(32285, 1, 100), 'temperature': get(32286, 1, 10), 'active_power': get(32290, 2, 1000),
               'reactive_power': get(32292, 2, 1000), 'mppt_power': get(32294, 2, 1000), 'day_cap': get(32300, 2, 100, False),
               'month_cap': get(32302, 2, 100, False), 'total_cap': get(32306, 2, 100, False)}
        for k, (line, a) in enumerate(zip(('ab', 'bc', 'ca'), 'abc')):
            inv.update({line + '_u': get(32274 + k, 1, 10), a + '_u': get(32277 + k, 1, 10), a + '_i': get(32280 + k, 1, 10)})
        for n in range(1, 9):
            at = (32262 if n < 7 else 32302) + 2 * (n - 1)            # PV7 and PV8 are at 32314
            inv.update({f'pv{n}_u': get(at, 1, 10), f'pv{n}_i': get(at + 1, 1, 10)})
    if blocks['meter_link'][0] == ONLINE:
        now = lambda *a: _number(blocks['meter'], 32260, *a)
        kwh = lambda *a: _number(blocks['meter_kwh'], 32335, *a)
        minus = lambda v: None if v is None else -v                   # the logger counts the use as plus, the cloud as minus
        meter = {'active_power': minus(now(32278, 2)), 'reactive_power': minus(now(32280, 2)), 'power_factor': minus(now(32284, 1, 1000)),
                 'total_apparent_power': now(32287, 2, 1000), 'active_cap': kwh(32349, 4, 100), 'forward_reactive_cap': kwh(32353, 4, 100),
                 'reverse_active_cap': kwh(32357, 4, 100), 'reverse_reactive_cap': kwh(32361, 4, 100)}
        for k, (line, a) in enumerate(zip(('ab', 'bc', 'ca'), 'abc')):
            meter.update({a + '_u': now(32260 + 2 * k, 2, 100), line + '_u': now(32266 + 2 * k, 2, 100), a + '_i': now(32272 + 2 * k, 2, 10),
                          'active_power_' + a: minus(kwh(32335 + 2 * k, 2))})
    out = fusionsolar.reading({'day_power': inv.get('day_cap', plant['day']), 'month_power': inv.get('month_cap')}, inv, meter)
    if out['power'] is None:
        out['power'] = plant['power']                                 # the inverter sleeps at night
    return out


def read(host):
    """One reading; OSError / pymodbus' ModbusException when the logger does not answer."""
    client, blocks = ModbusTcpClient(host, port=502, timeout=4, retries=1), {}
    try:
        if not client.connect():
            raise ConnectionError('SmartLogger: no connection')
        for name, (unit, address, count) in BLOCKS.items():
            answer = client.read_holding_registers(address, count=count, device_id=unit)
            if answer.isError() or len(answer.registers) != count:
                raise ConnectionError(f'SmartLogger: {name}: {answer}')
            blocks[name] = answer.registers
    finally:
        client.close()
    return decode(blocks)


if __name__ == '__main__':
    import json
    import sys
    print(json.dumps(read(sys.argv[1]), indent=1))
