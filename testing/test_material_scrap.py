"""
pytest: Протокол за брак - models, _lot_unit_cost(), _parse_sheet_pieces() (shared with the remnant dialog).

Run with:
    py -m pytest testing/test_material_scrap.py -q
"""
import json
from types import SimpleNamespace

import pytest
from werkzeug.security import generate_password_hash

from app import (app as flask_app, db, User, Client, MaterialPrice, Detail, Product, MaterialScrap, MaterialScrapItem,
                 MaterialScrapPiece, StockMovement, NUMBER_LOCK_KEYS, limiter, seed_material_types, _lot_unit_cost,
                 _parse_sheet_pieces, _note_signatures, _ledger_sum)


@pytest.fixture
def env():
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    limiter.reset()
    with flask_app.app_context():
        db.create_all()
        seed_material_types()
        db.session.add(User(username='qa_admin', password=generate_password_hash('irrelevant123'), role='admin'))
        db.session.add(User(username='qa_worker', password=generate_password_hash('irrelevant123'), role='worker'))
        c = Client(name='Клиент А', mol='Иван Клиентов')
        db.session.add(c)
        db.session.flush()
        db.session.add(MaterialPrice(key='steel', display_name='Стомана 2мм', cost_per_m2=25.0, price_per_unit=50.0,
                                     cutting_speed_mm_per_min=2000, pierce_rate_per_min=30, type='sheets',
                                     thickness_mm=2.0, sheet_width_mm=1000, sheet_length_mm=2000, brand='DC01',
                                     weight_kg=31.4, stock_quantity=10, erp_number=1))
        db.session.add(MaterialPrice(key='rod', display_name='Прът', cost_per_m2=2.0, type='rods',
                                     sheet_length_mm=6000, stock_quantity=12, erp_number=2))
        db.session.add(MaterialPrice(key='cl', display_name='Клиентски лист', cost_per_m2=0, type='sheets',
                                     thickness_mm=2.0, sheet_width_mm=1000, sheet_length_mm=2000, stock_quantity=4,
                                     owner_client_id=c.id, erp_number=3))
        db.session.add(Detail(name='Планка', material_key='steel', width=100, height=50, total_length=300,
                              pierce_count=1, calculated_price=1.0, stock_quantity=5))
        db.session.add(Product(name='Кутия', stock_quantity=3))
        db.session.commit()
        yield flask_app.test_client()
        db.session.remove()
        db.drop_all()


def _steel():
    return MaterialPrice.query.filter_by(key='steel').one()


def _rod():
    return MaterialPrice.query.filter_by(key='rod').one()


def _client_lot():
    return MaterialPrice.query.filter_by(key='cl').one()


def test_lot_unit_cost(env):
    assert _lot_unit_cost(_steel()) == 50.0            # 25 €/m² x 2 m²
    assert _lot_unit_cost(_rod()) == 12.0              # 2 €/m x 6 m
    assert _lot_unit_cost(_client_lot()) == 0.0


def test_parse_sheet_pieces():
    lot = SimpleNamespace(sheet_width_mm=1000, sheet_length_mm=2000)
    assert _parse_sheet_pieces(lot, [{'width': 500, 'height': 400, 'count': 2}], 'Ред 1') == (None, [(500.0, 400.0, 2)])
    assert _parse_sheet_pieces(lot, [{'width': 500, 'height': 400}], 'Ред 1') == (None, [(500.0, 400.0, 1)])
    assert _parse_sheet_pieces(lot, [{'width': 5, 'height': 400}], 'Ред 1')[0].startswith('Ред 1: ширината')
    assert _parse_sheet_pieces(lot, [{'width': 2000, 'height': 1000, 'count': 2}], 'Ред 1')[0].endswith(
        'повече от листа (2 m²).')
    assert _parse_sheet_pieces(lot, [], 'Ред 1')[0].startswith('Ред 1: въведете')
    assert _parse_sheet_pieces(lot, [{'width': 10, 'height': 10, 'count': 51}], 'Ред 1')[0].startswith('Ред 1: броят')
    assert 'по-голямо от листа' in _parse_sheet_pieces(lot, [{'width': 3000, 'height': 10}], 'Ред 1')[0]


def test_item_value_properties(env):
    steel = _steel()
    scrap = MaterialScrap(number=1, reason='тест')
    item = MaterialScrapItem(target_type='material', target_id=steel.id, quantity=1, description_snapshot='x',
                             unit_value=50.0)
    item.pieces.append(MaterialScrapPiece(width=500, height=1000, count=1, material_id=steel.id))
    scrap.items.append(item)
    db.session.add(scrap)
    db.session.commit()
    assert item.kept_area_m2 == 0.5
    assert item.kept_value == 12.5 and item.value == 37.5
    assert scrap.total_value == 37.5
    assert scrap.doc_number == '40000001'
    assert item.target.id == steel.id
    assert NUMBER_LOCK_KEYS['scrap'] == 735208


def test_signatures_default(env):
    c = Client.query.one()
    admin = User.query.filter_by(username='qa_admin').one()
    ours = MaterialScrap(number=1, reason='r', created_by=admin)
    theirs = MaterialScrap(number=2, reason='r', client=c, created_by=admin)
    assert _note_signatures(ours) == (admin.full_name, '')
    assert _note_signatures(theirs) == (admin.full_name, 'Иван Клиентов')


# ----------------- _record_scrap() / POST /admin/scrap/create -----------------

def _login(c, username='qa_admin'):
    c.post('/login', data={'username': username, 'password': 'irrelevant123'})


def _post_scrap(c, items, reason='дефект', date=''):
    return c.post('/admin/scrap/create', data={'scrap_date': date, 'reason': reason, 'notes': '',
                                               'items_json': json.dumps(items)})


def _flashes(c):
    with c.session_transaction() as s:
        return [m for _, m in s.get('_flashes', [])]


def _row(target, quantity, pieces=None, kind='material'):
    return {'type': kind, 'id': target.id, 'quantity': quantity, 'pieces': pieces or []}


def _stock(model, row_id):
    db.session.expire_all()
    return db.session.get(model, row_id).stock_quantity


def _remnants():
    return MaterialPrice.query.filter(MaterialPrice.display_name.like('%остатък%')).all()


def test_whole_units_our_lot(env):
    _login(env)
    steel = _steel()
    r = _post_scrap(env, [_row(steel, 2)])
    assert r.status_code == 302
    assert _stock(MaterialPrice, steel.id) == 8
    scrap = MaterialScrap.query.one()
    assert scrap.doc_number == '40000001' and scrap.client_id is None and scrap.reason == 'дефект'
    item = scrap.items[0]
    assert item.unit_value == 50.0 and item.value == 100.0 and scrap.total_value == 100.0
    moves = StockMovement.query.filter_by(target_type='material', target_id=steel.id).all()
    assert [(m.doc_kind, m.doc_id, m.quantity) for m in moves] == [('scrap', scrap.id, -2)]


def test_partial_sheet_keeps_pieces(env):
    _login(env)
    steel = _steel()
    _post_scrap(env, [_row(steel, 1, [{'width': 500, 'height': 1000, 'count': 2}])])
    assert _stock(MaterialPrice, steel.id) == 9
    remnant, = _remnants()
    assert (remnant.sheet_width_mm, remnant.sheet_length_mm, remnant.stock_quantity) == (500, 1000, 2)
    assert remnant.source_material_id == steel.id and remnant.owner_client_id is None
    piece = MaterialScrapPiece.query.one()
    assert piece.material_id == remnant.id and piece.count == 2
    assert MaterialScrap.query.one().total_value == 25.0


def test_partial_scrap_refuses_fraction_stock(env):
    _login(env)
    steel = _steel()
    steel.stock_quantity = 0.5
    db.session.commit()
    _post_scrap(env, [_row(steel, 1, [{'width': 500, 'height': 500}])])
    assert MaterialScrap.query.count() == 0 and _stock(MaterialPrice, steel.id) == 0.5
    assert any('има само' in m and '0.5' in m for m in _flashes(env))


def test_pieces_may_cover_the_whole_sheet(env):
    _login(env)
    steel = _steel()
    _post_scrap(env, [_row(steel, 1, [{'width': 1000, 'height': 1000, 'count': 2}])])
    assert _stock(MaterialPrice, steel.id) == 9
    remnant, = _remnants()
    assert remnant.stock_quantity == 2
    assert MaterialScrap.query.one().total_value == 0


def test_pieces_apply_to_each_sheet(env):
    _login(env)
    steel = _steel()
    _post_scrap(env, [_row(steel, 3, [{'width': 500, 'height': 1000, 'count': 1}])])
    assert _stock(MaterialPrice, steel.id) == 7
    remnant, = _remnants()
    assert remnant.stock_quantity == 3 and MaterialScrapPiece.query.one().count == 3
    assert MaterialScrap.query.one().total_value == 150 - 3 * 12.5


def test_two_rows_same_lot_sum_checked(env):
    _login(env)
    steel = _steel()
    _post_scrap(env, [_row(steel, 6), _row(steel, 5)])
    assert MaterialScrap.query.count() == 0 and _stock(MaterialPrice, steel.id) == 10
    _post_scrap(env, [_row(steel, 6), _row(steel, 4)])
    assert _stock(MaterialPrice, steel.id) == 0
    assert len(MaterialScrap.query.one().items) == 2


def test_linear_partial_is_plain_quantity(env):
    _login(env)
    rod = _rod()
    _post_scrap(env, [_row(rod, 2.5, [{'width': 100, 'height': 100}])])
    assert MaterialScrap.query.count() == 0 and _stock(MaterialPrice, rod.id) == 12
    _post_scrap(env, [_row(rod, 2.5)])
    assert _stock(MaterialPrice, rod.id) == 9.5
    assert MaterialScrap.query.one().total_value == 2.5 * 12.0


def test_detail_and_product_rows(env):
    _login(env)
    detail, product = Detail.query.one(), Product.query.one()
    _post_scrap(env, [_row(detail, 2, kind='detail'), _row(product, 1, kind='product')])
    assert _stock(Detail, detail.id) == 3 and _stock(Product, product.id) == 2
    item = MaterialScrapItem.query.filter_by(target_type='detail').one()
    assert item.unit_value == detail.total_price


def test_client_protocol(env):
    _login(env)
    lot = _client_lot()
    _post_scrap(env, [_row(lot, 1, [{'width': 500, 'height': 500}])])
    scrap = MaterialScrap.query.one()
    assert scrap.client_id == lot.owner_client_id
    assert scrap.items[0].unit_value == 0 and scrap.total_value == 0
    remnant, = _remnants()
    assert remnant.owner_client_id == lot.owner_client_id and remnant.stock_quantity == 1
    assert _stock(MaterialPrice, lot.id) == 3


@pytest.mark.parametrize('case', ['mixed_owner', 'over_stock', 'no_reason', 'pieces_on_sizeless', 'bad_piece',
                                  'fraction_sheets', 'empty', 'fraction_detail', 'unknown_id', 'pieces_on_detail'])
def test_refusals_move_nothing(env, case):
    _login(env)
    steel = _steel()
    if case == 'pieces_on_sizeless':
        sizeless = MaterialPrice(key='nosize', display_name='Лист без размер', cost_per_m2=10, type='sheets',
                                 stock_quantity=5, erp_number=9)
        db.session.add(sizeless)
        db.session.commit()
    items = {'mixed_owner': [_row(steel, 1), _row(_client_lot(), 1)],
             'over_stock': [_row(steel, 11)],
             'no_reason': [_row(steel, 1)],
             'pieces_on_sizeless': [_row(MaterialPrice.query.filter_by(key='nosize').first() or steel, 1,
                                         [{'width': 100, 'height': 100}])],
             'bad_piece': [_row(steel, 1, [{'width': 5, 'height': 100}])],
             'fraction_sheets': [_row(steel, 1.5, [{'width': 100, 'height': 100}])],
             'empty': [],
             'fraction_detail': [_row(Detail.query.one(), 1.5, kind='detail')],
             'unknown_id': [{'type': 'material', 'id': 999, 'quantity': 1}],
             'pieces_on_detail': [_row(Detail.query.one(), 1, [{'width': 100, 'height': 100}], kind='detail')]}[case]
    stocks = [(type(r), r.id, r.stock_quantity) for m in (MaterialPrice, Detail, Product) for r in m.query.all()]
    n_lots = MaterialPrice.query.count()
    r = _post_scrap(env, items, reason='' if case == 'no_reason' else 'дефект')
    assert r.status_code == 302
    assert _flashes(env)
    assert MaterialScrap.query.count() == MaterialScrapItem.query.count() == MaterialScrapPiece.query.count() == 0
    assert StockMovement.query.count() == 0
    assert MaterialPrice.query.count() == n_lots
    assert [(m, i, _stock(m, i)) for m, i, _ in stocks] == stocks


def test_refusal_after_stock_moved_leaves_no_document(env, monkeypatch):
    """A refusal inside the stock loop (remnant lot cannot be created) rolls back and drops the 'scrap' entry, so a
    later _bump_stock() in the same context (the data step) is never tagged with the rolled-back protocol."""
    import app as app_module
    monkeypatch.setattr(app_module, '_sheet_remnant_lot', lambda *a, **k: None)
    steel = _steel()
    scrap, error = app_module._record_scrap(None, 'дефект', '', [_row(steel, 1, [{'width': 500, 'height': 500}])], None)
    assert scrap is None and 'не може да се създаде' in error
    assert not app_module.g.get('_stock_docs')
    assert MaterialScrap.query.count() == 0 and StockMovement.query.count() == 0 and _stock(MaterialPrice, steel.id) == 10


def test_worker_refused(env):
    _login(env, 'qa_worker')
    steel = _steel()
    _post_scrap(env, [_row(steel, 1)])
    assert MaterialScrap.query.count() == 0 and _stock(MaterialPrice, steel.id) == 10


def test_ledger_sums_after_scrap(env):
    _login(env)
    steel, detail, product = _steel(), Detail.query.one(), Product.query.one()
    _post_scrap(env, [_row(steel, 2, [{'width': 500, 'height': 1000}]), _row(detail, 1, kind='detail'),
                      _row(product, 2, kind='product')])
    remnant, = _remnants()
    assert _ledger_sum('material', steel.id) == _stock(MaterialPrice, steel.id) - 10
    assert _ledger_sum('material', remnant.id) == _stock(MaterialPrice, remnant.id) == 2
    assert _ledger_sum('detail', detail.id) == _stock(Detail, detail.id) - 5
    assert _ledger_sum('product', product.id) == _stock(Product, product.id) - 3


def test_scrap_list_renders(env):
    _login(env)
    _post_scrap(env, [_row(_steel(), 1)])
    r = env.get('/admin/scrap')
    assert r.status_code == 200 and '40000001' in r.get_data(as_text=True)


# ----------------- delete = reversal / refusals elsewhere / history -----------------

def _delete(c, scrap):
    return c.post(f'/admin/scrap/{scrap.id}/delete')


def _history(c, lot):
    r = c.get(f'/admin/materials/{lot.id}/history')
    assert r.status_code == 200
    return r.get_data(as_text=True)


def test_delete_reverses_everything(env):
    _login(env)
    steel, detail, product = _steel(), Detail.query.one(), Product.query.one()
    _post_scrap(env, [_row(steel, 1, [{'width': 500, 'height': 1000, 'count': 2}]), _row(detail, 2, kind='detail'),
                      _row(product, 1, kind='product')])
    remnant, = _remnants()
    assert _stock(MaterialPrice, steel.id) == 9 and _stock(MaterialPrice, remnant.id) == 2
    r = _delete(env, MaterialScrap.query.one())
    assert r.status_code == 302
    assert _stock(MaterialPrice, steel.id) == 10 and _stock(MaterialPrice, remnant.id) == 0
    assert _stock(Detail, detail.id) == 5 and _stock(Product, product.id) == 3
    assert MaterialScrap.query.count() == MaterialScrapItem.query.count() == MaterialScrapPiece.query.count() == 0
    assert StockMovement.query.filter_by(doc_kind='scrap').count() == 0
    assert db.session.get(MaterialPrice, remnant.id) is not None         # the emptied lot stays at 0
    assert _ledger_sum('material', steel.id) == 0


def test_delete_refused_when_remnant_used(env):
    from app import ClientDeliveryNote, ClientDeliveryNoteItem
    _login(env)
    steel = _steel()
    _post_scrap(env, [_row(steel, 1, [{'width': 500, 'height': 1000, 'count': 2}])])
    remnant, = _remnants()
    note = ClientDeliveryNote(client_id=Client.query.one().id, note_number='CDN-1', kind='issue')
    db.session.add(note)
    db.session.flush()
    db.session.add(ClientDeliveryNoteItem(client_delivery_note_id=note.id, target_type='material',
                                          target_id=remnant.id, quantity=1, description_snapshot='x'))
    db.session.commit()
    r = _delete(env, MaterialScrap.query.one())
    assert r.status_code == 302
    assert any('вече е използван или преместен' in m for m in _flashes(env))
    assert MaterialScrap.query.count() == 1
    assert _stock(MaterialPrice, steel.id) == 9 and _stock(MaterialPrice, remnant.id) == 2


def test_delete_with_shared_remnant_lot(env):
    _login(env)
    steel = _steel()
    piece = [{'width': 500, 'height': 1000, 'count': 1}]
    _post_scrap(env, [_row(steel, 1, piece)])
    _post_scrap(env, [_row(steel, 1, piece)])
    remnant, = _remnants()
    assert _stock(MaterialPrice, remnant.id) == 2
    first = MaterialScrap.query.filter_by(number=1).one()
    assert _delete(env, first).status_code == 302
    assert MaterialScrap.query.one().number == 2
    assert _stock(MaterialPrice, remnant.id) == 1 and _stock(MaterialPrice, steel.id) == 9
    assert _ledger_sum('material', remnant.id) == 1


def test_delete_client_protocol_used_remnant_refused(env):
    """A client's remnant lot that no longer holds what it received blocks the delete (the used check fires first)."""
    _login(env)
    lot = _client_lot()
    _post_scrap(env, [_row(lot, 1, [{'width': 500, 'height': 500}])])
    remnant, = _remnants()
    remnant.stock_quantity = 0                      # used some other way, no document names it
    db.session.commit()
    assert _delete(env, MaterialScrap.query.one()).status_code == 302
    assert any('вече е използван' in m for m in _flashes(env))
    assert MaterialScrap.query.count() == 1 and _stock(MaterialPrice, lot.id) == 3


def test_delete_worker_refused(env):
    _login(env)
    _post_scrap(env, [_row(_steel(), 1)])
    env.get('/logout')
    _login(env, 'qa_worker')
    _delete(env, MaterialScrap.query.one())
    assert MaterialScrap.query.count() == 1 and _stock(MaterialPrice, _steel().id) == 9


def test_history_rows(env):
    _login(env)
    steel = _steel()
    _post_scrap(env, [_row(steel, 1, [{'width': 500, 'height': 1000, 'count': 2}])])
    scrap = MaterialScrap.query.one()
    remnant, = _remnants()
    page = _history(env, steel)
    assert 'Брак' in page and '-1 лист' in page and '40000001' in page
    assert 'Остатък от брак' in _history(env, remnant)
    assert f'/admin/scrap/{scrap.id}' in page


def test_delete_refusals_elsewhere(env):
    _login(env)
    rod, detail, product, lot = _rod(), Detail.query.one(), Product.query.one(), _client_lot()
    _post_scrap(env, [_row(rod, 1), _row(detail, 1, kind='detail'), _row(product, 1, kind='product')])
    _post_scrap(env, [_row(lot, 1, [{'width': 500, 'height': 500}])])
    remnant, = _remnants()
    env.post(f'/admin/materials/{rod.key}/delete')
    assert any('протокол за брак' in m for m in _flashes(env)) and MaterialPrice.query.filter_by(key='rod').count() == 1
    env.post(f'/admin/details/delete/{detail.id}')
    assert any('40000001' in m and 'протокол за брак' in m for m in _flashes(env))
    assert Detail.query.count() == 1
    env.post(f'/admin/products/{product.id}/delete')
    assert any('40000001' in m and 'протокол за брак' in m for m in _flashes(env))
    assert Product.query.count() == 1
    # the remnant lot (a piece's lot): emptied so only the protocol blocks it
    remnant.stock_quantity = 0
    db.session.commit()
    env.post(f'/admin/materials/{remnant.key}/delete')
    assert any('протокол за брак' in m for m in _flashes(env)) and db.session.get(MaterialPrice, remnant.id)
    # the client: its lots would also block, so clear them to prove the protocol itself does
    cid = Client.query.one().id
    MaterialPrice.query.filter(MaterialPrice.owner_client_id == cid).update({'stock_quantity': 0})
    db.session.commit()
    env.post(f'/admin/clients/{cid}/delete')
    assert any('протоколи за брак' in m for m in _flashes(env)) and Client.query.count() == 1


# ----------------- pages: list + dialog, print, storage links -----------------

def test_list_and_dialog_page(env):
    _login(env)
    steel = _steel()
    page = env.get('/admin/scrap').get_data(as_text=True)
    assert 'data-picker="material"' in page and 'data-picker="detail"' in page and 'data-picker="product"' in page
    assert 'Запазени парчета' in page and f'value="{steel.id}"' in page and 'data-owner=' in page
    assert 'data-w="1000' in page and 'data-unit="m2"' in page
    _post_scrap(env, [_row(steel, 1, [{'width': 500, 'height': 1000, 'count': 2}])])
    page = env.get('/admin/scrap').get_data(as_text=True)
    assert '40000001' in page and 'запазени: 500×1000 × 2' in page and 'data-confirm="Изтриване на протокол' in page


def test_create_redirects_to_print(env):
    _login(env)
    r = _post_scrap(env, [_row(_steel(), 1)])
    assert r.headers['Location'].endswith(f'/admin/scrap/{MaterialScrap.query.one().id}')


def test_print_page(env):
    _login(env)
    _post_scrap(env, [_row(_steel(), 1, [{'width': 500, 'height': 1000, 'count': 2}])])
    scrap = MaterialScrap.query.one()
    page = env.get(f'/admin/scrap/{scrap.id}').get_data(as_text=True)
    assert '40000001' in page and 'Бракувана стойност' in page and '→ партида' in page and 'дефект' in page
    _post_scrap(env, [_row(_client_lot(), 1)])
    page = env.get(f'/admin/scrap/{MaterialScrap.query.filter_by(number=2).one().id}').get_data(as_text=True)
    assert 'Клиент А' in page and 'Съхранител' in page
    assert 'Стойност' not in page and 'Бракувана стойност' not in page
    assert env.get('/admin/scrap/99999').status_code == 404


def test_print_page_worker_refused(env):
    _login(env)
    _post_scrap(env, [_row(_steel(), 1)])
    env.get('/logout')
    _login(env, 'qa_worker')
    assert env.get(f'/admin/scrap/{MaterialScrap.query.one().id}').status_code in (302, 403)


def test_storage_links(env):
    _login(env)
    steel, detail, product = _steel(), Detail.query.one(), Product.query.one()
    pages = {'/storage/materials': f'lot={steel.id}', '/storage/details': f'detail={detail.id}',
             '/storage/products': f'product={product.id}'}
    for url, want in pages.items():
        page = env.get(url).get_data(as_text=True)
        assert 'Бракувай' in page and want in page, url
    env.get('/logout')
    _login(env, 'qa_worker')
    for url in pages:
        assert 'Бракувай' not in env.get(url).get_data(as_text=True), url


# ----------------- migration/data_scrap_client_cleanup.py -----------------

def _brak_setup(c):
    """Client 'БРАК', our 3 mm 1250x2500 sheet lot (stock 3, 30 €/m²), two 10 mm remnant lots (stock 1 each) and three
    transfers to БРАК made through the route: remnant A (1), remnant B (1), the sheet (1). Returns (brak, sheet, a, b,
    seed) - seed = stock per (type, id) before the transfers (the fixture's rows have no ledger rows)."""
    from app import MaterialTransfer
    brak = Client(name=' брак ')
    db.session.add(brak)
    db.session.add(MaterialPrice(key='sheet3', display_name='Лист 3мм', cost_per_m2=30.0, type='sheets',
                                 thickness_mm=3.0, sheet_width_mm=1250, sheet_length_mm=2500, stock_quantity=3,
                                 erp_number=11))
    db.session.add(MaterialPrice(key='remA', display_name='Лист 10мм - остатък', cost_per_m2=40.0, type='sheets',
                                 thickness_mm=10.0, sheet_width_mm=500, sheet_length_mm=600, stock_quantity=1,
                                 erp_number=12))
    db.session.add(MaterialPrice(key='remB', display_name='Лист 10мм - остатък', cost_per_m2=40.0, type='sheets',
                                 thickness_mm=10.0, sheet_width_mm=700, sheet_length_mm=800, stock_quantity=1,
                                 erp_number=13))
    db.session.commit()
    sheet, a, b = (MaterialPrice.query.filter_by(key=k).one() for k in ('sheet3', 'remA', 'remB'))
    seed = {(t, row.id): row.stock_quantity or 0 for t, row in _brak_targets()}
    _login(c)
    for lot in (a, b, sheet):
        c.post('/admin/material-transfers/create', data={
            'from_owner': '', 'to_owner': str(brak.id),
            'items_json': json.dumps([{'material_id': lot.id, 'qty': 1}])})
    assert MaterialTransfer.query.count() == 3
    return brak, sheet, a, b, seed


def _brak_targets():
    return ([('material', m) for m in MaterialPrice.query.all()] + [('detail', d) for d in Detail.query.all()]
            + [('product', p) for p in Product.query.all()])


def _db_snapshot():
    from app import MaterialTransfer
    db.session.expire_all()
    return ({(t, row.id): row.stock_quantity for t, row in _brak_targets()},
            [m.query.count() for m in (Client, MaterialTransfer, MaterialScrap, MaterialScrapPiece, StockMovement, User)])


def test_cleanup_reverses_scraps_and_deletes_client(env):
    from app import MaterialTransfer
    from migration.data_scrap_client_cleanup import run
    brak, sheet, a, b, seed = _brak_setup(env)
    brak_id = brak.id
    assert MaterialPrice.query.filter_by(owner_client_id=brak_id).count() == 3
    assert run(client_id=brak_id, sheet_lot_id=sheet.id, verbose=False) is True
    db.session.expire_all()
    assert MaterialTransfer.query.count() == 0 and db.session.get(Client, brak_id) is None
    assert MaterialPrice.query.filter_by(owner_client_id=brak_id).count() == 0
    assert _stock(MaterialPrice, a.id) == 1 and _stock(MaterialPrice, b.id) == 1
    assert _stock(MaterialPrice, sheet.id) == 2      # 3 again after the reversal, 1 scrapped
    scrap, piece = MaterialScrap.query.one(), MaterialScrapPiece.query.one()
    assert scrap.client_id is None and scrap.created_by_id is None
    assert piece.width == piece.height == 1250 and _stock(MaterialPrice, piece.material_id) == 1
    assert db.session.get(MaterialPrice, piece.material_id).source_material_id == sheet.id
    for type_, row in _brak_targets():
        assert _ledger_sum(type_, row.id) == pytest.approx((row.stock_quantity or 0) - seed.get((type_, row.id), 0))
    before = _db_snapshot()
    assert run(client_id=brak_id, sheet_lot_id=sheet.id, verbose=False) is True   # second run: nothing to do
    assert _db_snapshot() == before


@pytest.mark.parametrize('case', ['wrong_name', 'wrong_sheet', 'target_used', 'other_reference', 'sheet_short'])
def test_cleanup_aborts_on_mismatch(env, case, capsys):
    """Review Focus 5: a database that is not the expected one - run() returns False and changes nothing."""
    from migration.data_scrap_client_cleanup import run
    brak, sheet, a, b, seed = _brak_setup(env)
    sheet_id = sheet.id
    if case == 'wrong_name':
        brak.name = 'Клиент Б'
    elif case == 'wrong_sheet':
        sheet_id = _steel().id                       # 2 mm 1000x2000
    elif case == 'target_used':
        MaterialPrice.query.filter_by(owner_client_id=brak.id, sheet_width_mm=500).one().stock_quantity = 0
    elif case == 'other_reference':
        db.session.add(User(username='brak_user', password=generate_password_hash('irrelevant123'),
                            role='regular_user', client_id=brak.id))
    elif case == 'sheet_short':
        db.session.get(MaterialPrice, sheet_id).stock_quantity = -1   # 0 after the reversal: nothing to scrap
    db.session.commit()
    before = _db_snapshot()
    capsys.readouterr()
    assert run(client_id=brak.id, sheet_lot_id=sheet_id) is False
    why = {'wrong_name': 'не "БРАК"', 'wrong_sheet': 'не е наш лист 3 мм', 'target_used': 'вече е използвано',
           'other_reference': 'клиентът има потребители', 'sheet_short': 'няма да има цял лист'}[case]
    out = capsys.readouterr().out
    assert 'нищо не е променено' in out and why in out, out
    assert _db_snapshot() == before



def test_create_rejects_malformed_items_json(env):
    _login(env)
    steel = _steel()
    before = _stock(MaterialPrice, steel.id)
    resp = _post_scrap(env, ['x'])                 # not a dict: refused, nothing moves
    assert resp.status_code == 302 and _flashes(env)
    assert _stock(MaterialPrice, steel.id) == before and MaterialScrap.query.count() == 0
    # non-string reason: read as text, no 500
    resp = _post_scrap(env, [{'type': 'material', 'id': steel.id, 'quantity': 1, 'reason': 5}])
    assert resp.status_code == 302
