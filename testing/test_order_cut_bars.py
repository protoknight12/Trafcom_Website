"""
pytest: reporting production by bars ("отчитане по прътове") - an order line cut from a linear lot
(прът / тръба / профил with a known length) is reported bar by bar: an OrderCutSheet row whose
unit_qty is the bar's length in metres, its pieces per line and its remnant decision.

Run with:
    pytest testing/test_order_cut_bars.py -v
"""
import atexit
import datetime
import json
import os
import tempfile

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
