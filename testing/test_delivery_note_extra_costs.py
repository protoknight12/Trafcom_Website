"""
pytest: extra costs (транспорт, мито...) on a supplier delivery note - `extra_costs_json` split over the chosen
lines by value (quantity when all are unpriced), stored per item (`extra_cost`) and on the note, the material lot
priced from the LANDED price, edit reprices in place, client receipts ignore it, invalid costs are skipped.

Run with:
    pytest testing/test_delivery_note_extra_costs.py -v
"""
import atexit
import json
import os
import tempfile

_db_fd, _db_path = tempfile.mkstemp(suffix='.db')
os.close(_db_fd)


def _cleanup_db_file():
    try:
        os.remove(_db_path)
    except OSError:
        pass  # Windows keeps the file locked while SQLAlchemy's pooled connection is open


atexit.register(_cleanup_db_file)

os.environ['SECRET_KEY'] = 'test-secret-key-not-for-production'
os.environ['DATABASE_URL'] = f'sqlite:///{_db_path}'

import pytest
from werkzeug.security import generate_password_hash

import app as appmod
from app import (app as flask_app, db, User, MaterialPrice, DeliveryNote, Client, limiter, seed_material_types)


@pytest.fixture
def admin_client():
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    limiter.reset()
    with flask_app.app_context():
        db.create_all()
        seed_material_types()
        db.session.add(User(username='qa_admin', password=generate_password_hash('irrelevant123'), role='admin'))
        db.session.add(MaterialPrice(key='steel', display_name='Стомана 2мм', cost_per_m2=0.0,
                                     cutting_speed_mm_per_min=2000, pierce_rate_per_min=30, type='sheets',
                                     thickness_mm=2.0, sheet_width_mm=1000, sheet_length_mm=2000))
        db.session.add(MaterialPrice(key='rod', display_name='Прът ⌀20', cost_per_m2=0.0, type='rods',
                                     sheet_width_mm=20, sheet_length_mm=6000))
        db.session.add(Client(name='Клиент ООД'))
        db.session.commit()
        c = flask_app.test_client()
        c.post('/login', data={'username': 'qa_admin', 'password': 'irrelevant123'})
        yield c
        db.session.remove()
        db.drop_all()


def _sheet(qty, price, item_id=None):
    return {'type': 'material', 'name': 'Стомана 2мм', 'material_key': 'steel', 'qty': qty, 'unit_price': price,
            'width': 1000, 'height': 2000, 'thickness': 2.0, 'material_type': 'sheets', 'item_id': item_id}


def _cost(name, amount, lines):
    return {'name': name, 'amount': amount, 'lines': lines}


def _post(client, lines, costs=None, url='/admin/delivery-notes/create', **form):
    if costs is not None:
        form['extra_costs_json'] = json.dumps(costs)
    return client.post(url, data={'items_json': json.dumps(lines), **form})


def _note():
    db.session.expire_all()
    return DeliveryNote.query.one()


def _lot_price(item):
    return db.session.get(MaterialPrice, item.target_id).price_per_unit


def test_split_by_value_and_lot_landed_price(admin_client):
    _post(admin_client, [_sheet(2, 100), _sheet(1, 50), _sheet(4, 25)], [_cost('Транспорт', 60, [0, 2])])
    note = _note()
    i0, i1, i2 = sorted(note.items, key=lambda i: i.id)
    assert i0.extra_cost == pytest.approx(40) and i2.extra_cost == pytest.approx(20)
    assert not i1.extra_cost
    assert [i.unit_price for i in (i0, i1, i2)] == [100, 50, 25]          # invoice prices stay
    assert [_lot_price(i) for i in (i0, i1, i2)] == [pytest.approx(120), 50, pytest.approx(30)]
    stored = json.loads(note.extra_costs_json)
    assert stored[0]['lines'] == [i0.id, i2.id]
    assert note.extra_costs[0]['name'] == 'Транспорт' and note.extra_costs_total == pytest.approx(60)
    assert appmod.delivery_note_total(note) == pytest.approx(410)


def test_overlapping_costs_add_up(admin_client):
    _post(admin_client, [_sheet(1, 100), _sheet(1, 100)],
          [_cost('Транспорт', 20, [0, 1]), _cost('Мито', 10, [0])])
    i0, i1 = sorted(_note().items, key=lambda i: i.id)
    assert i0.extra_cost == pytest.approx(20) and i1.extra_cost == pytest.approx(10)


def test_rounding_remainder_on_largest_share(admin_client):
    _post(admin_client, [_sheet(1, 10), _sheet(1, 10), _sheet(1, 10)], [_cost('Транспорт', 10, [0, 1, 2])])
    shares = sorted(i.extra_cost for i in _note().items)
    assert shares == [pytest.approx(3.333), pytest.approx(3.333), pytest.approx(3.334)]
    assert round(sum(shares), 3) == 10


def test_unpriced_lines_split_by_quantity(admin_client):
    _post(admin_client, [_sheet(1, None), _sheet(3, None)], [_cost('Транспорт', 40, [0, 1])])
    i0, i1 = sorted(_note().items, key=lambda i: i.id)
    assert i0.extra_cost == pytest.approx(10) and i1.extra_cost == pytest.approx(30)


def test_linear_line_landed_price_per_bar(admin_client):
    line = {'type': 'material', 'name': 'Прът ⌀20', 'material_key': 'rod', 'qty': 12, 'unit_price': 30,
            'width': 20, 'height': 6000, 'material_type': 'rods'}
    _post(admin_client, [line], [_cost('Транспорт', 10, [0])])
    item = _note().items[0]
    assert item.extra_cost == pytest.approx(10)
    assert appmod.delivery_item_landed_price(item) == pytest.approx(35)    # 30 + 10 / 2 bars
    assert _lot_price(item) == pytest.approx(35)


def test_edit_reprices_in_place_and_removal_restores(admin_client):
    _post(admin_client, [_sheet(2, 100)], [_cost('Транспорт', 20, [0])])
    note = _note()
    item = note.items[0]
    assert _lot_price(item) == pytest.approx(110)
    url = f'/admin/delivery-notes/{note.id}/edit'
    _post(admin_client, [_sheet(2, 100, item.id)], [_cost('Транспорт', 40, [0])], url=url)
    note = _note()
    assert MaterialPrice.query.filter_by(display_name='Стомана 2мм').count() == 1
    assert _lot_price(note.items[0]) == pytest.approx(120)
    _post(admin_client, [_sheet(2, 100, note.items[0].id)], [], url=url)
    note = _note()
    assert MaterialPrice.query.filter_by(display_name='Стомана 2мм').count() == 1
    assert _lot_price(note.items[0]) == pytest.approx(100) and not note.items[0].extra_cost


def test_client_receipt_ignores_extra_costs(admin_client):
    client_id = Client.query.one().id
    _post(admin_client, [_sheet(2, None)], [_cost('Транспорт', 20, [0])], client_id=client_id)
    note = _note()
    assert not note.items[0].extra_cost
    assert not note.extra_costs_json and note.extra_costs_total == 0


def test_invalid_cost_skipped_with_warning(admin_client):
    resp = _post(admin_client, [_sheet(1, 10)],
                 [_cost('', 5, [0]), _cost('Нула', 0, [0]), _cost('Грешен ред', 5, [99])])
    assert resp.status_code in (302, 303)
    with admin_client.session_transaction() as s:
        assert any(cat == 'warning' for cat, _msg in s.get('_flashes', []))
    note = _note()
    assert not note.items[0].extra_cost and not note.extra_costs
    assert note.extra_costs_total == 0


def test_print_and_list_pages(admin_client):
    """The share next to a unit price is PER UNIT (owner's report 2026-12-14: the whole share of 24 sheets stood
    next to the price of one); the whole share and its weight among all costs follow."""
    _post(admin_client, [_sheet(2, 100), _sheet(1, 100)], [_cost('Транспорт до склада', 30, [0, 1])])
    note = _note()
    i0, i1 = sorted(note.items, key=lambda i: i.id)
    assert i0.extra_cost == pytest.approx(20) and appmod.delivery_item_extra_per_unit(i0) == pytest.approx(10)
    assert appmod.delivery_item_extra_percent(i0) == pytest.approx(66.7)
    assert appmod.delivery_item_extra_percent(i1) == pytest.approx(33.3)
    html = admin_client.get(f'/admin/delivery-notes/{note.id}/print').get_data(as_text=True)
    assert 'Допълнителни разходи' in html and 'Транспорт до склада' in html
    assert 'вкл. разходи 10.00' in html and 'вкл. разходи 20.00 (66.7 %)' in html
    html = admin_client.get('/admin/delivery-notes').get_data(as_text=True)
    assert 'по фактура 100.00 € + 10.00 € разходи; общо 20.00 € = 66.7 %' in html


def test_unpriced_line_takes_lot_price_then_costs(admin_client):
    """A restock line with no typed price on a note WITH extra costs is priced from the picked lot
    (owner's request 2026-12-10: the unit prices we work with include the costs), so the landed price
    is lot price + share - not a lost share."""
    _post(admin_client, [_sheet(2, 100)], [])
    first = _note()
    _post(admin_client, [_sheet(2, None)], [_cost('Транспорт', 20, [0])])
    db.session.expire_all()
    note = DeliveryNote.query.filter(DeliveryNote.id != first.id).one()
    item = note.items[0]
    assert item.unit_price == pytest.approx(100) and item.extra_cost == pytest.approx(20)
    assert _lot_price(item) == pytest.approx(110)   # a new 110 € lot, the 100 € one untouched
    assert db.session.get(MaterialPrice, first.items[0].target_id).price_per_unit == pytest.approx(100)
    # without extra costs an unpriced restock line stays unpriced (unchanged rule)
    _post(admin_client, [_sheet(1, None)], [])
    db.session.expire_all()
    newest = DeliveryNote.query.order_by(DeliveryNote.id.desc()).first()
    assert newest.items[0].unit_price is None and newest.items[0].extra_cost is None
