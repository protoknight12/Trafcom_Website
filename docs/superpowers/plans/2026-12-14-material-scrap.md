# Протокол за брак (MaterialScrap) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An admin-only document "Протокол за брак" that scraps whole or partial units of our or a client's material (kept pieces of a sheet become remnant lots) and pieces of details / products, with a print page, delete-as-reversal, ledger rows, and a one-time step that undoes the fake client "БРАК".

**Architecture:** Three new tables (`MaterialScrap`, `MaterialScrapItem`, `MaterialScrapPiece`) in the pattern of `MaterialTransfer`; one record function `_record_scrap()` used by the POST route and by the data step; stock moves through `_bump_stock()` under `set_stock_document('scrap', scrap)` (part Б), kept pieces through the existing `_sheet_remnant_lot()`; delete = reverse + `_drop_stock_rows()`. Pages copy `admin_material_transfers.html` / `admin_material_transfer_print.html`; the pieces UI is a trimmed copy of the production report's remnant dialog JS.

**Tech Stack:** Flask + SQLAlchemy (`app.py`), Jinja2, pytest on SQLite.

**Spec:** `docs/superpowers/specs/2026-12-14-material-scrap-and-stock-ledger-design.md`, part А (section 5) + 8. **Requires:** the stock-ledger plan (`2026-12-14-stock-ledger.md`) merged first.

## Global Constraints

- New tables from `db.create_all()` - no `migrate_*.py` for part A. Data step `migration/data_scrap_client_cleanup.py` appended to `ONCE`.
- Admin only (`@role_required('admin')`), `@retry_on_db_busy` on create / delete, `_lock_numbering('erp')` (a kept piece may become a new lot) then `_lock_numbering('scrap')` before any row lock, targets `_lock_or_404` ascending per model (materials, then details, then products).
- `NUMBER_LOCK_KEYS['scrap'] = 735208`; `doc_number = f'4{number:07d}'`.
- A protocol is ours (`client_id NULL`: only our lots / details / products) or one client's (only his `owner_client_id` rows). Mixed -> the whole protocol refused.
- No row may take more than the stock holds (`PRODUCTION_STOCK_TOLERANCE`), ours included.
- Value = the plain delivery cost: `_lot_unit_cost(lot)` (no markup, no supplier quote); 0 for a client lot; printed only on our protocol (`priced = not scrap.client`).
- Quantities always with the unit (`material_qty_text`), money `|money`, print frame `partials/print_doc.html`.
- Tests one file per process. The owner is asked before each commit.

## Review Focus

1. Partial scrap of a sheet lot that has stock 0.5 (a lot holding one cut piece): `quantity` must be a whole number of sheets AND <= stock, so 1 > 0.5 is refused with the stock in the message (Task 2 test `test_partial_scrap_refuses_fraction_stock`).
2. Pieces whose total area equals the sheet exactly (two 1250x1250 of 1250x2500): accepted, line value 0, nothing scrapped in value terms but the sheet still leaves the lot (Task 2 test `test_pieces_may_cover_the_whole_sheet`).
3. Two rows on the same lot in one protocol: both reduce the lot, the stock check uses the SUM (Task 2 test `test_two_rows_same_lot_sum_checked`).
4. Deleting a protocol whose kept-piece remnant lot was reused by a second protocol's pieces (same size, same lot): `_remnant_lot_used()` sees `stock >= count` and no consumer -> allowed, the lot keeps the other protocol's pieces (Task 3 test `test_delete_with_shared_remnant_lot`).
5. The data step on a database where Client 5 is not named "БРАК" or lot 136 is not the 3 mm 1250x2500 sheet: it must change nothing and print why (Task 5 test `test_cleanup_aborts_on_mismatch`).

---

### Task 1: Models, helpers, sheet-piece parser shared with the remnant dialog

**Model for the subagent:** Sonnet.

**Files:**
- Modify: `app.py` - models after `MaterialTransferItem`; `NUMBER_LOCK_KEYS`; `_note_signatures()` (~15079); `admin_order_remnants()` (~19296, use the extracted parser); helpers in the ledger section
- Test: `testing/test_material_scrap.py` (create; fixture copied from `testing/test_stock_ledger.py`: admin + worker, 'Клиент А', our lot `steel` 1000x2000 2 mm cost 25 stock 10 (`price_per_unit` 50), a linear lot `rod` type `rods` length 6000 stock 12 m cost 2 €/m, a detail 'Планка' stock 5, a product 'Кутия' stock 3, a client lot via a client receipt (sheet, stock 4))

**Interfaces - Produces:**
- `MaterialScrap`: `id`, `number Integer unique not null`, `scrap_date Date`, `client_id FK client nullable index`, `reason String(255) not null`, `notes String(255)`, `handed_by`/`received_by String(150)`, `created_at`, `created_by_id`; relationships `client`, `created_by`, `items` (cascade delete-orphan); `doc_number` property; `total_value` property = `sum(i.value for i in items)`.
- `MaterialScrapItem`: `id`, `scrap_id FK index`, `target_type String(10)`, `target_id Integer`, `quantity Float`, `description_snapshot String(255)`, `unit_value Float nullable`, `reason String(255) nullable`; relationship `pieces` (cascade); properties `target` (`db.session.get(DELIVERY_NOTE_TARGET_MODELS[target_type], target_id)`), `kept_area_m2` (sum `width*height*count/1e6`), `kept_value` (= `kept_area_m2 * unit_value / _material_sheet_area_m2(lot)` for a material with pieces, else 0), `value` (= `quantity * (unit_value or 0) - kept_value`).
- `MaterialScrapPiece`: `id`, `item_id FK index`, `width Float`, `height Float`, `count Integer`, `material_id FK material_price index`; relationship `material`.
- `NUMBER_LOCK_KEYS['scrap'] = 735208`.
- `_lot_unit_cost(lot)` -> float: `0.0` when `lot.owner_client_id`, else `(lot.cost_per_m2 or 0) * (_material_whole_unit_qty(lot) or 1.0)`.
- `_parse_sheet_pieces(lot, pieces, label)` -> `(error: str | None, parsed: list[tuple[float, float, int]])`: the loop body of `admin_order_remnants()` (`>= 10 mm` a side, count whole 1..50, fits the sheet either orientation, <= 50 pieces, area <= sheet area `(1 + 1e-9)`); messages exactly as there with `label` in place of `f'Лист {number}'`. `admin_order_remnants()` calls it and keeps its own outline rule on top (behaviour unchanged - `testing/test_order_material_remnant.py`, `test_order_cut_batch.py`, `test_cut_sheet_nest.py` stay green).
- `_note_signatures()` handles `MaterialScrap`: handed = author, received = `client.mol or ''` for a client protocol, `''` for ours (overrides stored as today).
- `note_signatures()` route map gets `'scrap_signatures': (MaterialScrap, 'admin_material_scrap_print')` with a new `@app.route('/admin/scrap/<int:note_id>/signatures', methods=['POST'], endpoint='scrap_signatures')`; `number = note.doc_number` for `MaterialScrap` too.

- [ ] **Step 1: Write the failing tests**:

```python
def test_lot_unit_cost(env):
    assert _lot_unit_cost(_steel()) == 50.0            # 25 €/m² x 2 m²
    assert _lot_unit_cost(_rod()) == 12.0              # 2 €/m x 6 m
    assert _lot_unit_cost(_client_lot()) == 0.0

def test_parse_sheet_pieces():
    lot = SimpleNamespace(sheet_width_mm=1000, sheet_length_mm=2000)
    assert _parse_sheet_pieces(lot, [{'width': 500, 'height': 400, 'count': 2}], 'Ред 1') == (None, [(500.0, 400.0, 2)])
    assert _parse_sheet_pieces(lot, [{'width': 5, 'height': 400}], 'Ред 1')[0].startswith('Ред 1: ширината')
    assert _parse_sheet_pieces(lot, [{'width': 2000, 'height': 1000, 'count': 2}], 'Ред 1')[0].endswith('повече от листа (2 m²).')

def test_item_value_properties(env):
    # item quantity 1, unit_value 50, pieces 500x1000 x1 on steel -> kept_value 12.5, value 37.5; scrap.total_value 37.5
```

- [ ] **Step 2: Run** `py -m pytest testing/test_material_scrap.py -q` - FAIL (ImportError).
- [ ] **Step 3: Implement** the Interfaces; refactor `admin_order_remnants()` onto `_parse_sheet_pieces()`.
- [ ] **Step 4: Run** `py -m pytest testing/test_material_scrap.py -q`, `testing/test_order_material_remnant.py`, `testing/test_order_cut_batch.py`, `testing/test_cut_sheet_nest.py`, `testing/test_document_locks_and_numbers.py` - PASS.
- [ ] **Step 5: Stop and ask the owner before committing.**

---

### Task 2: `_record_scrap()` and the create route

**Model for the subagent:** Opus (locks, owner rule, partial scrap, refusals - one transaction).

**Files:**
- Modify: `app.py` (ledger section)
- Test: `testing/test_material_scrap.py` (extend)

**Interfaces - Consumes:** Task 1; part Б's `set_stock_document`, `_sheet_remnant_lot(source, width, height)`, `_bump_stock`, `_lock_or_404`, `_lock_numbering`, `_negative_client_lots`.
**Produces:**
- `_record_scrap(scrap_date, reason, notes, items, user_id)` -> `(MaterialScrap | None, error: str | None)`. `items` = `[{'type': 'material'|'detail'|'product', 'id': int, 'quantity': float, 'reason': str|None, 'pieces': [{'width','height','count'}]}]` (already parsed JSON). Does everything inside the caller's transaction, no commit: validates (`reason` required; each row a known type, `quantity > 0`; a row with pieces only on a material with price unit `m2` and a sheet size, `quantity` a whole number; detail / product `quantity` whole), locks `'erp'` (when any row has pieces) and `'scrap'`, locks targets ascending per model, derives the owner from the first row (`owner_client_id`), refuses a row of another owner (`'"{name}" не е на {_owner_label(owner)}.'`), sums rows per target and refuses when the sum exceeds stock (`f'Отказано: от "{name}" има само {material_qty_text(lot)}, а се бракуват {material_qty_text(lot, qty)}.'`; `бр.` for detail / product), parses pieces with `_parse_sheet_pieces(lot, pieces, f'Ред {n}')` and refuses when the kept area of ONE unit's pieces exceeds the sheet (pieces are per sheet; with `quantity` k sheets the pieces list applies to each of the k sheets - `count` x k pieces are kept; document that in the docstring and the dialog), creates `MaterialScrap(number=max+1, scrap_date, client_id=owner, reason, notes, created_by_id=user_id)`, `db.session.add` + `flush`, `set_stock_document('scrap', scrap)`, then per row: `_bump_stock(target, -quantity)`, item with `unit_value` (`_lot_unit_cost(lot)` / `detail.total_price` / `calculate_product_pricing(product)['sell_price']`), per piece size `remnant = _sheet_remnant_lot(lot, w, h)` (None -> error), `_bump_stock(remnant, count * quantity)`, `MaterialScrapPiece(width, height, count=count * quantity, material_id=remnant.id)`. Returns `(None, error)` after `db.session.rollback()` on any refusal.
- `GET /admin/scrap` (`admin_material_scraps`): list newest first (joinedloads: client, created_by, items + pieces), `materials` = every lot with stock > tolerance (all owners, `owner_client` joined), `details` / `products` with stock > tolerance (owner joined), `clients`; template `admin_material_scraps.html` (Task 4).
- `POST /admin/scrap/create` (`create_material_scrap`, admin, `@retry_on_db_busy`): form `scrap_date` (blank = today), `reason`, `notes`, `items_json`; on error flash danger + redirect to the list; on success `db.session.commit()`, `log_action(f'Протокол за брак №{doc_number}: {owner}, {n} реда, стойност {value:.2f} €', details=lines)`, flash, redirect to the print page.

- [ ] **Step 1: Write the failing tests** (post helper `_post_scrap(c, items, reason='дефект', date='')`):

```python
def test_whole_units_our_lot(env):            # 2 sheets of steel: stock 8, item unit_value 50, value 100, number 40000001, ledger rows doc_kind 'scrap'
def test_partial_sheet_keeps_pieces(env):     # 1 sheet, pieces 500x1000 x2 -> steel 9, remnant lot '... - остатък' 500x1000 stock 2, source_material_id steel, piece.material_id = remnant, value 50 - 25
def test_partial_scrap_refuses_fraction_stock(env)   # Review Focus 1
def test_pieces_may_cover_the_whole_sheet(env)       # Review Focus 2
def test_two_rows_same_lot_sum_checked(env)          # Review Focus 3: 6 + 5 on stock 10 refused; 6 + 4 ok
def test_linear_partial_is_plain_quantity(env)       # rod 2.5 m -> stock 9.5, value 5.0, no pieces accepted (pieces on a rod refused)
def test_detail_and_product_rows(env)         # detail 2 -> stock 3, unit_value == detail.total_price; product 1 -> stock 2
def test_client_protocol(env)                 # client lot 1 sheet with a piece: remnant lot is the client's, unit_value 0, scrap.client_id set
@pytest.mark.parametrize('case', ['mixed_owner', 'over_stock', 'no_reason', 'pieces_on_sizeless', 'bad_piece', 'fraction_sheets', 'empty'])
def test_refusals_move_nothing(env, case)     # nothing in the three tables, stock unchanged, no StockMovement rows, no new lots
def test_worker_refused(env)
def test_ledger_sums_after_scrap(env)         # _ledger_sum == stock - seed for steel, remnant, detail, product
```

- [ ] **Step 2: Run** - FAIL.
- [ ] **Step 3: Implement** `_record_scrap()` and the two routes (the GET route may render a placeholder-free template only after Task 4 - put the template in Task 4 and test the GET there; here test the POST).
- [ ] **Step 4: Run** `py -m pytest testing/test_material_scrap.py -q`, `testing/test_stock_ledger.py` - PASS.
- [ ] **Step 5: Stop and ask the owner before committing.**

---

### Task 3: Delete as reversal, delete refusals elsewhere, history rows

**Model for the subagent:** Sonnet.

**Files:**
- Modify: `app.py` - `delete_material_scrap`, `admin_delete_material()` (~22951), `admin_delete_detail()` (~18325), `admin_product_delete()` (~18542), `admin_delete_client()` (~13200)
- Modify: `testing/test_material_history_links.py` (a scrap row: admin sees the print link, worker does not)
- Test: `testing/test_material_scrap.py` (extend)

**Interfaces - Produces:**
- `POST /admin/scrap/<int:note_id>/delete` (`delete_material_scrap`, admin, `@retry_on_db_busy`): `_lock_or_404(MaterialScrap)`, lock every target and piece lot ascending per model, for each piece lot `_remnant_lot_used(lot, total count there)` -> refuse (`'Отказано: остатъкът "{name}" вече е използван или преместен - протоколът не може да бъде изтрит.'`), `set_stock_document('scrap', scrap)`, `_bump_stock(target, +quantity)` per item, `_bump_stock(piece_lot, -count)` per piece, `_negative_client_lots(touched)` refusal, `_drop_stock_rows('scrap', scrap.id)`, delete, commit, `log_action`, flash, redirect to the list.
- `admin_delete_material()`: `used_in` gets `'протокол за брак'` when a `MaterialScrapItem(target_type='material', target_id)` or `MaterialScrapPiece(material_id)` names it. `admin_delete_detail()` / `admin_product_delete()`: refuse with a flash naming the protocol number when a `MaterialScrapItem` points at the row. `admin_delete_client()`: `(MaterialScrap, MaterialScrap.client_id, 'протоколи за брак')`.
- History (part Б): `('scrap', *, 'out')` -> 'Брак', `('scrap', True, 'in')` -> 'Остатък от брак', party = client or 'Трафком', note_number = `doc_number`, url = print page for admins - already in `STOCK_MOVE_LABELS`; verify only.

- [ ] **Step 1: Write the failing tests**:

```python
def test_delete_reverses_everything(env)      # after a partial scrap: delete -> steel 10, remnant lot 0, detail/product back, no rows in the 3 tables, no 'scrap' ledger rows
def test_delete_refused_when_remnant_used(env)  # a client note consumed from the remnant lot -> 302 back, nothing changed
def test_delete_with_shared_remnant_lot(env)  # Review Focus 4
def test_history_rows(env)                    # steel history: 'Брак' '-1 лист' '40000001' link for admin, none for worker; remnant history: 'Остатък от брак'
def test_delete_refusals_elsewhere(env)       # material / detail / product / client delete refused while a protocol names them
```

- [ ] **Step 2: Run** - FAIL. **Step 3: Implement.** **Step 4: Run** `testing/test_material_scrap.py`, `testing/test_material_history_links.py`, `testing/test_stock_and_delete_integrity.py`, `testing/test_document_locks_and_numbers.py` - PASS. **Step 5: Stop and ask the owner before committing.**

---

### Task 4: Pages - list + dialog, print, links, subnav

**Model for the subagent:** Sonnet.

**Files:**
- Create: `templates/admin_material_scraps.html` (from `admin_material_transfers.html`), `templates/admin_material_scrap_print.html` (from `admin_material_transfer_print.html`)
- Modify: `app.py` (`admin_material_scrap_print`), `templates/partials/subnav.html` (`'catalog'` += `('Брак', 'admin_material_scraps', True)` after 'Прехвърляния'), `templates/storage_materials.html` (next to "Прехвърли": `<a href="{{ url_for('admin_material_scraps', dialog='new', lot=m.id) }}">Бракувай</a>` for admins when stock > 0), `templates/storage_details.html` / `templates/storage_products.html` (a "Бракувай" link per row with `?dialog=new&detail=ID` / `&product=ID`, admins only), `babel.cfg` untouched (admin pages are Bulgarian-only)
- Test: `testing/test_material_scrap.py` (extend), `testing/test_subnav.py`, `testing/test_smoke_all_pages.py`

**Interfaces - Produces:**
- `GET /admin/scrap/<int:note_id>` (`admin_material_scrap_print`, admin): renders the print template with `note=scrap`, `priced = not scrap.client`.
- Dialog (`data-dialog-section="+ Нов протокол"`, `form_dialog.js` convention, `data-once`): header fields `scrap_date`, `reason` (required), `notes`; a row builder: `<select id="sc_type">` material / detail / product, three pickers `data-picker="material|detail|product"` (material options carry the same `data-*` as the transfer page plus `data-unit` = `material_price_unit(m.type)` and `data-w`/`data-h`), quantity + unit text via `MaterialKg.qtyText`, row reason, and for a sheet lot a checkbox "Запазени парчета" that shows the pieces block (copy `remnantPieces()` + `remnantPiecesError()` from `production_report.html` without the `suggest` / outline part; live text "Парчета: n бр., x m² · Брак: y m²" per sheet). Owner = the first line's `data-owner`; a line of another owner is refused in JS (`alert`) and the server refuses too. Hidden `items_json`. `?dialog=new&lot=ID|detail=ID|product=ID` preselects (as the transfer page's `lot`).
- List: №, Дата, Собственик, Редове (name x qty, "запазени: 1250×1250 × 1 → партида #id" under a row with pieces), Стойност (`|money`, ours only), Автор, Печат, Изтрий (`data-confirm`).
- Print: title "Протокол за брак № 4…", subtitle "бракуване на материал / детайли / продукти", parties: `party('Собственик')` for ours; for a client `client_party('Собственик на материала', note.client)` + `party('Съхранител')`; meta Номер / Дата / Причина; table №, Наименование (+ `catalog_numbers_for()`), Количество (`material_qty_text` for a material, "n бр." otherwise), Причина (row or protocol), and when `priced` Ед. стойност / Стойност (`|money`); a muted line under a row with pieces listing them with "→ партида <display_name>"; total row "Бракувана стойност" when `priced`; notes; `note_signatures.html` with `save_url = url_for('scrap_signatures', note_id=note.id)`.

- [ ] **Step 1: Write the failing tests**: `test_list_and_dialog_page(env)` (200 for admin; contains `data-picker="material"`, 'Запазени парчета', the lot option with `data-owner`), `test_print_page(env)` (our protocol: '40000001', 'Бракувана стойност', the piece line with '→ партида'; client protocol: the client's name, no 'Стойност'), `test_storage_links(env)` (the three storage pages carry 'Бракувай' for admin, not for worker).
- [ ] **Step 2: Run** - FAIL. **Step 3: Implement.** **Step 4: Run** `testing/test_material_scrap.py`, `testing/test_subnav.py`, `testing/test_smoke_all_pages.py`, `testing/test_edit_dialog_routes.py` - PASS. **Step 5: Stop and ask the owner before committing.**

---

### Task 5: Data step - undo the fake client "БРАК"

**Model for the subagent:** Opus (all-or-nothing on production data).

**Files:**
- Create: `migration/data_scrap_client_cleanup.py`
- Modify: `migration/run_once.py` (`ONCE` += `'data_scrap_client_cleanup'`, comment "owner's decision 2026-12-14: the fake client БРАК (id 5) - transfers reversed, lot 136 scrapped with its kept piece, the client removed"), `app.py` (`_reverse_transfer(transfer)` extracted from `delete_material_transfer()` and used by both)
- Test: `testing/test_material_scrap.py` (extend)

**Interfaces - Produces:**
- `_reverse_transfer(transfer)` -> `error: str | None`: the body of `delete_material_transfer()` after the lock (locks the lots, the received check, the bumps under `set_stock_document('transfer', transfer)`, `_drop_stock_rows`, `db.session.delete(transfer)`); the route calls it and keeps its flash / redirect / log.
- `migration/data_scrap_client_cleanup.py`: `def run(client_id=5, sheet_lot_id=136, verbose=True) -> bool` inside an existing app context (`__main__` opens one). Pre-checks, all before any change, each printed when it fails and `run()` returns False with nothing changed: the client exists and `client.name.strip().upper() == 'БРАК'`; the sheet lot exists, is ours, `type == 'sheets'`, `thickness_mm == 3`, `sorted((sheet_width_mm, sheet_length_mm)) == [1250, 2500]`; every `MaterialTransfer` with `to_client_id == client_id` or `from_client_id == client_id` can be reversed (each target lot holds >= what it received, `PRODUCTION_STOCK_TOLERANCE`); after reversal the sheet lot would hold >= 1 (current stock + what the transfers return to it); nothing else points at the client (the `admin_delete_client()` list minus `MaterialTransfer`; client-owned lots are allowed only when they are the transfers' targets and will be empty and `_material_unused()` after the reversal; `Order` / `User` rows with `client_id` block too - printed). Then, in one transaction: `_reverse_transfer()` each transfer (ordered by id); delete each now-empty client lot of the client (`_drop_stock_rows`-independent: its ledger rows sum to 0 - delete its `StockMovement` rows first); `_record_scrap(scrap_date=today, reason='Рязан извън поръчка (почистване на данните)', notes='Еднократна стъпка data_scrap_client_cleanup', items=[{'type': 'material', 'id': sheet_lot_id, 'quantity': 1, 'pieces': [{'width': 1250, 'height': 1250, 'count': 1}]}], user_id=None)` - an error -> rollback, print, False; delete the client; commit; print what was done (transfers, lots, protocol number, remnant lot id). Idempotent: a missing client (already done) prints "nothing to do" and returns True.

- [ ] **Step 1: Write the failing tests** (fixture: client 'БРАК', our 3 mm 1250x2500 lot stock 2 with cost 30, two of our remnant lots 10 mm stock 1 each, three transfers made through the route: remnant A -> БРАК (1), remnant B -> БРАК (1), sheet lot -> БРАК (1); the backfill is not needed - the routes write rows):

```python
def test_cleanup_reverses_scraps_and_deletes_client(env):
    from migration.data_scrap_client_cleanup import run
    assert run(client_id=brak.id, sheet_lot_id=sheet.id, verbose=False) is True
    assert MaterialTransfer.query.count() == 0 and Client.query.get(brak.id) is None
    assert MaterialPrice.query.filter_by(owner_client_id=brak.id).count() == 0
    assert _stock(remnant_a) == 1 and _stock(remnant_b) == 1 and _stock(sheet) == 2  # 3 back, 1 scrapped
    scrap = MaterialScrap.query.one(); piece = MaterialScrapPiece.query.one()
    assert scrap.client_id is None and piece.width == piece.height == 1250 and _stock(piece.material_id) == 1
    assert db.session.get(MaterialPrice, piece.material_id).source_material_id == sheet.id
    for type_, row in _all_targets(): assert _ledger_sum(type_, row.id) == pytest.approx(row.stock_quantity - seed[row])
    assert run(client_id=brak.id, sheet_lot_id=sheet.id, verbose=False) is True   # second run: nothing to do

@pytest.mark.parametrize('case', ['wrong_name', 'wrong_sheet', 'target_used', 'other_reference'])
def test_cleanup_aborts_on_mismatch(env, case):   # Review Focus 5: returns False, every table and stock unchanged
```

- [ ] **Step 2: Run** - FAIL. **Step 3: Implement.** **Step 4: Run** `testing/test_material_scrap.py`, `testing/test_material_transfer.py`, `testing/test_run_once_migrations.py` - PASS; then `py -m testing.run_all -j 4` green. **Step 5: Stop and ask the owner before committing.**

---

### Task 6: CLAUDE.md

**Model for the subagent:** Haiku.

- [ ] **Step 1:** "Stock tracking" gets the paragraph **"Протокол за брак" (owner's decision 2026-12-14)**: the three models, numbering (`'scrap'` lock, "4" + 7 digits), who (admin), the owner rule, whole vs partial scrap (pieces per sheet x quantity, `_parse_sheet_pieces()` shared with the remnant dialog, `_sheet_remnant_lot()`), value (`_lot_unit_cost()`, no markup / quote, 0 for a client), `_record_scrap()` used by the route and the data step, delete = reversal + `_drop_stock_rows()` + `_remnant_lot_used()`, delete refusals, pages and links, history labels, the data step and what it does (Client 5, lots 121/122/141, lot 136) and that it is all-or-nothing. Point at the design doc.
- [ ] **Step 2:** `migration/data_scrap_client_cleanup.py` in the data-steps list; `testing/test_material_scrap.py` in the Tests list; `delete_material_transfer()` paragraph mentions `_reverse_transfer()`.
- [ ] **Step 3:** Copy over the main checkout's `CLAUDE.md`. Stop and ask the owner before committing.

---

## Self-review notes

- Spec 5.1-5.5 -> Tasks 1-5; 8 -> Global Constraints; 9's choices: pieces JS copied (trimmed), pieces apply per sheet x quantity, `_record_scrap()` shared with the data step, `_reverse_transfer()` shared with the transfer delete.
- Left out on purpose: edit of a protocol (spec 3), worker / client access, scrap reports.
