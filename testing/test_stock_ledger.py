"""
pytest: the stock ledger (StockMovement) - every _bump_stock() on a persistent row writes one row pointing at the
active document (stock_document() / set_stock_document(), inner wins), a bump with no document raises in tests,
plain objects write nothing, _drop_stock_rows() / _ledger_sum().

Run with:
    py -m pytest testing/test_stock_ledger.py -q
"""
import json

import pytest
from flask import g
from werkzeug.security import generate_password_hash

from app import (app as flask_app, db, User, Client, MaterialPrice, MaterialTransfer, Detail, Product, StockMovement,
                 DeliveryNote, ClientDeliveryNote, ProductionOrder, Order, OrderItem, OrderItemComponent,
                 OrderMaterialRemnant,
                 OrderCutSheet, TRANSFER_LOT_IDENTITY,
                 limiter, seed_material_types, _bump_stock, stock_document, set_stock_document, _drop_stock_rows,
                 _ledger_sum)


def _route_with_document():
    set_stock_document('data')
    _bump_stock(_steel(), 1)
    db.session.commit()
    return 'ok'


def _route_without_document():
    _bump_stock(_steel(), 1)
    return 'ok'


flask_app.add_url_rule('/_qa/bump-with-doc', '_qa_bump_with_doc', _route_with_document)
flask_app.add_url_rule('/_qa/bump-without-doc', '_qa_bump_without_doc', _route_without_document)


@pytest.fixture
def env():
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    limiter.reset()
    with flask_app.app_context():
        db.create_all()
        seed_material_types()
        db.session.add(User(username='qa_admin', password=generate_password_hash('irrelevant123'), role='admin'))
        db.session.add(User(username='qa_worker', password=generate_password_hash('irrelevant123'), role='worker'))
        db.session.add(Client(name='Клиент А'))
        db.session.add(MaterialPrice(key='steel', display_name='Стомана 2мм', cost_per_m2=25.0, price_per_unit=50.0,
                                     cutting_speed_mm_per_min=2000, pierce_rate_per_min=30, type='sheets',
                                     thickness_mm=2.0, sheet_width_mm=1000, sheet_length_mm=2000, brand='DC01',
                                     weight_kg=31.4, stock_quantity=10, erp_number=1))
        db.session.add(Detail(name='Планка', material_key='steel', width=100, height=50, total_length=300,
                              pierce_count=1, calculated_price=1.0))
        db.session.add(Product(name='Кутия'))
        db.session.commit()
        yield flask_app.test_client()
        db.session.remove()
        db.drop_all()


def _steel():
    return MaterialPrice.query.filter_by(key='steel').one()


def _client_a():
    return Client.query.filter_by(name='Клиент А').one().id


def test_bump_without_document_raises_in_tests(env):
    with pytest.raises(RuntimeError):
        _bump_stock(_steel(), 1)
    db.session.rollback()


def test_bump_writes_one_row_per_call(env):
    with stock_document('data', note='тест'):
        _bump_stock(_steel(), 2)
        _bump_stock(_steel(), -0.5)
    db.session.commit()
    rows = StockMovement.query.filter_by(target_type='material', target_id=_steel().id).order_by(StockMovement.id).all()
    assert [r.quantity for r in rows] == [2, -0.5] and rows[0].doc_kind == 'data' and rows[0].doc_id is None
    assert rows[0].note == 'тест' and rows[0].user_id is None


def test_inner_document_wins_and_instance_id_is_read_after_flush(env):
    t = MaterialTransfer(number=7, to_client_id=_client_a(), created_by_id=None)
    db.session.add(t)
    with stock_document('data'):
        with stock_document('transfer', t):
            _bump_stock(_steel(), -1)
    db.session.commit()
    row = StockMovement.query.one()
    assert (row.doc_kind, row.doc_id) == ('transfer', t.id)


def test_plain_object_needs_no_document(env):
    loose = Detail(name='x')
    assert _bump_stock(loose, 3) == 3 and StockMovement.query.count() == 0


def test_drop_rows_and_ledger_sum(env):
    with stock_document('transfer', 5):
        _bump_stock(_steel(), -4)
    with stock_document('data'):
        _bump_stock(_steel(), 1)
    assert _ledger_sum('material', _steel().id) == -3
    assert _drop_stock_rows('transfer', 5) == 1 and _ledger_sum('material', _steel().id) == 1


def test_route_document_does_not_leak_into_the_next_request(env):
    assert env.get('/_qa/bump-with-doc').status_code == 200
    assert not g.get('_stock_docs')            # the request's stack ended with it (same app context)
    assert StockMovement.query.one().doc_kind == 'data'
    with pytest.raises(RuntimeError):
        env.get('/_qa/bump-without-doc')
    db.session.rollback()


def test_set_inside_block_does_not_unbalance_it(env):
    with stock_document('transfer', 5):
        set_stock_document('data')
    assert g._stock_docs == [('data', None, None)]


# ---------- Task 2: every stock-moving route names its document; lot lineage ----------

SEED = {('material', 'steel'): 10}   # stock the fixture seeds without a ledger row


def _login(role):
    c = flask_app.test_client()
    c.post('/login', data={'username': f'qa_{role}', 'password': 'irrelevant123'})
    return c


def _admin_id():
    return User.query.filter_by(username='qa_admin').one().id


def _stock(mid):
    db.session.expire_all()
    return db.session.get(MaterialPrice, mid).stock_quantity


def _post_transfer(c, from_owner, to_owner, lines):
    return c.post('/admin/material-transfers/create', data={
        'from_owner': '' if from_owner is None else str(from_owner),
        'to_owner': '' if to_owner is None else str(to_owner),
        'items_json': json.dumps([{'material_id': m, 'qty': q} for m, q in lines])})


def _note_line(qty, item_id=None):
    """A delivery-note line for 'steel' without a price (the same lot, no new price lot)."""
    return {'type': 'material', 'name': 'Стомана 2мм', 'material_key': 'steel', 'qty': qty, 'unit_price': None,
            'width': 1000, 'height': 2000, 'thickness': 2.0, 'material_type': 'sheets', 'item_id': item_id}


def _order(qty=10, number='ORD-L-1'):
    """An order of `qty` x 'Планка' (cut from 'steel'); returns (order id, item id)."""
    order = Order(order_number=number, user_id=_admin_id(), customer_name='QA', status='new')
    db.session.add(order)
    db.session.flush()
    item = OrderItem(order_id=order.id, detail_id=Detail.query.filter_by(name='Планка').one().id,
                     quantity_ordered=qty, unit_price=5.0)
    db.session.add(item)
    db.session.commit()
    return order.id, item.id


def _assert_sums():
    """Every material / detail / product: its ledger rows add up to its stock minus the seeded stock."""
    db.session.expire_all()
    for model, kind, label in ((MaterialPrice, 'material', 'key'), (Detail, 'detail', 'name'),
                               (Product, 'product', 'name')):
        for row in model.query.all():
            seed = SEED.get((kind, getattr(row, label)), 0)
            assert _ledger_sum(kind, row.id) == pytest.approx((row.stock_quantity or 0) - seed), (kind, row.id)


def test_transfer_writes_rows_and_lineage_and_delete_drops_them(env):
    c = _login('admin'); a = _client_a(); steel = _steel()
    _post_transfer(c, None, a, [(steel.id, 3)])
    t = MaterialTransfer.query.one(); lot = MaterialPrice.query.filter_by(owner_client_id=a).one()
    assert lot.source_material_id == steel.id
    assert {(r.target_id, r.quantity) for r in StockMovement.query.filter_by(doc_kind='transfer', doc_id=t.id)} == {(steel.id, -3), (lot.id, 3)}
    assert StockMovement.query.filter_by(doc_kind='transfer').first().user_id == _admin_id()
    _assert_sums()
    c.post(f'/admin/material-transfers/{t.id}/delete')
    assert StockMovement.query.count() == 0 and _stock(steel.id) == 10 == _ledger_sum('material', steel.id) + 10
    _assert_sums()
    # the lot the client lot came from cannot be deleted while it points at it (the detail on steel goes first)
    db.session.delete(Detail.query.filter_by(name='Планка').one())
    db.session.commit()
    html = c.post('/admin/materials/steel/delete', follow_redirects=True).get_data(as_text=True)
    assert 'партида, произлязла от нея' in html and MaterialPrice.query.filter_by(key='steel').count() == 1


def test_delivery_note_create_edit_delete(env):
    # create: one row per line (+5 steel); edit to 7: rows rewritten, exactly one row (+7); delete: no rows, stock 10
    c = _login('admin'); steel_id = _steel().id
    c.post('/admin/delivery-notes/create', data={'items_json': json.dumps([_note_line(5)])})
    note = DeliveryNote.query.one(); note_id = note.id
    assert [(r.target_id, r.quantity) for r in StockMovement.query.filter_by(doc_kind='delivery_note', doc_id=note_id)] \
        == [(steel_id, 5)]
    _assert_sums()
    c.post(f'/admin/delivery-notes/{note_id}/edit', data={'items_json': json.dumps([_note_line(7, note.items[0].id)])})
    assert _stock(steel_id) == 17
    assert [r.quantity for r in StockMovement.query.filter_by(doc_kind='delivery_note', doc_id=note_id)] == [7]
    _assert_sums()
    c.post(f'/admin/delivery-notes/{note_id}/edit', data={'items_json': json.dumps([_note_line(3, note.items[0].id)])})
    assert _stock(steel_id) == 13
    assert [r.quantity for r in StockMovement.query.filter_by(doc_kind='delivery_note', doc_id=note_id)] == [3]
    _assert_sums()
    c.post(f'/admin/delivery-notes/{note_id}/delete')
    assert StockMovement.query.count() == 0 and _stock(steel_id) == 10
    _assert_sums()


def test_hard_deleted_order_leaves_no_rows(env):
    c = _login('admin')
    order_id, item_id = _order()
    _produce(c, item_id, 5)
    _produce(c, item_id, 0)
    assert StockMovement.query.filter_by(doc_kind='order', doc_id=order_id).count() == 4
    c.post(f'/admin/orders/{order_id}/delete')
    assert db.session.get(Order, order_id) is None
    assert StockMovement.query.filter_by(doc_kind='order', doc_id=order_id).count() == 0
    _assert_sums()


def test_client_consume_with_remnant_rows_and_lineage(env):
    # a client's sheet lot (via a client receipt), consume 1 sheet with remnant 500x400 x1:
    # rows: (-1 lot), (+1 remnant lot) both doc_kind 'client_note'; remnant.source_material_id == lot.id
    c = _login('admin'); a = _client_a(); steel_id = _steel().id
    c.post('/admin/delivery-notes/create', data={'client_id': a, 'items_json': json.dumps([_note_line(3)])})
    lot = MaterialPrice.query.filter_by(owner_client_id=a).one()
    assert lot.source_material_id == steel_id and lot.stock_quantity == 3
    c.post('/admin/client-delivery-notes/create', data={'client_id': a, 'kind': 'consume', 'items_json': json.dumps(
        [{'type': 'material', 'target_id': lot.id, 'qty': 1, 'unit_price': None, 'notes': None,
          'remnant_qty': 1, 'remnant_width': 500, 'remnant_height': 400}])})
    note = ClientDeliveryNote.query.one()
    remnant = MaterialPrice.query.filter(MaterialPrice.owner_client_id == a, MaterialPrice.id != lot.id).one()
    assert remnant.source_material_id == lot.id
    assert {(r.target_id, r.quantity, r.doc_kind) for r in StockMovement.query.filter_by(doc_id=note.id,
                                                                                         doc_kind='client_note')} \
        == {(lot.id, -1, 'client_note'), (remnant.id, 1, 'client_note')}
    _assert_sums()
    c.post(f'/admin/client-delivery-notes/{note.id}/delete')
    assert StockMovement.query.filter_by(doc_kind='client_note').count() == 0
    _assert_sums()


def test_production_order_complete_and_delete_keep_both_rows(env):
    # complete: material -x (production_order, job.id), detail +q; delete: two more rows with the opposite signs, 4 rows total
    c = _login('admin'); steel = _steel(); detail = Detail.query.filter_by(name='Планка').one()
    job = ProductionOrder(detail_id=detail.id, material_id=steel.id, quantity=4, planned_material_qty=2.0)
    db.session.add(job)
    db.session.commit()
    c.post(f'/admin/production-orders/{job.id}/complete', data={'actual_material_qty': 2.0})
    rows = StockMovement.query.filter_by(doc_kind='production_order', doc_id=job.id).order_by(StockMovement.id).all()
    assert [(r.target_type, r.quantity) for r in rows] == [('material', -1), ('detail', 4)]
    _assert_sums()
    c.post(f'/admin/production-orders/{job.id}/delete')
    rows = StockMovement.query.filter_by(doc_kind='production_order', doc_id=job.id).order_by(StockMovement.id).all()
    assert [(r.target_type, r.quantity) for r in rows] == [('material', -1), ('detail', 4), ('material', 1), ('detail', -4)]
    _assert_sums()


def test_production_report_rows_and_correction(env):
    # POST produced 5 -> rows: detail +5, lot -consumed (doc_kind 'order', doc_id order.id)
    # POST produced 3 -> two more rows: detail -2 (note 'корекция -2'), lot +share; sums == stock
    c = _login('admin'); steel_id = _steel().id
    order_id, item_id = _order()
    detail_id = Detail.query.filter_by(name='Планка').one().id
    assert c.post('/admin/production', data={'target_type': 'item', 'target_id': item_id,
                                             'produced_qty': '5'}).status_code == 200
    rows = StockMovement.query.filter_by(doc_kind='order', doc_id=order_id).order_by(StockMovement.id).all()
    assert [(r.target_type, r.target_id) for r in rows] == [('detail', detail_id), ('material', steel_id)]
    assert rows[0].quantity == 5 and rows[1].quantity < 0 and rows[0].note is None
    consumed = -rows[1].quantity
    _assert_sums()
    c.post('/admin/production', data={'target_type': 'item', 'target_id': item_id, 'produced_qty': '3'})
    rows = StockMovement.query.filter_by(doc_kind='order', doc_id=order_id).order_by(StockMovement.id).all()
    assert len(rows) == 4 and (rows[2].target_type, rows[2].quantity, rows[2].note) == ('detail', -2, 'корекция -2')
    assert rows[3].target_type == 'material' and rows[3].quantity == pytest.approx(consumed * 2 / 5)
    _assert_sums()


def test_order_soft_delete_leaves_reversal_rows(env):
    # after production, POST delete: rows for the order double (reversals), sums == stock, rows remain
    c = _login('admin')
    order_id, item_id = _order()
    c.post('/admin/production', data={'target_type': 'item', 'target_id': item_id, 'produced_qty': '5'})
    before = StockMovement.query.filter_by(doc_kind='order', doc_id=order_id).count()
    c.post(f'/admin/orders/{order_id}/delete')
    db.session.expire_all()
    assert db.session.get(Order, order_id).deleted_at is not None
    rows = StockMovement.query.filter_by(doc_kind='order', doc_id=order_id).all()
    assert before == 2 and len(rows) == 4 and sum(r.quantity for r in rows if r.target_type == 'detail') == 0
    _assert_sums()
    # the reversal rows are labelled as such on the history pages (the original rows keep their own label)
    for page in (c.get(f'/admin/materials/{_steel().id}/history'),
                 c.get(f'/admin/details/{Detail.query.filter_by(name="Планка").one().id}/history')):
        text = page.get_data(as_text=True)
        assert text.count('Изтрита поръчка - сторно') == 1 and 'ORD-L-1' in text
        assert '5 бр. "Планка"' not in text      # the note no longer carries the running total


def test_every_test_target_sums_to_stock(env):
    # after the scenarios above: for every MaterialPrice/Detail/Product, _ledger_sum == stock_quantity - seeded stock
    c = _login('admin'); a = _client_a(); steel = _steel(); detail = Detail.query.filter_by(name='Планка').one()
    c.post('/admin/delivery-notes/create', data={'items_json': json.dumps([_note_line(4)])})
    c.post('/admin/delivery-notes/create', data={'client_id': a, 'items_json': json.dumps([_note_line(2)])})
    _post_transfer(c, None, a, [(steel.id, 3)])
    c.post('/admin/client-delivery-notes/create', data={'client_id': a, 'kind': 'issue', 'items_json': json.dumps(
        [{'type': 'material', 'target_id': steel.id, 'qty': 1, 'unit_price': None}])})
    job = ProductionOrder(detail_id=detail.id, material_id=steel.id, quantity=2, planned_material_qty=2.0)
    db.session.add(job)
    db.session.commit()
    c.post(f'/admin/production-orders/{job.id}/complete', data={'actual_material_qty': 2.0})
    order_id, item_id = _order()
    c.post('/admin/production', data={'target_type': 'item', 'target_id': item_id, 'produced_qty': '6'})
    c.post('/admin/production', data={'target_type': 'item', 'target_id': item_id, 'produced_qty': '4'})
    assert StockMovement.query.filter_by(doc_kind='unknown').count() == 0
    assert {r.doc_kind for r in StockMovement.query} == {'delivery_note', 'transfer', 'client_note',
                                                         'production_order', 'order'}
    _assert_sums()


# ---------- Task 3: the history pages read the ledger ----------

def test_material_history_shows_ledger_labels_and_lineage(env):
    c = _login('admin'); a = _client_a(); steel_id = _steel().id
    _post_transfer(c, None, a, [(steel_id, 3)])
    lot = MaterialPrice.query.filter_by(owner_client_id=a).one()
    page = c.get(f'/admin/materials/{lot.id}/history').get_data(as_text=True)
    assert 'Прехвърлен от друг собственик' in page and 'Прехвърлен от Трафком' in page and '30000001' in page
    assert 'Произлиза от' in page and f'href="/admin/materials/{steel_id}/history"' in page
    assert 'qa_admin' in page                                   # the "Потребител" column
    page = c.get(f'/admin/materials/{steel_id}/history').get_data(as_text=True)
    assert 'От нея' in page and f'href="/admin/materials/{lot.id}/history"' in page
    assert 'Прехвърлен към друг собственик' in page


def test_detail_history_and_order_filter(env):
    c = _login('admin'); a = _client_a()
    order_id, item_id = _order(qty=5)
    db.session.get(Order, order_id).client_id = a
    db.session.commit()
    detail_id = Detail.query.filter_by(name='Планка').one().id
    c.post('/admin/production', data={'target_type': 'item', 'target_id': item_id, 'produced_qty': '5'})
    c.post(f'/admin/orders/{order_id}/issue')
    c.post('/admin/client-delivery-notes/create', data={'client_id': a, 'kind': 'issue', 'items_json': json.dumps(
        [{'type': 'detail', 'target_id': detail_id, 'qty': 2, 'unit_price': None}])})
    page = _login('worker').get(f'/admin/details/{detail_id}/history')
    assert page.status_code == 200
    page = page.get_data(as_text=True)
    assert 'Произведено по поръчка' in page and '+5 бр.' in page
    assert 'Издаване на клиент' in page and '-2 бр.</td>' in page and '-5 бр.</td>' in page
    page = c.get(f'/admin/details/{detail_id}/history?order={order_id}').get_data(as_text=True)
    assert 'Само движенията по поръчка' in page and '+5 бр.</td>' in page
    assert 'Издаване на клиент' not in page and '-2 бр.</td>' not in page   # (the header shows the stock: -2)
    db.session.expire_all()
    note_id = db.session.get(Order, order_id).issued_note_id
    assert note_id
    printed = c.get(f'/admin/client-delivery-notes/{note_id}/print').get_data(as_text=True)
    assert f'href="/admin/details/{detail_id}/history?order={order_id}">Проследи</a>' in printed


def test_product_history_page(env):
    c = _login('admin'); product_id = Product.query.filter_by(name='Кутия').one().id
    c.post('/admin/delivery-notes/create', data={'items_json': json.dumps(
        [{'type': 'product', 'target_id': product_id, 'name': 'Кутия', 'qty': 3, 'unit_price': None}])})
    assert _ledger_sum('product', product_id) == 3
    page = c.get(f'/admin/products/{product_id}/history').get_data(as_text=True)
    assert 'Доставка' in page and '+3 бр.' in page


def test_unknown_document_row_has_no_link(env):
    c = _login('admin'); steel_id = _steel().id
    db.session.add(StockMovement(target_type='material', target_id=steel_id, quantity=-1, doc_kind='transfer',
                                 doc_id=999))
    db.session.commit()
    page = c.get(f'/admin/materials/{steel_id}/history').get_data(as_text=True)
    assert 'Без документ' in page and '/admin/material-transfers/999' not in page


# ---------- Task 4: the whole-ledger page ----------

def test_ledger_page_admin_only(env):
    assert _login('worker').get('/admin/stock-movements').status_code == 302
    assert _login('worker').get('/admin/stock-movements/export').status_code == 302


def test_ledger_page_filters_and_export(env):
    import io
    import openpyxl
    c = _login('admin'); a = _client_a(); steel = _steel()
    _post_transfer(c, None, a, [(steel.id, 3)])
    c.post('/admin/delivery-notes/create', data={'items_json': json.dumps([_note_line(5)])})
    number = f'/admin/delivery-notes/{DeliveryNote.query.one().id}/print'   # the note's link (it has no number)
    detail_id = Detail.query.filter_by(name='Планка').one().id
    db.session.add(StockMovement(target_type='detail', target_id=detail_id, quantity=2, doc_kind='data'))
    db.session.commit()
    get = lambda qs='': c.get('/admin/stock-movements' + qs).get_data(as_text=True)
    page = get()
    assert '30000001' in page and number in page and 'Планка' in page and 'Стомана 2мм' in page
    page = get('?doc_kind=transfer')
    assert '30000001' in page and number not in page and 'Планка' not in page
    page = get('?target_type=detail')
    assert 'Планка' in page and '30000001' not in page and number not in page
    page = get('?q=Стомана')                                   # the target's name
    assert '30000001' in page and 'Планка' not in page
    page = get('?target_type=material&target_id=%d' % steel.id)
    assert '30000001' in page and 'Планка' not in page
    assert '30000001' not in get('?from=2999-01-01') and '30000001' in get('?from=2000-01-01&to=2999-01-01')
    r = c.get('/admin/stock-movements/export?doc_kind=transfer')
    assert r.status_code == 200 and 'spreadsheetml' in r.mimetype
    rows = list(openpyxl.load_workbook(io.BytesIO(r.data)).active.iter_rows(values_only=True))
    assert len(rows) == StockMovement.query.filter_by(doc_kind='transfer').count() + 1
    assert rows[0][0] == 'Дата' and rows[1][4] in ('Прехвърлен към друг собственик', 'Прехвърлен от друг собственик')
    rows = list(openpyxl.load_workbook(io.BytesIO(c.get('/admin/stock-movements/export').data)).active.iter_rows(values_only=True))
    assert len(rows) == StockMovement.query.count() + 1


def test_ledger_deep_link_keeps_target_and_labels(env):
    c = _login('admin'); a = _client_a(); steel = _steel()
    _post_transfer(c, None, a, [(steel.id, 3)])
    detail_id = Detail.query.filter_by(name='Планка').one().id
    db.session.add(StockMovement(target_type='detail', target_id=detail_id, quantity=2, doc_kind='data'))
    db.session.commit()
    page = c.get(f'/admin/stock-movements?target_type=material&target_id={steel.id}').get_data(as_text=True)
    assert f'<input type="hidden" name="target_id" value="{steel.id}">' in page
    assert 'Планка' not in page and '30000001' in page
    assert '>Прехвърляне</option>' in page and '>transfer</option>' not in page
    # '%' in q is literal, not a wildcard
    assert '30000001' not in c.get('/admin/stock-movements?q=%25').get_data(as_text=True)
    # the history page links to the ledger (admins only)
    hist = c.get(f'/admin/materials/{steel.id}/history').get_data(as_text=True)
    assert f'/admin/stock-movements?target_type=material&amp;target_id={steel.id}' in hist or \
        f'/admin/stock-movements?target_type=material&target_id={steel.id}' in hist
    g.pop('_login_user', None)   # the shared app context caches the first login
    r = _login('worker').get(f'/admin/materials/{steel.id}/history')
    assert r.status_code == 200
    assert 'target_type=material' not in r.get_data(as_text=True)


# ---------- Task 5: the backfill of the ledger from the existing documents ----------

def _produce(c, item_id, qty):
    r = c.post('/admin/production', data={'target_type': 'item', 'target_id': item_id, 'produced_qty': str(qty)})
    assert r.status_code == 200, r.get_data(as_text=True)


def _decide(c, order_id, sheets, cut_sheet_id=None):
    data = {'order_id': order_id, 'material_id': _steel().id, 'sheets': json.dumps(sheets)}
    if cut_sheet_id:
        data['cut_sheet_id'] = cut_sheet_id
    r = c.post('/admin/production/remnants', data=data)
    assert r.get_json()['status'] == 'success', r.get_json()


def _backfill_scenario():
    """Every kind of document through the live routes (ledger sums checked along the way, incl. the cut-sheet and
    remnant flows); returns the ledger as the routes wrote it, net per (doc_kind, doc_id, target_type, target_id)."""
    c = _login('admin'); a = _client_a(); steel = _steel(); detail = Detail.query.filter_by(name='Планка').one()
    c.post('/admin/delivery-notes/create', data={'items_json': json.dumps([_note_line(4)])})
    c.post('/admin/delivery-notes/create', data={'client_id': a, 'items_json': json.dumps([_note_line(3)])})
    lot = MaterialPrice.query.filter_by(owner_client_id=a).one()
    c.post('/admin/client-delivery-notes/create', data={'client_id': a, 'kind': 'consume', 'items_json': json.dumps(
        [{'type': 'material', 'target_id': lot.id, 'qty': 1, 'unit_price': None, 'notes': None,
          'remnant_qty': 1, 'remnant_width': 500, 'remnant_height': 400}])})
    _post_transfer(c, None, a, [(steel.id, 2)])
    for reverse in (False, True):
        job = ProductionOrder(detail_id=detail.id, material_id=steel.id, quantity=2, planned_material_qty=2.0)
        db.session.add(job)
        db.session.commit()
        c.post(f'/admin/production-orders/{job.id}/complete', data={'actual_material_qty': 2.0})
        if reverse:
            c.post(f'/admin/production-orders/{job.id}/delete')
    _assert_sums()
    # an order on the sheet lot, its sheet decided (one 500x400 piece back), undone and decided again
    order_id, item_id = _order(10, 'ORD-B-1')
    _produce(c, item_id, 10)
    _decide(c, order_id, [{'action': 'return', 'width': 500, 'height': 400}])
    _assert_sums()
    c.post(f'/admin/production/remnants/{OrderMaterialRemnant.query.one().id}/undo')
    _assert_sums()
    _decide(c, order_id, [{'action': 'return', 'width': 500, 'height': 400}])
    _assert_sums()
    # an order cut by a plan: cut, sheet given back, cut again, the rest scrapped
    order_id, item_id = _order(4, 'ORD-B-2')
    c.post('/admin/production/cut-plan', data={'order_id': order_id, 'material_id': steel.id,
                                               'sheets': json.dumps([{f'item:{item_id}': 4}])})
    sheet_id = OrderCutSheet.query.filter_by(order_id=order_id).one().id
    assert c.post(f'/admin/production/cut-sheets/{sheet_id}/cut').status_code == 200
    _assert_sums()
    assert c.post(f'/admin/production/cut-sheets/{sheet_id}/undo').status_code == 200
    _assert_sums()
    c.post(f'/admin/production/cut-sheets/{sheet_id}/cut')
    _decide(c, order_id, [{'action': 'scrap'}], cut_sheet_id=sheet_id)
    _assert_sums()
    # a product line tracked per component: the component produced (detail up, its material down)
    order_id, _ = _order(1, 'ORD-B-4')
    line = OrderItem(order_id=order_id, product_id=Product.query.filter_by(name='Кутия').one().id,
                     quantity_ordered=1, unit_price=9.0)
    db.session.add(line)
    db.session.flush()
    comp = OrderItemComponent(order_item_id=line.id, detail_id=detail.id, detail_name_snapshot='Планка',
                              quantity_needed=2)
    db.session.add(comp)
    db.session.commit()
    r = c.post('/admin/production', data={'target_type': 'component', 'target_id': comp.id, 'produced_qty': '2'})
    assert r.status_code == 200, r.get_data(as_text=True)
    db.session.expire_all()
    comp = db.session.get(OrderItemComponent, comp.id)
    assert comp.quantity_produced == 2 and comp.material_consumed > 0 and comp.consumed_material_id == steel.id
    _assert_sums()
    # an order produced, corrected and then deleted (soft); a detail issued to the client
    order_id, item_id = _order(5, 'ORD-B-3')
    _produce(c, item_id, 5)
    _produce(c, item_id, 3)
    c.post(f'/admin/orders/{order_id}/delete')
    c.post('/admin/client-delivery-notes/create', data={'client_id': a, 'kind': 'issue', 'items_json': json.dumps(
        [{'type': 'detail', 'target_id': detail.id, 'qty': 1, 'unit_price': None}])})
    _assert_sums()
    return _net_ledger()


def _net_ledger():
    net = {}
    for r in StockMovement.query.filter(StockMovement.doc_kind != 'data'):
        key = (r.doc_kind, r.doc_id, r.target_type, r.target_id)
        net[key] = net.get(key, 0) + r.quantity
    return {k: v for k, v in net.items() if abs(v) > 1e-9}


def _wipe_ledger():
    """A database from before the ledger: the documents and the stock, no StockMovement rows."""
    StockMovement.query.delete()
    db.session.commit()


def _assert_backfilled():
    """After the backfill every target's ledger adds up to its whole stock (the seeded stock is a 'data' row now)."""
    db.session.expire_all()
    for model, kind in ((MaterialPrice, 'material'), (Detail, 'detail'), (Product, 'product')):
        for row in model.query.all():
            assert _ledger_sum(kind, row.id) == pytest.approx(row.stock_quantity or 0, abs=1e-6), (kind, row.id)


def test_backfill_matches_documents_and_is_idempotent(env):
    from migration.data_backfill_stock_movements import run
    live = _backfill_scenario()
    _wipe_ledger()
    first = run(verbose=False)
    _assert_backfilled()
    assert _net_ledger() == pytest.approx(live)            # what the routes wrote, per document and target
    data = StockMovement.query.filter_by(doc_kind='data').all()
    assert [(r.target_id, r.doc_id) for r in data] == [(_steel().id, None)]   # the seeded stock
    assert data[0].quantity == pytest.approx(10)
    assert data[0].note == 'заден запис: разлика до наличността'
    assert data[0].ts < min(r.ts for r in StockMovement.query.filter_by(target_type='material', target_id=_steel().id)
                            .filter(StockMovement.doc_kind != 'data'))   # an opening balance before every document
    assert {r.doc_kind for r in StockMovement.query} == {'delivery_note', 'client_note', 'production_order', 'order',
                                                          'transfer', 'data'}
    assert first['diff_rows'] == 1 and first['rows'] == StockMovement.query.count() - 1
    # row shapes: document time and author, the remnant note, the deleted order's reversal at deleted_at
    note = DeliveryNote.query.order_by(DeliveryNote.id).first()
    row = StockMovement.query.filter_by(doc_kind='delivery_note', doc_id=note.id).one()
    assert (row.ts, row.user_id) == (note.created_at, _admin_id())
    job = ProductionOrder.query.filter(ProductionOrder.reversed_at.isnot(None)).one()
    rows = StockMovement.query.filter_by(doc_kind='production_order', doc_id=job.id).order_by(StockMovement.id).all()
    assert [(r.target_type, r.quantity, r.ts) for r in rows] == [
        ('material', -1, job.completed_at), ('detail', 2, job.completed_at),
        ('material', 1, job.reversed_at), ('detail', -2, job.reversed_at)]
    first_order = Order.query.filter_by(order_number='ORD-B-1').one()
    assert {r.note for r in StockMovement.query.filter_by(doc_kind='order', doc_id=first_order.id)
            .filter(StockMovement.ts > first_order.created_at)} == {'остатък от лист'}
    deleted = Order.query.filter_by(order_number='ORD-B-3').one()
    rows = StockMovement.query.filter_by(doc_kind='order', doc_id=deleted.id).all()
    assert len(rows) == 4 and sum(r.quantity for r in rows) == pytest.approx(0)
    assert {(r.ts, r.user_id) for r in rows if r.ts >= deleted.deleted_at} == {(deleted.deleted_at, _admin_id())}
    page = _login('admin').get(f'/admin/materials/{_steel().id}/history').get_data(as_text=True)
    assert page.count('Изтрита поръчка - сторно') == 1 and 'Корекция (данни)' in page
    # a second run: every document skipped, nothing to add
    docs = {(r.doc_kind, r.doc_id) for r in StockMovement.query.filter(StockMovement.doc_kind != 'data')}
    again = run(verbose=False)
    assert first['skipped_docs'] == 0 and again['skipped_docs'] == len(docs)
    assert again['rows'] == 0 and again['diff_rows'] == 0 and again['lineage'] == 0
    assert StockMovement.query.count() == first['rows'] + first['diff_rows']


def test_backfill_skips_documents_that_have_rows(env):
    # rows the live routes already wrote stay as they are; only the documents without rows are backfilled
    from migration.data_backfill_stock_movements import run
    c = _login('admin')
    c.post('/admin/delivery-notes/create', data={'items_json': json.dumps([_note_line(4)])})
    c.post('/admin/delivery-notes/create', data={'items_json': json.dumps([_note_line(2)])})
    old, new = DeliveryNote.query.order_by(DeliveryNote.id).all()
    StockMovement.query.filter_by(doc_id=old.id).delete()
    kept = StockMovement.query.one().id
    db.session.commit()
    result = run(verbose=False)
    assert result['skipped_docs'] == 1 and result['rows'] == 1 and result['diff_rows'] == 1   # + the seeded 10
    assert StockMovement.query.filter_by(doc_kind='delivery_note', doc_id=new.id).one().id == kept
    _assert_backfilled()


def test_backfill_writes_diff_row(env):
    # Review Focus 4: stock no document explains (e.g. a note deleted by an older path) -> one 'data' row, and the
    # history page shows it as 'Корекция (данни)' with no document link
    from migration.data_backfill_stock_movements import run
    product = Product.query.filter_by(name='Кутия').one()
    product.stock_quantity = 5
    _steel().display_name = ''          # the verbose print must not trip over a lot without a name
    db.session.commit()
    assert run(verbose=True)['diff_rows'] == 2                  # the product and the seeded steel
    row = StockMovement.query.filter_by(target_type='product', target_id=product.id).one()
    assert (row.doc_kind, row.doc_id, row.quantity) == ('data', None, 5)
    _assert_backfilled()
    page = _login('admin').get(f'/admin/products/{product.id}/history').get_data(as_text=True)
    assert 'Корекция (данни)' in page and 'заден запис: разлика до наличността' in page
    assert '/print' not in page


def test_backfill_rows_dropped_with_document(env):
    # Review Focus 3: a transfer deleted after the backfill takes its backfilled rows with it; sums still == stock
    from migration.data_backfill_stock_movements import run
    c = _login('admin'); steel = _steel()
    _post_transfer(c, None, _client_a(), [(steel.id, 3)])
    t = MaterialTransfer.query.one()
    _wipe_ledger()
    run(verbose=False)
    assert StockMovement.query.filter_by(doc_kind='transfer', doc_id=t.id).count() == 2
    c.post(f'/admin/material-transfers/{t.id}/delete')
    assert StockMovement.query.filter_by(doc_kind='transfer').count() == 0 and _stock(steel.id) == 10
    _assert_backfilled()


def test_backfill_lineage(env):
    # every lot's source_material_id cleared, then inferred: an order's remnant lot -> the cut lot, a consume
    # remnant -> the consumed client lot, a transfer target -> its source, a client lot with our lot's identity
    # -> our lot; a set value is never overwritten. (The receipt lot here differs from 'steel' - no brand on the
    # note line - and its line does not record the picked lot, so it stays without a source.)
    from migration.data_backfill_stock_movements import run
    _backfill_scenario()
    a = _client_a(); steel = _steel()
    copy = MaterialPrice(key='steel_copy', owner_client_id=a, stock_quantity=0, cost_per_m2=0, price_per_unit=0,
                         erp_number=99, **{f: getattr(steel, f) for f in TRANSFER_LOT_IDENTITY})
    db.session.add(copy)
    MaterialPrice.query.update({MaterialPrice.source_material_id: None})
    db.session.commit()
    remnant = MaterialPrice.query.filter(MaterialPrice.owner_client_id.is_(None), MaterialPrice.id != steel.id).one()
    receipt = DeliveryNote.query.filter(DeliveryNote.client_id.isnot(None)).one().items[0].target_id
    consume = ClientDeliveryNote.query.filter_by(kind='consume').one().items[0]
    target = MaterialTransfer.query.one().items[0].target_material_id
    keep = MaterialPrice(key='kept', display_name='Пазена - остатък', type='sheets', stock_quantity=0,
                         cost_per_m2=0, price_per_unit=0, erp_number=98, source_material_id=receipt)
    db.session.add(keep)
    db.session.commit()
    result = run(verbose=False)
    db.session.expire_all()
    src = lambda mid: db.session.get(MaterialPrice, mid).source_material_id
    assert src(remnant.id) == steel.id
    assert src(consume.remnant_material_id) == consume.target_id == receipt
    assert target != receipt and src(target) == steel.id and src(copy.id) == steel.id
    assert db.session.get(MaterialPrice, receipt).brand != steel.brand
    assert src(receipt) is None and src(keep.id) == receipt and src(steel.id) is None
    assert result['lineage'] == len({remnant.id, consume.remnant_material_id, target, copy.id}) == 4
