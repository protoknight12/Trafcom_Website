"""
pytest: reporting production by bars ("отчитане по прътове") - an order line cut from a linear lot
(прът / тръба / профил with a known length) is reported bar by bar: an OrderCutSheet row whose
unit_qty is the bar's length in metres, its pieces per line and its remnant decision.

Run with:
    pytest testing/test_order_cut_bars.py -v
"""
import atexit
import json
import os
import tempfile
from datetime import datetime

_db_fd, _db_path = tempfile.mkstemp(suffix='.db')
os.close(_db_fd)


def _cleanup_db_file():
    try:
        os.remove(_db_path)
    except OSError:
        pass  # Windows keeps the file locked as long as SQLAlchemy's pooled connection is open


atexit.register(_cleanup_db_file)

os.environ['SECRET_KEY'] = 'test-secret-key-not-for-production'
os.environ['DATABASE_URL'] = f'sqlite:///{_db_path}'

import pytest
from werkzeug.security import generate_password_hash

import app as app_module
from app import (app as flask_app, db, User, Client, MaterialPrice, MaterialRequest, Detail, Order, OrderItem,
                 OrderMaterialReservation, OrderMaterialRemnant, OrderCutSheet, OrderCutSheetItem,
                 StockMovement, compose_material_name, _ledger_sum, limiter, seed_material_types)


@pytest.fixture
def ids():
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    limiter.reset()
    with flask_app.app_context():
        db.create_all()
        seed_material_types()
        admin = User(username='qa_admin', password=generate_password_hash('irrelevant123'), role='admin')
        owner = Client(name='Клиент А')
        db.session.add_all([admin, owner])
        db.session.flush()
        bar = dict(type='rods', cutting_speed_mm_per_min=None, sheet_width_mm=14, sheet_length_mm=3000)
        brass = MaterialPrice(key='brass', brand='Месинг', cost_per_m2=12, stock_quantity=21,
                              notes='Шестостен S14', **bar)
        round_ = MaterialPrice(key='round', brand='Месинг', cost_per_m2=12, stock_quantity=6, notes=None, **bar)
        for lot in (brass, round_):
            lot.display_name = compose_material_name(lot)
        brass_c = MaterialPrice(key='brass_c', display_name='Месинг клиент', cost_per_m2=0, stock_quantity=3,
                                owner_client_id=owner.id, **bar)
        sheet = MaterialPrice(key='sheet', display_name='Стомана 2мм', type='sheets', cutting_speed_mm_per_min=None,
                              sheet_width_mm=1000, sheet_length_mm=2000, thickness_mm=2, cost_per_m2=10,
                              stock_quantity=10)
        nolen = MaterialPrice(key='nolen', display_name='Прът без дължина', cost_per_m2=12, stock_quantity=5,
                              **{**bar, 'sheet_length_mm': None})
        lots = [brass, round_, brass_c, sheet, nolen]
        db.session.add_all(lots)
        db.session.flush()
        # the opening stock is in the ledger too, so _ledger_ok() can compare the sum with the stock
        db.session.add_all([StockMovement(target_type='material', target_id=lot.id, quantity=lot.stock_quantity,
                                          doc_kind='data') for lot in lots])

        def detail(name, material_key, width, height, **kw):
            return Detail(name=name, material_key=material_key, width=width, height=height, total_length=1,
                          pierce_count=1, calculated_price=1.0, stock_quantity=0, **kw)
        bolt = detail('Болт', 'brass', 14, 39)
        bush = detail('Втулка', 'brass', 14, 60)
        roundpin = detail('Щифт', 'round', 14, 39)
        cbolt = detail('Болт клиент', 'brass_c', 14, 100, owner_client_id=owner.id)
        plate = detail('Планка', 'sheet', 500, 400)
        db.session.add_all([bolt, bush, roundpin, cbolt, plate])
        db.session.flush()
        orders = {}
        for number, lines in (('ORD-B', [(bolt, 410), (bush, 50)]), ('ORD-B2', [(bolt, 100)]),
                              ('ORD-R', [(roundpin, 20)]), ('ORD-C', [(cbolt, 40)]), ('ORD-S', [(plate, 10)]),
                              ('ORD-OLD', [(bolt, 4)])):
            order = Order(order_number=number, user_id=admin.id, customer_name='QA', status='new')
            db.session.add(order)
            db.session.flush()
            items = [OrderItem(order_id=order.id, detail_id=d.id, quantity_ordered=q, unit_price=1.0) for d, q in lines]
            db.session.add_all(items)
            db.session.flush()
            orders[number] = (order.id, [i.id for i in items])
        db.session.commit()
        yield dict(owner=owner.id, brass=brass.id, round=round_.id, brass_c=brass_c.id, sheet=sheet.id,
                   nolen=nolen.id, bolt=bolt.id, bush=bush.id, roundpin=roundpin.id, cbolt=cbolt.id,
                   plate=plate.id, orders=orders)
        db.session.remove()
        db.drop_all()


@pytest.fixture
def c(ids):
    client = flask_app.test_client()
    client.post('/login', data={'username': 'qa_admin', 'password': 'irrelevant123'})
    return client


def _bar(c, order_id, material_id, counts, bar_mm=3000, usable_mm=0, scrap_mm=0):
    return c.post('/admin/production/cut-bars', data={'order_id': order_id, 'material_id': material_id,
                                                      'counts': json.dumps(counts), 'bar_mm': bar_mm,
                                                      'usable_mm': usable_mm, 'scrap_mm': scrap_mm})


def _undo(c, sheet_id):
    return c.post(f'/admin/production/cut-sheets/{sheet_id}/undo')


def _get(model, row_id):
    with flask_app.app_context():
        row = db.session.get(model, row_id)
        db.session.expunge(row)
        return row


def _stock(material_id):
    return _get(MaterialPrice, material_id).stock_quantity


def _bars(order_id):
    with flask_app.app_context():
        return [(s.id, s.seq, s.status, s.unit_qty, {f'{i.target_type}:{i.target_id}': i.quantity for i in s.items})
                for s in OrderCutSheet.query.filter_by(order_id=order_id).order_by(OrderCutSheet.seq)]


def _remnant_lots(name_part):
    with flask_app.app_context():
        return [(m.id, m.display_name, m.sheet_width_mm, m.sheet_length_mm, m.stock_quantity, m.cost_per_m2,
                 m.price_per_unit, m.owner_client_id, m.notes, m.source_material_id)
                for m in MaterialPrice.query.order_by(MaterialPrice.id)
                if ' - остатък' in m.display_name and name_part in m.display_name]


def _ledger_ok(material_id):
    with flask_app.app_context():
        stock = db.session.get(MaterialPrice, material_id).stock_quantity
        assert _ledger_sum('material', material_id) == pytest.approx(stock)


def test_cut_lot_kind(ids):
    from app import _cut_lot_kind
    with flask_app.app_context():
        assert _cut_lot_kind(db.session.get(MaterialPrice, ids['brass'])) == 'bar'
        assert _cut_lot_kind(db.session.get(MaterialPrice, ids['sheet'])) == 'sheet'
        assert _cut_lot_kind(db.session.get(MaterialPrice, ids['nolen'])) is None
        sheet = db.session.get(MaterialPrice, ids['sheet'])
        sheet.sheet_width_mm = None
        assert _cut_lot_kind(sheet) is None
        db.session.rollback()


def test_unit_qty_defaults_to_one_and_returned_units(ids):
    from app import _returned_units
    with flask_app.app_context():
        order_id = ids['orders']['ORD-S'][0]
        row = OrderCutSheet(order_id=order_id, material_id=ids['sheet'], seq=1)
        assert row.unit == 1.0
        row.unit_qty = 2.5
        assert row.unit == 2.5
        rem = OrderMaterialRemnant(order_id=order_id, material_id=ids['sheet'], sheets=1, scrap_count=0,
                                   returned_json=json.dumps([{'width': 500, 'height': 400, 'material_id': 7},
                                                             {'width': 500, 'height': 400, 'material_id': 7},
                                                             {'length': 1374, 'material_id': 9}]))
        assert dict(_returned_units(rem)) == {7: 2, 9: pytest.approx(1.374)}
        assert rem.is_bar is False


def test_linear_remnant_lot(ids):
    from app import _sheet_remnant_lot, stock_document
    with flask_app.app_context():
        brass = db.session.get(MaterialPrice, ids['brass'])
        order = db.session.get(Order, ids['orders']['ORD-B'][0])
        with stock_document('order', order):
            rem = _sheet_remnant_lot(brass, brass.sheet_width_mm, 1374)
            db.session.flush()
            assert rem.display_name == 'Прът Месинг ⌀14×1374 Шестостен S14 - остатък'
            assert (rem.notes, rem.type, rem.sheet_width_mm, rem.sheet_length_mm) == ('Шестостен S14', 'rods', 14, 1374)
            assert rem.cost_per_m2 == pytest.approx(12) and rem.price_per_unit == pytest.approx(12 * 1.374)
            assert rem.owner_client_id is None and rem.source_material_id == brass.id
            assert _sheet_remnant_lot(brass, brass.sheet_width_mm, 1374) is rem      # same length -> same lot
            rnd = _sheet_remnant_lot(db.session.get(MaterialPrice, ids['round']), 14, 1374)
            db.session.flush()
            assert rnd.id != rem.id and rnd.notes is None                             # hex and round never merge
            client = _sheet_remnant_lot(db.session.get(MaterialPrice, ids['brass_c']), 14, 500)
            db.session.flush()
            assert client.owner_client_id == ids['owner'] and (client.cost_per_m2 or 0) == 0
            # a remnant of a remnant: the new length, one suffix - composed and hand-made names alike
            again = _sheet_remnant_lot(rem, 14, 500)
            assert again.display_name == 'Прът Месинг ⌀14×500 Шестостен S14 - остатък'
            assert (again.sheet_length_mm, again.source_material_id) == (500, rem.id)
            assert _sheet_remnant_lot(client, 14, 300).display_name == 'Месинг клиент - остатък'
            db.session.rollback()


def test_full_size_piece_of_a_remnant_lot_is_its_own_lot(ids):
    from app import _sheet_remnant_lot, stock_document
    with flask_app.app_context():
        order = db.session.get(Order, ids['orders']['ORD-S'][0])
        source = MaterialPrice(key='sheet_rem', display_name='Стомана 2мм - остатък', type='sheets',
                               cutting_speed_mm_per_min=None, sheet_width_mm=1000, sheet_length_mm=2000,
                               thickness_mm=2, cost_per_m2=10, stock_quantity=1)
        db.session.add(source)
        db.session.flush()
        with stock_document('order', order):
            piece = _sheet_remnant_lot(source, 1000, 2000)
            db.session.flush()
            assert piece.id != source.id
            db.session.rollback()


def test_order_scrap_with_length_returns(ids):
    from app import _order_scrap
    with flask_app.app_context():
        order_id, (bolt_item, bush_item) = ids['orders']['ORD-B']
        brass = db.session.get(MaterialPrice, ids['brass'])
        for item_id, n, consumed in ((bolt_item, 60, 2.4), (bush_item, 5, 0.6)):
            item = db.session.get(OrderItem, item_id)
            item.quantity_produced, item.material_consumed, item.consumed_material_id = n, consumed, brass.id
        rem_lot = MaterialPrice(key='rem', display_name='x - остатък', type='rods', sheet_width_mm=14,
                                sheet_length_mm=300, cost_per_m2=12, stock_quantity=0.3)
        db.session.add(rem_lot)
        db.session.flush()
        db.session.add(OrderMaterialRemnant(order_id=order_id, material_id=brass.id, sheets=1, scrap_count=0,
                                            extra_taken=0.0, scrap_mm=60,
                                            returned_json=json.dumps([{'length': 300, 'material_id': rem_lot.id}])))
        db.session.flush()
        scrap = _order_scrap(db.session.get(Order, order_id))
        assert scrap == {brass: pytest.approx(3.0 - 0.3 - (60 * 0.039 + 5 * 0.06))}
        db.session.get(Detail, ids['bolt']).width = 0                       # a turned part: only a length
        assert _order_scrap(db.session.get(Order, order_id))[brass] == pytest.approx(3.0 - 0.3 - 2.64)
        db.session.rollback()


def test_one_bar_two_lines(c, ids):
    order_id, (bolt_item, bush_item) = ids['orders']['ORD-B']
    res = _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 60, f'item:{bush_item}': 5}, scrap_mm=360)
    assert res.get_json() == {'status': 'success', 'message': 'Отчетен прът 1.'}
    assert _stock(ids['brass']) == pytest.approx(18)
    bolt, bush = _get(OrderItem, bolt_item), _get(OrderItem, bush_item)
    assert (bolt.quantity_produced, bush.quantity_produced) == (60, 5)
    assert (_get(Detail, ids['bolt']).stock_quantity, _get(Detail, ids['bush']).stock_quantity) == (60, 5)
    assert bolt.consumed_material_id == bush.consumed_material_id == ids['brass']
    assert bolt.material_consumed == pytest.approx(3.0 * 2.34 / 2.64)
    assert bolt.material_consumed + bush.material_consumed == pytest.approx(3.0)
    [(sheet_id, seq, status, unit_qty, items)] = _bars(order_id)
    assert (seq, status, unit_qty, items) == (1, 'cut', 3.0, {f'item:{bolt_item}': 60, f'item:{bush_item}': 5})
    with flask_app.app_context():
        rem = OrderMaterialRemnant.query.filter_by(cut_sheet_id=sheet_id).one()
        assert (rem.sheets, rem.scrap_count, rem.extra_taken, rem.scrap_mm, rem.returned) == (1, 1, 0.0, 360, [])
        assert rem.is_bar
        assert db.session.get(Order, order_id).status == 'in_production'
    _ledger_ok(ids['brass'])


def test_remnant_becomes_a_lot_in_metres_and_merges_by_length(c, ids):
    order_id, (bolt_item, _) = ids['orders']['ORD-B']
    assert _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 32}, usable_mm=1374, scrap_mm=250).status_code == 200
    [(rid, name, w, length, stock, rate, unit_price, owner, notes, source)] = _remnant_lots('Месинг')
    assert (name, w, length, owner, notes, source) == (
        'Прът Месинг ⌀14×1374 Шестостен S14 - остатък', 14, 1374, None, 'Шестостен S14', ids['brass'])
    assert stock == pytest.approx(1.374) and rate == pytest.approx(12) and unit_price == pytest.approx(12 * 1.374)
    assert _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 32}, usable_mm=1374).status_code == 200
    assert _remnant_lots('Месинг')[0][4] == pytest.approx(2.748)
    r_order, (pin_item,) = ids['orders']['ORD-R']
    assert _bar(c, r_order, ids['round'], {f'item:{pin_item}': 20}, usable_mm=1374).status_code == 200
    assert len(_remnant_lots('Месинг')) == 2                      # the round bar's remnant is its own lot
    with flask_app.app_context():
        rem = OrderMaterialRemnant.query.filter_by(order_id=order_id).order_by(OrderMaterialRemnant.id).first()
        assert rem.scrap_count == 0 and rem.returned == [{'length': 1374, 'material_id': rid}]
    _ledger_ok(ids['brass'])
    _ledger_ok(rid)


def test_refusals_move_nothing(c, ids):
    order_id, (bolt_item, bush_item) = ids['orders']['ORD-B']
    k = f'item:{bolt_item}'
    for kwargs, part in (
        (dict(counts={k: 70}, usable_mm=1000), 'надхвърлят пръта'),              # 2730 + 1000 > 3000
        (dict(counts={k: 411}), 'остават'),
        (dict(counts={k: 0, f'item:{bush_item}': 0}), 'празен'),
        (dict(counts={k: 10}, usable_mm=5), 'под 10 мм'),
        (dict(counts={k: 10}, bar_mm=3001), 'по-дълъг'),
        (dict(counts={k: 10}, bar_mm=0), ''),
        (dict(counts={k: 1.5}), ''),
        (dict(counts={'item:999999': 1}), ''),
        (dict(counts={k: 10}, scrap_mm=-1), ''),
    ):
        res = _bar(c, order_id, ids['brass'], **kwargs)
        assert res.status_code == 400 and part in res.get_json()['message'], (kwargs, res.get_json())
    s_order, (plate_item,) = ids['orders']['ORD-S']
    assert _bar(c, s_order, ids['sheet'], {f'item:{plate_item}': 1}).status_code == 400     # not a bar lot
    assert _bar(c, order_id, ids['nolen'], {k: 1}).status_code == 400                        # no length
    assert _stock(ids['brass']) == 21 and _bars(order_id) == [] and _get(OrderItem, bolt_item).quantity_produced == 0
    with flask_app.app_context():
        assert OrderMaterialRemnant.query.count() == 0
        assert MaterialPrice.query.filter(MaterialPrice.display_name.like('%остатък%')).count() == 0


def test_shorter_bar_freezes_its_real_length(c, ids):
    order_id, (bolt_item, _) = ids['orders']['ORD-B']
    assert _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 30}, bar_mm=1374, scrap_mm=204).status_code == 200
    assert _stock(ids['brass']) == pytest.approx(21 - 1.374) and _bars(order_id)[0][3] == pytest.approx(1.374)
    with flask_app.app_context():
        db.session.get(MaterialPrice, ids['brass']).sheet_length_mm = 2500
        db.session.commit()
    assert _undo(c, _bars(order_id)[0][0]).get_json()['status'] == 'success'
    assert _stock(ids['brass']) == pytest.approx(21)


def test_coverage_is_per_bar_and_raises_no_request(c, ids):
    order_id, (bolt_item, bush_item) = ids['orders']['ORD-B']
    early_id, (early_item,) = ids['orders']['ORD-B2']
    with flask_app.app_context():
        db.session.get(MaterialPrice, ids['brass']).stock_quantity = 13
        db.session.commit()
    c.post(f'/admin/orders/{order_id}/confirm-material')          # reserves 410 x 0.039 + 50 x 0.06 = 18.99 m
    with flask_app.app_context():
        assert MaterialRequest.query.count() == 1                # the shortage at reservation time, as today
    assert _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 60, f'item:{bush_item}': 5}).status_code == 200
    assert _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 60, f'item:{bush_item}': 5}).status_code == 200
    assert _stock(ids['brass']) == pytest.approx(7)
    with flask_app.app_context():
        assert MaterialRequest.query.count() == 1                # no new request from the bar reports
        reserved = OrderMaterialReservation.query.filter_by(order_id=order_id).one().quantity
        assert reserved == pytest.approx(6 + 290 * 0.039 + 40 * 0.06)
    # an EARLIER open order reserving the lot comes first: 7 m on the shelf minus its 3.9 m leaves 3.1 >= 3 ...
    with flask_app.app_context():
        db.session.get(Order, early_id).created_at = datetime(2020, 1, 1)
        db.session.commit()
    c.post(f'/admin/orders/{early_id}/confirm-material')
    assert _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 60}).status_code == 200
    # ... and 4 m minus 3.9 m does not cover the next bar
    res = _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 60})
    assert res.status_code == 400 and 'не стига за прът' in res.get_json()['message']
    assert _stock(ids['brass']) == pytest.approx(4)


def test_client_lot_may_not_go_below_zero(c, ids):
    order_id, (item,) = ids['orders']['ORD-C']
    assert _bar(c, order_id, ids['brass_c'], {f'item:{item}': 25}, usable_mm=400).status_code == 200
    assert _stock(ids['brass_c']) == pytest.approx(0)
    rem = _remnant_lots('клиент')[0]
    assert rem[7] == ids['owner'] and (rem[5] or 0) == 0 and rem[4] == pytest.approx(0.4)
    res = _bar(c, order_id, ids['brass_c'], {f'item:{item}': 10})
    assert res.status_code == 400 and _stock(ids['brass_c']) == pytest.approx(0)


def test_undo_bar_reverses_everything_and_deletes_the_row(c, ids):
    order_id, (bolt_item, bush_item) = ids['orders']['ORD-B']
    _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 60, f'item:{bush_item}': 5}, scrap_mm=360)
    _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 32}, usable_mm=1374, scrap_mm=250)
    _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 60})
    second = _bars(order_id)[1][0]
    rem_id = _remnant_lots('Месинг')[0][0]
    res = _undo(c, second).get_json()
    assert res['status'] == 'success', res
    assert [(s[1], s[2]) for s in _bars(order_id)] == [(1, 'cut'), (3, 'cut')]      # the row is gone, numbers stay
    assert _stock(ids['brass']) == pytest.approx(21 - 6) and _stock(rem_id) == pytest.approx(0)
    assert _get(OrderItem, bolt_item).quantity_produced == 120 and _get(Detail, ids['bolt']).stock_quantity == 120
    assert _get(OrderItem, bolt_item).material_consumed + _get(OrderItem, bush_item).material_consumed == pytest.approx(6.0)
    with flask_app.app_context():
        assert OrderMaterialRemnant.query.filter_by(cut_sheet_id=second).count() == 0
        assert OrderMaterialRemnant.query.filter_by(order_id=order_id).count() == 2
    _ledger_ok(ids['brass'])
    _ledger_ok(rem_id)
    # the next bar is numbered after the last one
    _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 10}, usable_mm=1374)
    assert [s[1] for s in _bars(order_id)] == [1, 3, 4]
    # a used remnant lot refuses the undo
    with flask_app.app_context():
        db.session.get(MaterialPrice, rem_id).stock_quantity = 0.5
        db.session.commit()
    res = _undo(c, _bars(order_id)[-1][0])
    assert res.status_code == 400 and 'използван' in res.get_json()['message']
    assert len(_bars(order_id)) == 3


def test_bar_decision_has_no_promeni_and_field_is_refused(c, ids):
    order_id, (bolt_item, _) = ids['orders']['ORD-B']
    _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 32}, usable_mm=1374)
    with flask_app.app_context():
        rem_id = OrderMaterialRemnant.query.filter_by(order_id=order_id).one().id
    res = c.post(f'/admin/production/remnants/{rem_id}/undo', follow_redirects=True)
    assert 'Върни пръта' in res.get_data(as_text=True)
    with flask_app.app_context():
        assert OrderMaterialRemnant.query.filter_by(id=rem_id).count() == 1
    res = c.post('/admin/production', data={'target_type': 'item', 'target_id': bolt_item, 'produced_qty': '40'})
    assert res.status_code == 400 and 'Нов прът' in res.get_json()['message']
    assert _get(OrderItem, bolt_item).quantity_produced == 32


def test_old_way_without_bars_is_unchanged_and_then_refuses_a_bar(c, ids):
    order_id, (item,) = ids['orders']['ORD-OLD']
    res = c.post('/admin/production', data={'target_type': 'item', 'target_id': item, 'produced_qty': '2'})
    assert res.get_json()['status'] == 'success' and res.get_json()['remnant_prompt'] is None
    assert _stock(ids['brass']) == pytest.approx(21 - 2 * 0.039)
    res = _bar(c, order_id, ids['brass'], {f'item:{item}': 2})
    assert res.status_code == 400 and 'без отчет по прътове' in res.get_json()['message']


def test_sheet_remnant_decision_on_another_lot_does_not_block_bars(c, ids):
    order_id, (bolt_item, _) = ids['orders']['ORD-B']
    with flask_app.app_context():
        plate = OrderItem(order_id=order_id, detail_id=ids['plate'], quantity_ordered=5, unit_price=1.0)
        db.session.add(plate)
        db.session.commit()
        plate_item = plate.id
    assert _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 60}).status_code == 200
    res = c.post('/admin/production', data={'target_type': 'item', 'target_id': plate_item, 'produced_qty': '5'})
    assert res.get_json()['remnant_prompt']['material_id'] == ids['sheet']
    res = c.post('/admin/production/remnants', data={'order_id': order_id, 'material_id': ids['sheet'],
                                                     'sheets': json.dumps([{'action': 'scrap'}])})
    assert res.status_code == 200 and _stock(ids['sheet']) == pytest.approx(9)
    with flask_app.app_context():     # the group-level decision is really there
        assert OrderMaterialRemnant.query.filter_by(order_id=order_id, material_id=ids['sheet'], cut_sheet_id=None).count() == 1
    res = _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 60})
    assert res.status_code == 200, res.get_json()
    assert _stock(ids['brass']) == pytest.approx(21 - 6) and _get(OrderItem, bolt_item).quantity_produced == 120
    _ledger_ok(ids['brass'])


def test_order_delete_gives_bars_and_remnants_back(c, ids):
    order_id, (bolt_item, _) = ids['orders']['ORD-B']
    _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 32}, usable_mm=1374, scrap_mm=250)
    rem_id = _remnant_lots('Месинг')[0][0]
    res = c.post(f'/admin/orders/{order_id}/delete', follow_redirects=True)
    assert res.status_code == 200
    assert _stock(ids['brass']) == pytest.approx(21) and _stock(rem_id) == pytest.approx(0)
    assert _get(Detail, ids['bolt']).stock_quantity == 0 and _get(Order, order_id).deleted_at is not None
    _ledger_ok(ids['brass'])
    _ledger_ok(rem_id)


def test_cut_groups_describe_bars_and_the_report_renders(c, ids):
    from app import _order_cut_groups
    order_id, (bolt_item, bush_item) = ids['orders']['ORD-B']
    _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 32}, usable_mm=1374, scrap_mm=250)
    with flask_app.app_context():
        [g] = _order_cut_groups([db.session.get(Order, order_id)])[order_id]
        assert (g['kind'], g['bar_mm'], g['unit'], g['blocked'], g['editable']) == ('bar', 3000, 3.0, '', True)
        assert [(l['key'], l['needed'], l['produced'], l['length_mm']) for l in g['lines']] == [
            (f'item:{bolt_item}', 410, 32, pytest.approx(39)), (f'item:{bush_item}', 50, 0, pytest.approx(60))]
        [s] = g['sheets']
        assert (s['seq'], s['bar_mm'], s['usable_mm'], s['scrap_mm'], s['items']) == (
            1, 3000, 1374, 250, {f'item:{bolt_item}': 32})
        assert s['remnant_name'].endswith('1374 Шестостен S14 - остатък')
        s_order = ids['orders']['ORD-S'][0]
        [sg] = _order_cut_groups([db.session.get(Order, s_order)])[s_order]
        assert sg['kind'] == 'sheet' and sg['sheet_m2'] == pytest.approx(2.0)
    page = c.get('/admin/production').get_data(as_text=True)
    assert 'Прътове (' in page and 'Прътове: 1 отчетен' in page
    whole_card = page.split(f'id="order-{order_id}"')[1].split('</section>')[0]
    assert 'openCutBars(' in whole_card and 'Разкрой по листове (' not in whole_card
    card = page.split(f'id="order-{order_id}"')[1].split('class="cut-plan"')[0]
    assert 'Промени' not in card


def test_pieces_per_unit_detail_on_a_bar(c, ids):
    order_id, (bolt_item, _) = ids['orders']['ORD-B']
    with flask_app.app_context():
        db.session.get(Detail, ids['bolt']).pieces_per_unit = 60      # 3000 / 60 = 50 mm per piece
        db.session.commit()
    assert _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 61}).status_code == 400     # 61 x 50 > 3000
    assert _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 60}).status_code == 200
    with flask_app.app_context():
        from app import _order_cut_groups, _order_scrap
        order = db.session.get(Order, order_id)
        assert _order_cut_groups([order])[order_id][0]['lines'][0]['length_mm'] == pytest.approx(50)
        assert _order_scrap(order) == {}


def test_two_bars_number_up_and_undo_keeps_numbers(c, ids):
    order_id, (bolt_item, _) = ids['orders']['ORD-B']
    for _ in range(3):
        assert _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 10}).status_code == 200
    assert [s[1] for s in _bars(order_id)] == [1, 2, 3]
    assert _undo(c, _bars(order_id)[0][0]).get_json()['status'] == 'success'
    assert [s[1] for s in _bars(order_id)] == [2, 3]
    assert _bar(c, order_id, ids['brass'], {f'item:{bolt_item}': 10}).status_code == 200
    assert [s[1] for s in _bars(order_id)] == [2, 3, 4]
