# Книга на складовите движения (StockMovement) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every movement of `stock_quantity` (material / detail / product) is one `StockMovement` row that points at the document that made it; the histories of materials, details and products are read from that table; a lot remembers the lot it came from.

**Architecture:** One new table (`StockMovement`) written from the single choke point `_bump_stock()`, which learns the current document from a request-scoped stack in `g` (`stock_document()` / `set_stock_document()`). Documents that are deleted or rewritten drop their own rows first (`_drop_stock_rows()`), so the ledger mirrors the documents that exist. `MaterialPrice.source_material_id` is written at the three places a lot is born from another. A one-time data step backfills the ledger from today's documents. Everything stays in `app.py` (single-file convention), section `# ----------------- БРАК / КНИГА НА ДВИЖЕНИЯТА -----------------` placed right after `delete_material_transfer()`.

**Tech Stack:** Flask + SQLAlchemy (`app.py`), Jinja2, raw-SQL migration module (`migration/`), pytest on SQLite (`testing/__init__.py` forces it).

**Spec:** `docs/superpowers/specs/2026-12-14-material-scrap-and-stock-ledger-design.md`, part Б (sections 6, 7, 8).

## Global Constraints

- No new dependencies; `deploy/constraints.txt` untouched.
- New table from `db.create_all()`; the new column via a NEW `migration/migrate_add_material_source.py` (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`, re-runnable); its index also appended to `migration/migrate_add_indexes.py`. Never edit a shipped `migrate_*.py` other than `migrate_add_indexes.py`.
- Stock moves only through `_bump_stock()`. A `_bump_stock()` on a persistent row with no active document context raises `RuntimeError` when `app.testing`, else logs `app.logger.error` and writes `doc_kind='unknown'`.
- Sum of a target's ledger rows == its `stock_quantity` after every document (tests assert it with `_ledger_sum(target_type, target_id)`).
- The ledger row carries no data the document already has: `note` only for what the document does not say.
- Flash/UI text in Bulgarian. `|local` for UTC timestamps. Deletes with `data-confirm`. No DB text into `innerHTML`.
- Tests one file per process: `py -m pytest testing/<file>.py -q`. Do NOT commit inside a task; the owner is asked before each commit (standing rule) - the commit steps below mean "stop and ask".
- Every route that moves stock keeps `@role_required` + `@retry_on_db_busy` (`retry_on_db_busy` must also pop `'_stock_docs'` from `g` between attempts).

## Review Focus

1. A delivery note edited twice in a row: the ledger must hold exactly one row per current line, none for the old lines (Task 3 test `test_edit_note_rewrites_rows`).
2. `admin_production_report()` correction downwards (produced 5 -> 3): one ledger row with quantity -2 on the detail and the material's share back as +x on the lot, never a duplicate of the original row (Task 3 test `test_production_report_correction_is_one_row`).
3. A transfer deleted after the backfill: its backfilled rows go with it, the source/target sums still equal stock (Task 5 test `test_backfill_rows_dropped_with_document`).
4. History page of a lot whose documents were deleted by an older path without rows (pre-ledger data): the `data` diff row keeps the sum right and the page says "Корекция (данни)" with no link (Task 5 test `test_backfill_writes_diff_row`).
5. A worker opens `/admin/stock-movements` or the detail history of another client's private detail: the ledger page is admin-only (302), histories admin + worker like the material one (Task 6 test `test_ledger_page_admin_only`).

---

### Task 1: Model, column, context manager, `_bump_stock()` writes the ledger

**Model for the subagent:** Opus (the choke point and the `g` stack are cross-cutting).

**Files:**
- Modify: `app.py` - `MaterialPrice` (~line 418: add `source_material_id`), new `StockMovement` class right after `MaterialTransferItem` (~line 1915), `_bump_stock()` (~13511), `retry_on_db_busy()` (~6656), new section after `delete_material_transfer()` (~15300)
- Create: `migration/migrate_add_material_source.py`
- Modify: `migration/migrate_add_indexes.py` (append `('material_price', ('source_material_id',))`)
- Modify: `testing/test_stock_and_delete_integrity.py` (wrap the direct `_bump_stock()` calls of the five `_bump_stock` tests in `with stock_document('data'):`), `testing/test_material_transfer.py` (the two direct `_bump_stock(lot, …)` calls, same wrap)
- Test: `testing/test_stock_ledger.py` (create; pytest; fixture copied from `testing/test_material_transfer.py`: `TESTING=True`, `WTF_CSRF_ENABLED=False`, `limiter.reset()`, `db.create_all()`, `seed_material_types()`, users `qa_admin`/`qa_worker`, client 'Клиент А', lot `steel` 1000x2000 2 mm cost 25 stock 10, a `Detail` 'Планка' on it, a `Product` 'Кутия')

**Interfaces - Produces:**
- `StockMovement(db.Model)`, table `stock_movement`: `id`, `ts DateTime default utcnow index`, `target_type String(10)`, `target_id Integer`, `quantity Float` (signed, stock unit), `doc_kind String(40)`, `doc_id Integer nullable`, `user_id Integer FK user.id nullable`, `note String(255) nullable`; `__table_args__ = (db.Index('ix_stock_movement_target', 'target_type', 'target_id', 'ts'), db.Index('ix_stock_movement_doc', 'doc_kind', 'doc_id'))`; relationship `user`.
- `MaterialPrice.source_material_id = db.Column(db.Integer, db.ForeignKey('material_price.id'), nullable=True, index=True)`, `source_material = db.relationship('MaterialPrice', remote_side=[id], foreign_keys=[source_material_id])`.
- `STOCK_DOC_KINDS = {'delivery_note': 'DeliveryNote', 'client_note': 'ClientDeliveryNote', 'production_order': 'ProductionOrder', 'order': 'Order', 'transfer': 'MaterialTransfer', 'scrap': 'MaterialScrap', 'data': None, 'unknown': None}` (kind -> model NAME, resolved with `globals()` like `_CATALOG_MODELS`; `'scrap'` is used by part A, its model does not exist yet - a kind whose model is missing is shown without a document).
- `STOCK_TARGET_TYPES = {MaterialPrice: 'material', Detail: 'detail', Product: 'product'}`.
- `stock_document(kind, doc=None, note=None)` - `@contextmanager`; pushes `(kind, doc, note)` on `g._stock_docs` (a list, created on first use), pops on exit. `doc` is an int id, a model instance (its `.id` is read when the row is written - after `_bump_stock()`'s flush, so an instance added to the session before the first bump already has one) or None.
- `set_stock_document(kind, doc=None, note=None)` - the same push without a pop: for routes (the stack dies with the request). Inner wins: the last pushed entry is the active one.
- `_bump_stock(target, quantity, note=None)` - unchanged arithmetic; for a persistent target it also `db.session.add(StockMovement(...))` with `target_type=STOCK_TARGET_TYPES[type(target)]`, `doc_kind/doc_id/note` from the active entry (`note` argument wins over the entry's note), `user_id = current_user.id if has_request_context() and current_user.is_authenticated else None`. No separate flush. Non-persistent targets (plain objects, rows not inserted yet) write no row and need no context.
- `_drop_stock_rows(kind, doc_id)` -> `int` deleted: `StockMovement.query.filter_by(doc_kind=kind, doc_id=doc_id).delete(synchronize_session=False)` (the session autoflushes pending rows first, so rows added a moment ago by a reversal go too).
- `_ledger_sum(target_type, target_id)` -> float: `coalesce(sum(quantity), 0)` for the target (used by tests, the backfill and the data step).

- [ ] **Step 1: Write the failing tests** in `testing/test_stock_ledger.py`:

```python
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
```

- [ ] **Step 2: Run** `py -m pytest testing/test_stock_ledger.py -q` - expect ImportError (`StockMovement`, `stock_document`).
- [ ] **Step 3: Implement** the Interfaces above in `app.py`; add `'_stock_docs'` to the `g.pop()` tuple in `retry_on_db_busy()`. Write the section comment and keep every new helper under it (the model classes stay with the other models).
- [ ] **Step 4: Write `migration/migrate_add_material_source.py`** (docstring in the style of `migrate_add_delivery_note_extra_costs.py`): `ALTER TABLE material_price ADD COLUMN IF NOT EXISTS source_material_id INTEGER REFERENCES material_price(id)`, `CREATE INDEX IF NOT EXISTS ix_material_price_source_material_id ON material_price (source_material_id)`. Append `('material_price', ('source_material_id',))` to `INDEXES` in `migrate_add_indexes.py`.
- [ ] **Step 5: Wrap the direct bumps** in `testing/test_stock_and_delete_integrity.py` and `testing/test_material_transfer.py` in `with stock_document('data'):` (import it).
- [ ] **Step 6: Run** `py -m pytest testing/test_stock_ledger.py -q`, `py -m pytest testing/test_stock_and_delete_integrity.py -q`, `py -m pytest testing/test_run_once_migrations.py -q` - expect PASS. `py -m pytest testing/test_material_transfer.py -q` still FAILS with RuntimeError inside the routes - that is Task 2.
- [ ] **Step 7: Stop and ask the owner before committing** (`app.py`, the two migration files, the three test files).

---

### Task 2: Every stock-moving route names its document; lot lineage

**Model for the subagent:** Opus (15 routes, three birth places of a lot; nothing may be missed - the test suite is the net).

**Files:**
- Modify: `app.py` only.
- Test: `testing/test_stock_ledger.py` (extend), the existing route tests (unchanged, must go green again).

**Interfaces - Consumes:** Task 1. **Produces:** nothing new; the rule "every route calls `set_stock_document(kind, doc)` right after it has its document and before its first `_bump_stock()`".

The document of each `_bump_stock()` call site (line numbers of 2026-12-14):

| route / helper | kind, doc | where to set |
|---|---|---|
| `create_delivery_note()` / `edit_delivery_note()` (`_apply_delivery_note_items` 14381, `_reverse_note_items` 14174/14178) | `'delivery_note'`, note | after the note exists in the session (create: right after `db.session.add(note)` + flush; edit: after `_lock_or_404`). Edit: `_drop_stock_rows('delivery_note', note.id)` right after `_reverse_note_items()` (the reversal's rows go too) |
| `create_client_delivery_note()` / `edit_client_delivery_note()` / `admin_order_issue()` (`_apply_client_delivery_note_items` 14759/14762) | `'client_note'`, note | same pattern; edit drops after the reversal |
| `_delete_note()` (both delete routes) | kind by `isinstance(note, DeliveryNote)` | set before `_reverse_note_items()`, `_drop_stock_rows()` after it |
| `create_material_transfer()` 15238-15239 | `'transfer'`, transfer | after `db.session.add(transfer)` |
| `delete_material_transfer()` 15280-15281 | `'transfer'`, transfer | before the loop; `_drop_stock_rows('transfer', transfer.id)` after it |
| `admin_production_report()` POST 19183/19195 + `_consume_detail_material` 5983 | `'order'`, order | after the component / item is locked (`order_item.order`), before the first bump |
| `admin_order_remnants()` 19392/19400, `admin_order_remnant_undo()` 19446/19448, `admin_cut_sheet()` 19809/19813, `admin_uncut_sheet()` 19890/19901/19906 | `'order'`, order | after `_lock_or_404(Order, …)` |
| `admin_delete_order()` 20448-20457 (soft delete) | `'order'`, order | after the lock; rows STAY (the order stays, `deleted_at`) |
| `complete_production_order()` 20676-20677, `delete_production_order()` 20709-20710 | `'production_order'`, job | after the lock; rows stay on a reversal (`reversed_at`) |

Notes per row (`_bump_stock(..., note=...)`), only where the document does not say it: `admin_cut_sheet()` lot row `f'лист {sheet.seq} от разкроя'`; `admin_production_report()` correction rows `f'корекция {stock_delta:+d}'` when `stock_delta < 0`; remnant decision rows `'остатък от лист'`; the rest None.

Lineage (`source_material_id`, written only on a NEW lot, never changed later):
- `_sheet_remnant_lot(source, …)` (~14644): when the lot `_find_or_create_delivery_target()` returns has no `source_material_id` and `lot.id != source.id` and the lot was created in this call (compare `lot.stock_quantity == 0 and lot.source_material_id is None` is not enough - detect creation by checking `sa_inspect(lot).pending or lot.id is None` BEFORE the helper flushes is impossible from outside; instead add the keyword `source_material=None` to `_find_or_create_delivery_target()` and set `new_row.source_material_id = source_material.id` when it creates a material row). `_sheet_remnant_lot()` passes `source_material=source`.
- `_find_or_create_delivery_target()` itself: a new material row created from `picked` / `source_row` (a client receipt copy of our lot, a new price lot of a matched row) gets `source_material_id = (source_material or source_row or picked).id` when that row exists and differs.
- `_transfer_target_lot()` (~15133): the copy gets `source_material_id=source.id` (a reused existing lot is left alone).

- [ ] **Step 1: Write the failing tests** in `testing/test_stock_ledger.py` (helpers: `_login(role)`, `_post_transfer`, the request helpers copied from `test_material_transfer.py` / `test_client_stock.py` / `test_production_stock_bump.py`):

```python
def test_transfer_writes_rows_and_lineage_and_delete_drops_them(env):
    c = _login('admin'); a = _client_a(); steel = _steel()
    _post_transfer(c, None, a, [(steel.id, 3)])
    t = MaterialTransfer.query.one(); lot = MaterialPrice.query.filter_by(owner_client_id=a).one()
    assert lot.source_material_id == steel.id
    assert {(r.target_id, r.quantity) for r in StockMovement.query.filter_by(doc_kind='transfer', doc_id=t.id)} == {(steel.id, -3), (lot.id, 3)}
    assert StockMovement.query.filter_by(doc_kind='transfer').first().user_id == _admin_id()
    c.post(f'/admin/material-transfers/{t.id}/delete')
    assert StockMovement.query.count() == 0 and _stock(steel.id) == 10 == _ledger_sum('material', steel.id) + 10

def test_delivery_note_create_edit_delete(env):
    # create: one row per line (+5 steel); edit to 7: rows rewritten, exactly one row (+7); delete: no rows, stock 10
    ...
    assert [r.quantity for r in StockMovement.query.filter_by(doc_kind='delivery_note', doc_id=note_id)] == [7]

def test_client_consume_with_remnant_rows_and_lineage(env):
    # a client's sheet lot (via a client receipt), consume 1 sheet with remnant 500x400 x1:
    # rows: (-1 lot), (+1 remnant lot) both doc_kind 'client_note'; remnant.source_material_id == lot.id

def test_production_order_complete_and_delete_keep_both_rows(env):
    # complete: material -x (production_order, job.id), detail +q; delete: two more rows with the opposite signs, 4 rows total

def test_production_report_rows_and_correction(env):
    # POST produced 5 -> rows: detail +5, lot -consumed (doc_kind 'order', doc_id order.id)
    # POST produced 3 -> two more rows: detail -2 (note 'корекция -2'), lot +share; sums == stock

def test_order_soft_delete_leaves_reversal_rows(env):
    # after production, POST delete: rows for the order double (reversals), sums == stock, rows remain

def test_every_test_target_sums_to_stock(env):
    # after the scenarios above: for every MaterialPrice/Detail/Product, _ledger_sum == stock_quantity - seeded stock
```

(Each test asserts `_ledger_sum(type, id) == stock - seed` for every touched row - seeded stock has no row; the backfill of Task 5 writes it as a `data` row in production.)

- [ ] **Step 2: Run** `py -m pytest testing/test_stock_ledger.py -q` - expect FAIL (RuntimeError from the routes).
- [ ] **Step 3: Implement** the table above and the lineage, in `app.py`.
- [ ] **Step 4: Run** `py -m pytest testing/test_stock_ledger.py -q` - PASS; then `py -m testing.run_all -j 4` - every file green. A test that fails with the RuntimeError names a route that moves stock without a document: fix the ROUTE, not the test (the only tests allowed to wrap `stock_document('data')` are the ones calling `_bump_stock()` directly).
- [ ] **Step 5: Stop and ask the owner before committing.**

---

### Task 3: Histories read the ledger (material rewritten, detail and product new)

**Model for the subagent:** Opus (the reader must keep a constant SELECT count and the links `test_material_history_links.py` pins).

**Files:**
- Modify: `app.py` - `admin_material_history()` (~12644, body replaced), new `admin_detail_history()`, `admin_product_history()`, helpers in the new section
- Modify: `templates/admin_material_history.html` (becomes the shared history template; keep the file name)
- Modify: `templates/storage_details.html`, `templates/storage_products.html` (name cell -> history link, like `storage_materials.html` line 37), `templates/detail_dxf_dashboard.html` and `templates/product_edit.html` (a "История на наличността" link next to the stock figure; if the page shows no stock figure, put it in the page's top button row)
- Modify: `templates/admin_client_delivery_note_print.html` (a `no-print` "Проследи" link after a detail/product line of a note issued from an order - `order` passed by `admin_client_delivery_note_print()`: `Order.query.filter_by(issued_note_id=note.id).first()` - to `url_for('admin_detail_history', detail_id=..., order=order.id)` / the product one)
- Modify: `testing/test_material_history_links.py` (extend), `testing/test_query_counts.py` (add `/admin/details/1/history`, `/admin/products/1/history` to `PAGES`)
- Test: `testing/test_stock_ledger.py` (extend)

**Interfaces - Produces:**
- `_stock_history(target_type, target_id, doc_filter=None)` -> `list[dict]` newest first; each dict: `date` (local date of `ts`), `kind` (label key below), `direction` `'in'|'out'`, `quantity` (abs), `party`, `note_number`, `url` (or None), `unit_price` (delivery line's `delivery_item_landed_price()` / client line's `unit_price` for a material target, else None), `notes` (the row's `note`, else the document's short text: a production job's `f'{job.quantity} бр. "{detail}" ({user})'`, an order row's `f'{produced} бр. "{name}"'` as today, a transfer's `Прехвърлен към/от …`), `user` (username or '-'). `doc_filter = ('order', order_id)` keeps only that document's rows. Implementation: one query for the rows, then ONE query per `doc_kind` present (`Model.query.filter(Model.id.in_(ids))` with the joinedloads today's history uses), plus one `DeliveryNoteItem` and one `ClientDeliveryNoteItem` query for the unit prices of a material target. Constant SELECT count regardless of row count.
- `STOCK_MOVE_LABELS = {(doc_kind, is_material, direction): label}` - the template's badge text and colour class come from here (`alert-success` for `in`, `alert-danger`/`alert-warning` as today): `('delivery_note', True, 'in')` -> 'Доставка' or 'Приемане на съхранение' (decided by `note.client_id`, key `'client_receipt'`), `('client_note', *, 'out')` -> `CLIENT_NOTE_KINDS[note.kind]`, `('client_note', True, 'in')` -> 'Остатък', `('production_order', True, 'out')` -> 'Взето за производство', `('production_order', True, 'in')` -> 'Върнато от производство', `('production_order', False, 'in')` -> 'Произведено (задача)', `('production_order', False, 'out')` -> 'Изтрита задача - сторно', `('order', True, 'out')` -> 'Производство по поръчка', `('order', True, 'in')` -> 'Върнато по поръчка / остатък', `('order', False, 'in')` -> 'Произведено по поръчка', `('order', False, 'out')` -> 'Корекция / изтрита поръчка', `('transfer', True, 'out')` -> 'Прехвърлен към друг собственик', `('transfer', True, 'in')` -> 'Прехвърлен от друг собственик', `('scrap', *, 'out')` -> 'Брак', `('scrap', True, 'in')` -> 'Остатък от брак', `('data', *, *)` -> 'Корекция (данни)', `('unknown', *, *)` -> 'Без документ'. A document that no longer loads (model missing / row gone) -> 'Без документ', no link.
- URLs exactly as today (`test_material_history_links.py`): delivery/client note prints; `admin_production_orders` + `#job-N`; `admin_production_report` + `#order-N` only while `order.deleted_at is None`; transfer print only for admins; scrap print (`admin_material_scrap_print`, part A) only for admins and only when the endpoint exists (`'admin_material_scrap_print' in app.view_functions`).
- `_lot_lineage(material)` -> `{'up': [MaterialPrice… root first], 'down': [MaterialPrice…]}`: `up` follows `source_material` (stop after 20 hops / a cycle), `down` = `MaterialPrice.query.filter_by(source_material_id=material.id)`.
- Routes: `GET /admin/details/<int:detail_id>/history` (`admin_detail_history`), `GET /admin/products/<int:product_id>/history` (`admin_product_history`), both `@role_required(['admin', 'worker'])` like the material one; optional `?order=<id>` -> `doc_filter`. All three render `admin_material_history.html` with `target_type`, `target`, `movements`, `lineage` (None for detail/product), `order_filter` (the Order or None), `active_page='storage'`.
- Template: title "История на движенията: …" (material: `format_material_option`, else `.name`); quantity cell `material_qty_text(target, q)` for a material, `f'{q:g} бр.'` otherwise; new columns "Потребител"; a "Произход" block above the table for a material: "Произлиза от: A → B → (тази партида)" with links to each lot's history and "От нея: …" for `down`; a line "Само движенията по поръчка № …" + a link without the filter when `order_filter` is set.

- [ ] **Step 1: Write the failing tests**: extend `testing/test_material_history_links.py` - its fixture inserts documents directly, so add the matching `StockMovement` rows there (one per movement, `ts`, `doc_kind`, `doc_id`) and keep every existing assertion; in `testing/test_stock_ledger.py`:

```python
def test_material_history_shows_ledger_labels_and_lineage(env):
    # transfer ours -> client, then the client lot's history page has 'Прехвърлен от Трафком', '30000001',
    # 'Произлиза от' with a link to /admin/materials/<steel>/history; steel's page lists the client lot under 'От нея'

def test_detail_history_and_order_filter(env):
    # production report produced 5 of 'Планка' on an order + a client note issuing 2:
    # /admin/details/<id>/history (worker ok, 200) shows 'Произведено по поръчка', '+5 бр.', 'Издаване на клиент', '-2 бр.'
    # ?order=<order.id> shows only the order rows and the text 'Само движенията по поръчка'
    # the issued note's print page (admin_order_issue) has href=".../history?order=<id>">Проследи</a>

def test_product_history_page(env):
    # a delivery note line of a product: /admin/products/<id>/history has 'Доставка' and '+3 бр.'

def test_unknown_document_row_has_no_link(env):
    # a StockMovement with doc_kind 'transfer', doc_id 999 -> page shows 'Без документ' and no href for that row
```

- [ ] **Step 2: Run** the three files - expect FAIL (404 on the new routes / missing text).
- [ ] **Step 3: Implement** `_stock_history()`, `STOCK_MOVE_LABELS`, `_lot_lineage()`, the two routes, replace the body of `admin_material_history()` (docstring rewritten: it reads the ledger), the template, the links.
- [ ] **Step 4: Run** `py -m pytest testing/test_stock_ledger.py -q`, `testing/test_material_history_links.py`, `testing/test_query_counts.py`, `testing/test_material_transfer.py`, `testing/test_client_stock.py`, `testing/test_order_cut_batch.py`, `testing/test_order_material_remnant.py`, `testing/test_smoke_all_pages.py` - PASS (the last one GETs the new one-int-argument routes).
- [ ] **Step 5: Stop and ask the owner before committing.**

---

### Task 4: `/admin/stock-movements` - the ledger page with filters and .xlsx

**Model for the subagent:** Sonnet.

**Files:**
- Modify: `app.py` (routes `admin_stock_movements`, `admin_stock_movements_export` in the new section), `templates/partials/subnav.html` (`'catalog'` group gets `('Движения', 'admin_stock_movements', True)` after 'Прехвърляния')
- Create: `templates/admin_stock_movements.html`
- Modify: `testing/test_query_counts.py` (`PAGES` += `/admin/stock-movements`)
- Test: `testing/test_stock_ledger.py` (extend)

**Interfaces - Produces:**
- `_stock_movements_query(args)` -> `(query, filters)`; `args` = `request.args`; filters: `target_type` (`material|detail|product|''`), `doc_kind` (a key of `STOCK_DOC_KINDS` or `''`), `from` / `to` (`YYYY-MM-DD`, inclusive, local dates compared on `ts` through `to_local`'s inverse: `from` at 00:00 local -> UTC), `q` (text: `StockMovement.note ILIKE %q%` OR the target's name matches - `MaterialPrice.display_name` / `Detail.name` / `Product.name` via three `in_` subqueries), `target_type` + `target_id` together (the history pages link here). Ordered `ts desc, id desc`, capped at 1000 rows on the page (a notice says so), uncapped in the export.
- `GET /admin/stock-movements` (`admin_stock_movements`, `@role_required('admin')`): rows described by `_stock_history`-style dicts (reuse: `_describe_movements(rows)` is the function `_stock_history()` calls after loading the rows - split it out so this page uses it on an arbitrary row list), plus the target name/link per row (batch loaded per type, one query each). Filters form (GET, inputs with `data-remember`, `remember_filters.js`), "Изтегли .xlsx" -> `GET /admin/stock-movements/export` (`admin_stock_movements_export`, same filters; `Workbook(write_only=True)`, columns Дата, Вид цел, Цел, Количество, Документ, №, Потребител, Бележка; `safe()` as in `admin_log_export()`).

- [ ] **Step 1: Write the failing tests**:

```python
def test_ledger_page_admin_only(env):
    assert _login('worker').get('/admin/stock-movements').status_code == 302

def test_ledger_page_filters_and_export(env):
    # after a transfer and a delivery note: no filter -> both documents on the page; ?doc_kind=transfer -> only '30000001';
    # ?target_type=detail -> none of the material rows; ?q=Стомана -> the lot rows; export returns an xlsx with len(rows)+1 lines
    # (open it with openpyxl.load_workbook(io.BytesIO(r.data)))
```

- [ ] **Step 2: Run** - FAIL (404).
- [ ] **Step 3: Implement** the routes, the template (table `users-table`, the same badge markup as the history template - move the badge into `templates/partials/stock_move_badge.html` and include it from both), the subnav entry.
- [ ] **Step 4: Run** `py -m pytest testing/test_stock_ledger.py -q`, `testing/test_query_counts.py`, `testing/test_subnav.py`, `testing/test_smoke_all_pages.py` - PASS.
- [ ] **Step 5: Stop and ask the owner before committing.**

---

### Task 5: Backfill data step

**Model for the subagent:** Opus (it must reproduce every movement today's history derives).

**Files:**
- Create: `migration/data_backfill_stock_movements.py`
- Modify: `migration/run_once.py` (`ONCE` += `'data_backfill_stock_movements'` with a one-line comment: "owner's decision 2026-12-14: the stock ledger - one row per movement of every existing document, a `data` row for what no document explains")
- Test: `testing/test_stock_ledger.py` (extend)

**Interfaces - Produces:**
- `migration/data_backfill_stock_movements.py` with `def run(verbose=True) -> dict` (`{'rows': n, 'diff_rows': n, 'lineage': n, 'skipped_docs': n}`) and `if __name__ == '__main__': with app.app_context(): run()` - `run()` itself expects an app context (the tests call it inside one). Idempotent per document: a `(doc_kind, doc_id)` that already has rows is skipped. Writes rows with `StockMovement(...)` directly (NOT through `_bump_stock()` - stock is already there), `ts` from the document:
  - `DeliveryNoteItem`: `+quantity` on `(target_type, target_id)`, `ts=note.created_at`, `user_id=note.created_by_id`.
  - `ClientDeliveryNoteItem`: `-quantity` on the target; `+remnant_qty` on `remnant_material_id` when set.
  - `ProductionOrder` with `status='done'`: material `-_material_stock_delta(material, actual_material_qty)` and detail `+quantity` at `completed_at`, `user_id=completed_by_id`; with `reversed_at`: the two opposite rows at `reversed_at`, `user_id=reversed_by_id`.
  - Orders (`doc_kind='order'`, `ts=order.created_at`): every `OrderItem` with `quantity_produced` -> `+quantity_produced` on `stock_target` (when not None); every `OrderItemComponent` with `quantity_produced` and `detail_id` -> `+quantity_produced` on the detail; rows with `material_consumed != 0` -> `-material_consumed` on `consumed_material_id`; every `OrderMaterialRemnant` with `extra_taken > 0` -> `-extra_taken` on `material_id` at `decided_at` (note `'остатък от лист'`), each returned piece -> `+1` per entry on its `material_id` at `decided_at` (grouped: one row per lot with the count); an order with `deleted_at` -> the opposite of all its rows at `deleted_at`, `user_id=deleted_by_id`.
  - `MaterialTransferItem`: `-quantity` source, `+quantity` target at `transfer.created_at`.
  - Then for every `MaterialPrice` / `Detail` / `Product`: `diff = stock_quantity - _ledger_sum(...)`; `abs(diff) > PRODUCTION_STOCK_TOLERANCE` -> one row `doc_kind='data'`, `quantity=diff`, `note='заден запис: разлика до наличността'`, `ts=utcnow`; printed as `data: <type> #<id> <name> <diff:+g>`.
  - Lineage (only where `source_material_id IS NULL`): remnant decisions' returned `material_id` <- `OrderMaterialRemnant.material_id`; `ClientDeliveryNoteItem.remnant_material_id` (when `remnant_width` set and `remnant_material_id != target_id`) <- `target_id`; transfer targets <- source of the first transfer (by id) that put stock there; a client lot (owner set) <- our single lot with the same `TRANSFER_LOT_IDENTITY` values (skip when 0 or 2+ candidates).
  - One `db.session.commit()` at the end; prints the counts.

- [ ] **Step 1: Write the failing tests** in `testing/test_stock_ledger.py` (fixture built by inserting documents directly, like `test_material_history_links.py`, with `stock_quantity` set to the exact sums so no `data` row is expected - plus one lot with stock 1 more than its documents explain):

```python
def test_backfill_matches_documents_and_is_idempotent(env):
    from migration.data_backfill_stock_movements import run
    first = run(verbose=False)
    for type_, row in _all_targets():
        assert _ledger_sum(type_, row.id) == pytest.approx(row.stock_quantity)
    assert StockMovement.query.filter_by(doc_kind='data').count() == 1   # the lot with the unexplained +1
    kinds = {r.doc_kind for r in StockMovement.query}
    assert kinds == {'delivery_note', 'client_note', 'production_order', 'order', 'transfer', 'data'}
    assert run(verbose=False)['rows'] == 0 and StockMovement.query.count() == first['rows'] + first['diff_rows']

def test_backfill_writes_diff_row(env): ...   # Review Focus 4: the page shows 'Корекция (данни)' without a link

def test_backfill_rows_dropped_with_document(env):
    # after run(): delete the transfer through the route -> its rows are gone, source/target sums still == stock

def test_backfill_lineage(env):
    # remnant lot from a decision -> source = the cut lot; transfer target -> source lot; client receipt copy -> our lot
```

- [ ] **Step 2: Run** - FAIL (module missing).
- [ ] **Step 3: Implement** the data step and the `ONCE` entry.
- [ ] **Step 4: Run** `py -m pytest testing/test_stock_ledger.py -q`, `testing/test_run_once_migrations.py` - PASS.
- [ ] **Step 5: Stop and ask the owner before committing.**

---

### Task 6: CLAUDE.md

**Model for the subagent:** Haiku.

**Files:** Modify `CLAUDE.md` (the worktree copy AND `C:\Projects\Trafcom_Website_New\CLAUDE.md` - the file is gitignored, the main checkout's copy is the one that lives on).

- [ ] **Step 1:** In "Stock tracking" add the paragraph **"Книга на движенията" (owner's decision 2026-12-14)**: `StockMovement` (fields, indexes), `stock_document()` / `set_stock_document()` and the rule that every stock-moving route sets its document before the first `_bump_stock()`, the RuntimeError in tests / `unknown` + logged error in production, `_drop_stock_rows()` on delete / edit (the ledger mirrors existing documents; reversal rows only for documents that stay: soft-deleted orders, reversed production jobs, corrections), `source_material_id` and where it is written, `_stock_history()` + `STOCK_MOVE_LABELS`, the three history routes and `?order=` ("Проследи"), `/admin/stock-movements` + export, the backfill step and its `data` rows. Mention the design doc path.
- [ ] **Step 2:** Update the paragraph that lists `admin_material_history()` labels (it now reads the ledger), the "Schema changes" migration list (`migration/migrate_add_material_source.py`), the data steps list (`migration/data_backfill_stock_movements.py`), and the Tests list (`testing/test_stock_ledger.py` - one line per group of cases; `test_material_history_links.py` and `test_query_counts.py` extended).
- [ ] **Step 3:** Copy the edited file over the main checkout's `CLAUDE.md`. Stop and ask the owner before committing (nothing of CLAUDE.md goes into git).

---

## Self-review notes

- Spec 6.1-6.5 map to Tasks 1-5; 7 (deploy with `update.sh`) is the owner's step after the merge; 8's test list is split over the tasks; 9's open choices decided here: `set_stock_document()` for routes (no re-indentation), instance id read at write time, one template with conditionals, lineage as two link lists.
- Deliberate choice (not in the spec): a live row's `ts` is the moment the stock moved, not the document's `note_date` - the document itself carries its date.
- `'scrap'` appears in `STOCK_DOC_KINDS` / labels now so part A adds no reader code.
