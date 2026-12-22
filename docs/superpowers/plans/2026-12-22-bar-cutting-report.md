# Отчитане по прътове в производството - Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** After every bar a turner reports on an order line cut from a linear lot (прът / тръба / профил with a known length) the real good pieces per line, the usable mm (a "- остатък" lot in metres) and the scrap mm; the bar leaves the lot whole; "Върни пръта" reverses one bar.

**Architecture:** No new tables. A reported bar is an `OrderCutSheet` row created already `cut` with `unit_qty` = the bar's real length in metres (NULL = a sheet = 1 stock unit); its pieces are `OrderCutSheetItem`; its remnant decision is an `OrderMaterialRemnant` with `cut_sheet_id`, `scrap_mm` and `returned_json = [{length, material_id}]`. Every place that today assumes "1 sheet = 1 stock unit" multiplies by `sheet.unit_qty or 1.0`. One new route, `POST /admin/production/cut-bars` -> `admin_cut_bar()`, does the whole report in one transaction; `admin_uncut_sheet()` reverses a bar and deletes its row.

**Tech Stack:** Flask + SQLAlchemy in `app.py` (single file), Jinja2 `templates/production_report.html` with plain JS (fetch + FormData + `window.CSRF_TOKEN`), pytest tests on SQLite under `testing/`.

**Spec:** `docs/superpowers/specs/2026-12-22-bar-cutting-report-design.md` (Bulgarian; §10а lists the decisions already taken, §9 the order of work this plan follows).

## Global Constraints

- Never edit a migration that is tracked in git (`.claude/hooks/guard_files.py` blocks it). The new migration is `migration/migrate_add_cut_bar_fields.py`, `ADD COLUMN IF NOT EXISTS`, re-runnable, run as `python -m migration.migrate_add_cut_bar_fields`.
- Tests never reach the real DB: every test module sets `DATABASE_URL` to a temp SQLite file before `import app` (copy the header of `testing/test_order_cut_batch.py`). Run one test file per process: `py -m pytest testing/<file>.py -q`.
- Every stock move: `set_stock_document('order', order)` after `_lock_or_404(Order, ...)`, then `_bump_stock()`; routes carry `@role_required(['admin', 'worker'])` + `@retry_on_db_busy(json_reply=True)`; lock order: `_lock_numbering('erp')` (only when a remnant may be born) -> `Order` -> `_lock_order_lines()` -> `MaterialPrice`.
- Linear stock is in METRES: one bar = `sheet_length_mm / 1000` stock units (`material_qty_text()` prints "7 бр. = 21 м").
- Code names keep "sheet" ("a unit cut whole"); only user-facing Bulgarian says "прът".
- Existing sheet tests (`testing/test_order_cut_plan.py`, `test_order_cut_batch.py`, `test_order_material_remnant.py`, `test_stock_ledger.py`, `test_query_counts.py`, `test_smoke_all_pages.py`) stay green with no change, except the one addition to `test_non_sheet_material_never_asks` in Task 6.
- Commit messages in Bulgarian, ending with `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`. Commit only files of this feature.
- Public repo: no secrets, no machine files.

## Review Focus

1. A bar lot whose `sheet_length_mm` is NULL or 0 (a rod lot entered without a length) must get no "Прътове" button and `admin_cut_bar()` must refuse it - `_cut_lot_kind()` returns None (Task 1 `test_cut_lot_kind`, Task 3 `test_refusals_move_nothing`).
2. A detail with `pieces_per_unit` set on a bar lot: its length per piece is `bar length / N`, not `effective_height` - the "over the bar" check and `_order_scrap()` both go through `_detail_material_unit_qty(detail, lot)` (Task 5 `test_pieces_per_unit_detail_on_a_bar`).
3. Two bars reported in a row on one lot must get seq 1, 2 and their `OrderCutSheetItem` rows must not collide (`uq_order_cut_sheet` is order+lot+seq) - Task 5 `test_two_bars_number_up_and_undo_keeps_numbers`.
4. A float crumb: 60 x 0.039 + 5 x 0.06 = 2.64 exactly in decimal, not in binary; every "<= bar" comparison uses a 1e-6 mm tolerance and every stock assertion `pytest.approx` (Task 3).
5. The remnant of a client's bar lot must be the client's lot (owner kept) priced 0, never ours - Task 2 `test_linear_remnant_lot` asserts `owner_client_id` and `cost_per_m2 == 0` for the client case.

---

### Task 1: Migration, model columns, `_cut_lot_kind()`, `unit_qty` in every "1 sheet = 1 unit" spot

**Files:**
- Create: `migration/migrate_add_cut_bar_fields.py`
- Modify: `app.py` (`OrderCutSheet` ~line 1404, `OrderMaterialRemnant` ~1454, `_order_material_needs()` ~6194, `_order_cut_groups()` gate ~6442, `admin_cut_plan_save()` gate ~20318, `admin_cut_sheet()` ~20570, `admin_uncut_sheet()` ~20660, `admin_order_remnant_undo()` ~20243, `admin_delete_order()` ~21211)
- Test: `testing/test_order_cut_bars.py` (new file, fixture + first tests; later tasks add to it)

**Interfaces:**
- Produces: `OrderCutSheet.unit_qty` (Float, nullable) and property `OrderCutSheet.unit -> float` (`self.unit_qty or 1.0`); `OrderMaterialRemnant.scrap_mm` (Float, nullable); relationship `OrderMaterialRemnant.cut_sheet` (`db.relationship('OrderCutSheet')`) and property `OrderMaterialRemnant.is_bar -> bool` (`bool(self.cut_sheet and self.cut_sheet.unit_qty)`); `_cut_lot_kind(lot) -> 'sheet' | 'bar' | None`; `_returned_units(remnant) -> Counter({material_id: stock units})` (a `{width, height}` entry = 1, a `{length}` entry = `length / 1000`).

- [ ] **Step 1: Write the migration**

```python
"""
One-off schema migration: reporting production by bars ("отчитане по прътове", owner 2026-12-22).
order_cut_sheet.unit_qty (DOUBLE PRECISION, NULL = a sheet = 1 stock unit; a bar = its real length in metres)
and order_material_remnant.scrap_mm (DOUBLE PRECISION, scrapped mm of a bar). See OrderCutSheet /
admin_cut_bar() in app.py. Safe to run more than once.

    python -m migration.migrate_add_cut_bar_fields
"""
from sqlalchemy import text

from app import app, db, OrderCutSheet, OrderMaterialRemnant

with app.app_context():
    OrderCutSheet.__table__.create(db.engine, checkfirst=True)
    OrderMaterialRemnant.__table__.create(db.engine, checkfirst=True)
    db.session.execute(text('ALTER TABLE order_cut_sheet ADD COLUMN IF NOT EXISTS unit_qty DOUBLE PRECISION'))
    db.session.execute(text('ALTER TABLE order_material_remnant ADD COLUMN IF NOT EXISTS scrap_mm DOUBLE PRECISION'))
    db.session.commit()

print('order_cut_sheet.unit_qty and order_material_remnant.scrap_mm added (or already present).')
```

- [ ] **Step 2: Write the test fixture and the first tests in `testing/test_order_cut_bars.py`**

Header exactly as `testing/test_order_cut_batch.py` (tempfile DB, `SECRET_KEY`, `DATABASE_URL`, then imports; also import `datetime`, `MaterialRequest`, `OrderMaterialReservation`, `OrderCutSheetItem`, `compose_material_name`, `_ledger_sum`). Fixture `ids` (same shape as there): admin `qa_admin`/`irrelevant123`, client `Клиент А`; lots (all `type='rods'` unless said, `cutting_speed_mm_per_min=None`):
- `brass`: `brand='Месинг'`, `sheet_width_mm=14`, `sheet_length_mm=3000`, `cost_per_m2=12`, `stock_quantity=21`, `notes='Шестостен S14'`, then `display_name=compose_material_name(lot)` (set inside the app context after the other fields, before `add`);
- `round`: same but `notes=None`, `display_name=compose_material_name(lot)`, `stock_quantity=6`;
- `brass_c`: `display_name='Месинг клиент'`, `sheet_width_mm=14`, `sheet_length_mm=3000`, `cost_per_m2=0`, `stock_quantity=3`, `owner_client_id=owner.id`;
- `sheet`: `type='sheets'`, `display_name='Стомана 2мм'`, 1000 x 2000, `thickness_mm=2`, `cost_per_m2=10`, `stock_quantity=10`;
- `nolen`: `display_name='Прът без дължина'`, `sheet_width_mm=14`, `sheet_length_mm=None`, `stock_quantity=5`.
Details: `bolt` ('Болт', `material_key='brass'`, width 14, height 39), `bush` ('Втулка', brass, 14 x 60), `roundpin` ('Щифт', `material_key='round'`, 14 x 39), `cbolt` ('Болт клиент', `material_key='brass_c'`, 14 x 100, `owner_client_id=owner.id`), `plate` ('Планка', `material_key='sheet'`, 500 x 400); all `total_length=1, pierce_count=1, calculated_price=1.0, stock_quantity=0`.
Orders (`status='new'`, `user_id=admin.id`, `customer_name='QA'`, one `OrderItem` per line, `unit_price=1.0`): `ORD-B` [(bolt, 410), (bush, 50)], `ORD-B2` [(bolt, 100)], `ORD-R` [(roundpin, 20)], `ORD-C` [(cbolt, 40)], `ORD-S` [(plate, 10)], `ORD-OLD` [(bolt, 4)].
Yield `dict(owner=owner.id, brass=, round=, brass_c=, sheet=, nolen=, bolt=, bush=, roundpin=, cbolt=, plate=, orders={number: (order_id, [item ids])})`.

Helpers: `c` fixture (login), `_bar(c, order_id, material_id, counts, bar_mm=3000, usable_mm=0, scrap_mm=0)` -> `c.post('/admin/production/cut-bars', data={'order_id': ..., 'material_id': ..., 'counts': json.dumps(counts), 'bar_mm': bar_mm, 'usable_mm': usable_mm, 'scrap_mm': scrap_mm})`; `_undo(c, sheet_id)` -> POST `/admin/production/cut-sheets/<id>/undo`; `_get(model, id)` (expunged row); `_stock(material_id)`; `_bars(order_id)` -> `[(id, seq, status, unit_qty, {key: qty})]` ordered by seq; `_remnant_lots(name_part)` -> `[(id, display_name, sheet_width_mm, sheet_length_mm, stock_quantity, cost_per_m2, price_per_unit, owner_client_id, notes, source_material_id)]` for lots whose name contains `' - остатък'` and `name_part`, by id; `_ledger_ok(material_id)` asserting `_ledger_sum('material', material_id) == pytest.approx(stock)`.

First tests (Task 1 scope only):

```python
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
```

- [ ] **Step 3: Run the new tests, expect failure**

Run: `py -m pytest testing/test_order_cut_bars.py -q`
Expected: FAIL - `ImportError: cannot import name '_cut_lot_kind'` (or `_returned_units`).

- [ ] **Step 4: Add the model fields and helpers in `app.py`**

- `OrderCutSheet`: after `copies`, `unit_qty = db.Column(db.Float, nullable=True)` with a comment (stock units ONE unit of the row took: NULL = a sheet = 1; a bar = its real length / 1000 in metres, frozen at the report so "Върни пръта" returns exactly it); property `unit` -> `self.unit_qty or 1.0`. Extend the docstring with two sentences on bars (`admin_cut_bar()` creates a row already `cut`, `copies=1`, no nest; see the spec).
- `OrderMaterialRemnant`: `scrap_mm = db.Column(db.Float, nullable=True)`; `cut_sheet = db.relationship('OrderCutSheet')`; property `is_bar`. Docstring: a bar's decision has `returned_json = [{length, material_id}]`, `sheets=1`, `scrap_count = 1` when nothing usable came back else 0, `extra_taken=0`, `scrap_mm`.
- `_cut_lot_kind(lot)` next to `_material_sheet_area_m2()` (~line 5971):
  ```python
  def _cut_lot_kind(lot):
      """'sheet' (price unit m2 + a sheet size), 'bar' (a linear type + a bar length) or None (no cutting report)."""
      if material_price_unit(lot.type) == 'm2':
          return 'sheet' if _material_sheet_area_m2(lot) else None
      if material_is_linear(lot.type) and (lot.sheet_length_mm or 0) > 0:
          return 'bar'
      return None
  ```
- `_returned_units(remnant)` next to `_remnant_lot_used()` (~line 21142): a `Counter`; per entry `s['length'] / 1000.0` when `'length' in s` else `1`.

- [ ] **Step 5: Thread `unit` through the sheet code paths**

- `_order_material_needs()`: `needs[sheet.material_id] += sheet.copies * sheet.unit`.
- `_order_cut_groups()`: replace `if material_price_unit(lot.type) != 'm2' or not sheet_m2: continue` by `kind = _cut_lot_kind(lot)` / `if not kind: continue` and add `'kind': kind` to the dict (Task 4 fills the bar output).
- `admin_cut_plan_save()`: gate becomes `if _cut_lot_kind(lot) != 'sheet': return refuse('Разкрой по листове има само за листов материал с въведен размер на листа.')`.
- `admin_cut_sheet()`: `unit = sheet.unit`; `row.material_consumed += share * count * unit`; `_bump_stock(lot, -count * unit, ...)`.
- `admin_uncut_sheet()`: `returned = _returned_units(decision) if decision else Counter()`; `row.material_consumed -= share * sheet.copies * unit`; `_bump_stock(lot, sheet.copies * unit, ...)`; the remnant lots lose the `_returned_units` quantity. (Deleting a bar row comes in Task 3.)
- `admin_order_remnant_undo()`: `returned = _returned_units(decision)`. (The bar refusal comes in Task 3.)
- `admin_delete_order()`: `returned = [_returned_units(r) for r in remnants]` (the loop already works per `(lot_id, count)`).

- [ ] **Step 6: Run the new tests and the sheet tests**

Run: `py -m pytest testing/test_order_cut_bars.py -q` -> PASS (2 tests).
Run each: `py -m pytest testing/test_order_cut_plan.py -q`, `py -m pytest testing/test_order_cut_batch.py -q`, `py -m pytest testing/test_order_material_remnant.py -q` -> PASS, unchanged counts.
The migration needs PostgreSQL; check it parses: `py -c "import ast; ast.parse(open('migration/migrate_add_cut_bar_fields.py', encoding='utf-8').read())"`.

- [ ] **Step 7: Commit**

```bash
git add migration/migrate_add_cut_bar_fields.py app.py testing/test_order_cut_bars.py
git commit -m "Прътове: unit_qty на реда от разкроя, scrap_mm на решението, _cut_lot_kind()" -m "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>"
```

---

### Task 2: Linear branch of `_sheet_remnant_lot()` (notes kept) and of `_order_scrap()`; the template reads `length`

**Files:**
- Modify: `app.py` (`_sheet_remnant_lot()` ~14851, `_order_scrap()` ~15164, `admin_production_report()` GET ~20125), `templates/production_report.html` (decided remnants loop, lines ~113-121)
- Test: `testing/test_order_cut_bars.py`

**Interfaces:**
- Consumes: Task 1's `_cut_lot_kind`, `_returned_units`, `OrderMaterialRemnant.is_bar` / `.cut_sheet`.
- Produces: `_sheet_remnant_lot(source, width, height, tag=None)` unchanged signature; for `material_is_linear(source.type)` `height` is the remnant's LENGTH in mm, unit price `cost_per_m2 * height / 1000` (ours), `None` (client); the name is composed with the source's `notes` kept (sheets too); `_order_scrap(order)` handles `{length}` returns and details with only a length.

- [ ] **Step 1: Write the failing tests**

```python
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
                                sheet_length_mm=300, stock_quantity=0.3)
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
```

- [ ] **Step 2: Run, expect failure**

Run: `py -m pytest testing/test_order_cut_bars.py -q -k "remnant_lot or order_scrap"`
Expected: FAIL (name `'Прът Месинг ⌀14×1374 - остатък'` / price computed as an area; scrap raises `KeyError: 'width'`).

- [ ] **Step 3: Implement**

`_sheet_remnant_lot()`:
- `linear = material_is_linear(source.type)`;
- composed name: `compose_material_name(source, sheet_width_mm=width, sheet_length_mm=height)` (drop `notes=None`);
- `unit_price = None if source.owner_client_id else (source.cost_per_m2 or 0) * (height / 1000 if linear else width * height / 1_000_000)`;
- pass `notes=source.notes` to `_find_or_create_delivery_target()`;
- docstring: the linear branch + "the remnant keeps the source's Забележка in its name and lookup key (owner 2026-12-22; existing remnant lots are not renamed)".

`_order_scrap()`:
- `if detail and (detail.width or detail.height): net[...] += _detail_material_unit_qty(detail, lot) * row.quantity_produced`;
- returned: `sum(s['length'] / 1000.0 if 'length' in s else s['width'] * s['height'] / 1_000_000.0 for s in rem.returned)`;
- docstring: a bar's returned remnant is its length in metres; the entered `scrap_mm` is display only (the formula already holds it: bar - remnant - pieces).

Template `production_report.html`, the `decided_remnants` loop: `{% for r in decided_remnants.get(order.id, []) if not r.is_bar %}` (bar decisions are listed in the "Прътове" dialog, Task 4); inside the size loop print `{% if s.length is defined %}{{ '%g'|format(s.length) }} мм{% else %}{{ '%g'|format(s.width) }}x{{ '%g'|format(s.height) }}{% endif %}`. In `admin_production_report()`'s GET add `db.joinedload(OrderMaterialRemnant.cut_sheet)` to the `decided_remnants` query (no N+1 for `is_bar`).

- [ ] **Step 4: Run tests**

Run: `py -m pytest testing/test_order_cut_bars.py -q` -> PASS (4).
Run: `py -m pytest testing/test_order_material_remnant.py -q`, `py -m pytest testing/test_client_stock.py -q`, `py -m pytest testing/test_material_scrap.py -q`, `py -m pytest testing/test_note_breakdown.py -q` -> PASS (the sheet remnant name for an uncomposed source is unchanged: "Стомана 2мм - остатък").

- [ ] **Step 5: Commit**

```bash
git add app.py templates/production_report.html testing/test_order_cut_bars.py
git commit -m "Прътове: остатъчна партида на линеен материал (пази забележката), брак по дължина" -m "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>"
```

---

### Task 3: `admin_cut_bar()`, "Върни пръта", the refusals

**Files:**
- Modify: `app.py` (new route after `admin_uncut_sheet()` ~20660; `admin_uncut_sheet()`; `admin_order_remnant_undo()`; the production-report POST refusal ~20055; `_planned_lot_warning()` ~6702; `_sync_order_reservation()` ~6736 and `_reserve_order_material()` ~6311 get a `requests=True` flag)
- Test: `testing/test_order_cut_bars.py`

**Interfaces:**
- Consumes: `_cut_lot_kind`, `_returned_units`, `OrderCutSheet.unit`, `is_bar`, `_sheet_remnant_lot`'s linear branch.
- Produces: `POST /admin/production/cut-bars` -> `admin_cut_bar()`; form `order_id`, `material_id`, `counts` (JSON `{"item:ID"|"component:ID": n}`), `bar_mm`, `usable_mm`, `scrap_mm`; JSON `{status: 'success', message: 'Отчетен прът N.'}` or `{status: 'error', message}` 400. `_sync_order_reservation(order, needs_before, requests=True)` / `_reserve_order_material(order, changes=None, requests=True)` - `requests=False` moves the reservation and raises no `MaterialRequest` (returns `[]`).

- [ ] **Step 1: Write the failing tests**

```python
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
```
(Check the delete route's URL with `grep -n "def admin_delete_order" -B3 app.py` and use it.)

- [ ] **Step 2: Run, expect failure**

Run: `py -m pytest testing/test_order_cut_bars.py -q`
Expected: the Task 1-2 tests PASS, the new ones FAIL with 404 on `/admin/production/cut-bars`.

- [ ] **Step 3: Implement `admin_cut_bar()` in `app.py` after `admin_uncut_sheet()`**

Exactly spec §6. The decisions the spec leaves open:
- Parsing: `counts = json.loads(request.form.get('counts') or '')` must be a dict; each value an int (`isinstance(v, int)` or a float with `is_integer()`, then `int`), `>= 0`; drop zeros; `bar_mm`, `usable_mm`, `scrap_mm` via `float(request.form.get(k) or 0)`; any parse error -> `refuse('Невалидни данни.')`.
- Messages (verbatim): `'Прътът е празен.'`; `'Невалидна дължина на пръта.'` (`bar_mm <= 0`, or `usable_mm` / `scrap_mm` < 0); `'Остатък под 10 мм е брак.'` (0 < usable_mm < 10); `f'Прътът не може да е по-дълъг от пръта на партидата ({num3(lot.sheet_length_mm)} мм).'`; `'Отчитане по прътове има само за прът, тръба или профил с въведена дължина.'` (`_cut_lot_kind(lot) != 'bar'`); `'Поръчката няма редове от този материал.'`; `'По тези редове вече е изразходван материал без отчет по прътове - довършете ги така.'`; `'Ред от пръта вече не е от този материал.'`; `f'"{_row_name(row)}": остават {max(0, needed - row.quantity_produced)} бр.'`; `f'Бройките, остатъкът и бракът надхвърлят пръта ({num3(bar_mm)} мм).'`; `f'Отказано: материалът "{format_material_option(lot)}" не стига за прът от {num3(bar_mm)} мм - свободни {num3(free)} м. Изчакайте доставката.'`; `'Поръчката е отказана или изтрита.'`.
- Lock order: `_lock_numbering('erp')` when `usable_mm > 0`; `order = _lock_or_404(Order, order_id)`; `set_stock_document('order', order)`; the status check; `_lock_order_lines(order)`; `lot = _lock_or_404(MaterialPrice, material_id)`; `_decided_lot_refusal(order, item)` for every `order.items` (refuse with its text).
- Piece length in mm = `_detail_material_unit_qty(detail, lot) * 1000` (0 without a detail); the sum check uses `> bar_mm + 1e-6`.
- Coverage: `entries = _open_material_reservations([lot.id]).get(order.id, [])`; `mine = next((e for e in entries if e['material'].id == lot.id), None)`; `free = mine['available'] if mine else (lot.stock_quantity or 0)`; refuse when `free < unit - PRODUCTION_STOCK_TOLERANCE`.
- `needs_before = _order_material_needs(order)` right after the locks, before any change.
- `seq = (db.session.query(db.func.max(OrderCutSheet.seq)).filter_by(order_id=order.id, material_id=lot.id).scalar() or 0) + 1`.
- Row: `OrderCutSheet(order_id, material_id, seq, copies=1, unit_qty=unit, status='cut', cut_at=datetime.utcnow(), cut_by_id=current_user.id, items=[OrderCutSheetItem(...)])`; `db.session.add(sheet)`; the lines as in `admin_cut_sheet()` with `share * unit`; `db.session.flush()`; `_bump_stock(lot, -unit, note=f'прът {seq}')`.
- Remnant: when `usable_mm > 0`: `remnant = _sheet_remnant_lot(lot, lot.sheet_width_mm, usable_mm)` (None -> `refuse(f'Остатъкът {num3(usable_mm)} мм не можа да бъде записан.')`), `_bump_stock(remnant, usable_mm / 1000.0, note='остатък от прът')`, `created = [{'length': usable_mm, 'material_id': remnant.id}]`.
- `OrderMaterialRemnant(order_id, material_id=lot.id, cut_sheet_id=sheet.id, sheets=1, scrap_count=0 if created else 1, extra_taken=0.0, returned_json=json.dumps(created), scrap_mm=scrap_mm, decided_by_id=current_user.id)`.
- `names = _negative_client_lots({('material', lot.id)} | ({('material', remnant.id)} if created else set()), details=False)` -> the usual refusal text.
- `refresh_order_status(order)`; `_sync_order_reservation(order, needs_before, requests=False)`; `db.session.commit()`; `log_action(f'Отчетен прът {seq} по поръчка {order.order_number} от "{lot.display_name}" ({num3(bar_mm)} мм, годни {num3(usable_mm)} мм, брак {num3(scrap_mm)} мм) - нова наличност {lot.stock_quantity:g}', details='\n'.join(lines))`.
- Docstring in the style of `admin_cut_sheet()`, naming the spec.

`_reserve_order_material(order, changes=None, requests=True)`: when `requests` is False return `[]` right after the flush (no shortage loop). `_sync_order_reservation(order, needs_before, requests=True)` passes it through.

- [ ] **Step 4: "Върни пръта" and the refusals**

- `admin_uncut_sheet()`: after the lot bump and the negative check, `if sheet.unit_qty: db.session.delete(sheet)` (a bar has no plan to go back to) else the existing `'planned'` reset; the message `f'Върнат прът {seq} - записът е изтрит.'` for a bar, the existing one for a sheet; the log text "Върнат прът N" for a bar; the remnant-lot bump note `'остатък от прът'` when `sheet.unit_qty`. The used-remnant refusal for a bar: `f'Отказано: остатъкът "{...}" от прът {sheet.seq} вече е използван или преместен - прътът не може да бъде върнат.'`. Read `seq`/`unit_qty` into locals before the delete.
- `admin_order_remnant_undo()`: after locking the decision, `if decision.is_bar: db.session.rollback(); flash('Остатъкът на прът се поправя с „Върни пръта“.', 'danger'); return back_to`.
- Production-report POST: `plan_row = OrderCutSheet.query.filter_by(order_id=..., material_id=_row_lot_id(row, detail)).first()`; `if plan_row and plan_row.unit_qty:` -> `'Този ред се реже по прътове - отчитайте с „Нов прът“, а грешен прът върнете с „Върни пръта“.'`; else the existing sheet message.
- `_planned_lot_warning()`: the query selects `material_id, unit_qty`; when a matching row has `unit_qty` the text is `f'"{item.item_name}" се реже по прътове - проверете отчетените пръти (бутон „Прътове“ в производствената справка).'`.

- [ ] **Step 5: Run tests**

Run: `py -m pytest testing/test_order_cut_bars.py -q` -> PASS (14).
Run each: `py -m pytest testing/test_order_cut_plan.py -q`, `testing/test_order_cut_batch.py`, `testing/test_order_material_remnant.py`, `testing/test_order_material_reservation.py`, `testing/test_order_edit_delete.py`, `testing/test_stock_ledger.py` -> PASS.

- [ ] **Step 6: Commit**

```bash
git add app.py testing/test_order_cut_bars.py
git commit -m "Прътове: отчитане на прът (POST /admin/production/cut-bars), „Върни пръта“, отказите" -m "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>"
```

---

### Task 4: `_order_cut_groups()` with `kind`; the "Прътове" button and `#cutBarDialog`

**Files:**
- Modify: `app.py` (`_order_cut_groups()` ~6442), `templates/production_report.html` (card loop ~123-150, dialogs ~333, JS ~785)
- Test: `testing/test_order_cut_bars.py`

**Interfaces:**
- Consumes: everything above.
- Produces: a group dict for `kind == 'bar'`: `{order_id, material_id, material_name, kind: 'bar', bar_mm, unit, lines: [{key, name, needed, produced, length_mm}], blocked, editable, sheets: [{id, seq, status, copies, bar_mm, items, label, usable_mm, scrap_mm, remnant_name}]}`; a sheet group gets `kind: 'sheet'` and keeps every existing key. JS: `openCutBars(g)`, `uncutBar(sheetId, btn)`, form `#cutBarForm` posting to `/admin/production/cut-bars` then `location.reload()`.

- [ ] **Step 1: Write the failing test**

```python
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
    assert 'Прътове (' in page and 'Прътове: 1 отчетен' in page and 'cutBarDialog' in page
    card = page.split(f'id="order-{order_id}"')[1].split('class="cut-plan"')[0]
    assert 'Промени' not in card
```

- [ ] **Step 2: Run, expect failure**

Run: `py -m pytest testing/test_order_cut_bars.py -q -k cut_groups` -> FAIL (`KeyError: 'bar_mm'`).

- [ ] **Step 3: `_order_cut_groups()`**

- Replace the `decided` query by one query of every `OrderMaterialRemnant` of `order_ids` (columns `order_id, material_id, cut_sheet_id, scrap_mm, returned_json`): `decided = {(o, m) ... if cut_sheet_id is None}`, `per_sheet = {cut_sheet_id: row}`.
- Remnant lot names: one `MaterialPrice.query.filter(MaterialPrice.id.in_(...))` for every `material_id` inside the bar rows' `returned_json` (skip the query when the set is empty) -> `{id: display_name}`.
- Per group: `kind = _cut_lot_kind(lot)`; `if not kind: continue`; both kinds emit `'kind': kind`; a bar group emits `bar_mm = lot.sheet_length_mm`, `unit = bar_mm / 1000`, `sheet_w/sheet_h/sheet_m2 = None`, lines with `'length_mm': _detail_material_unit_qty(d, lot) * 1000 if d else 0.0` (sheet lines keep `m2`); each sheet dict gets `'bar_mm': (s.unit_qty or 0) * 1000` and, from `per_sheet.get(s.id)`, `usable_mm` (the first `length` of `returned_json`, 0 when none), `scrap_mm` (`or 0`), `remnant_name` (the lot name or `''`). `blocked` for a bar group: `'Вече е изразходван материал без отчет по прътове.'`.
- Docstring: add the bar paragraph; still a constant number of queries (5).

- [ ] **Step 4: Template and JS**

In the `cut_plans` loop of `production_report.html`, branch on `g.kind == 'bar'`:
- button `<button type="button" class="btn-secondary" ... data-plan='{{ g|tojson|forceescape }}' onclick="openCutBars(JSON.parse(this.dataset.plan))">Прътове ({{ g.material_name }})</button>` when `not g.blocked and (order.status != 'completed' or g.sheets)`, else the muted span `Прътове ({{ elink(...) }})`; a line `<div class="text-small">Прътове: {{ g.sheets|length }} отчетен{{ 'и' if g.sheets|length != 1 }}</div>` when `g.sheets`.
- The sheet branch is the existing markup unchanged.

`#cutBarDialog` (after `#cutPlanDialog`, same classes): `<h3>Прътове</h3>`, `<p id="cutBarInfo">`, `<div id="cutBarList">` (reported bars), `<form id="cutBarForm" novalidate>` with `<h4 id="cutBarNewTitle">` ("Нов прът (3000 мм)"), a table `<tbody id="cutBarLines">` (one row per line: name, "остават Y бр.", `<input type="number" min="0" step="1" value="0" data-key>`), inputs `#cutBarMm` (value `g.bar_mm`, `max` `g.bar_mm`, label "Дължина на пръта, мм"), `#cutBarUsable` ("Остават годни, мм"), `#cutBarScrap` ("Брак, мм"), a live hint `#cutBarHint` ("използвано Σ бройки × дължина = … мм; остават … мм за остатък + брак + отрезки"), `#cutBarError`, buttons "Отказ" / "Отчети пръта". Add `#cutBarDialog [hidden]` to the `display: none !important` rule at the top of the template.

JS (textContent only, DB names): `let cutBar = null;` `openCutBars(g)` fills the info (`g.material_name + ' - прът ' + g.bar_mm + ' мм. След всеки прът въведете реалните годни бройки, годния остатък и брака в мм.'`), the list - one `fieldset` per `g.sheets` row: legend `'Прът ' + s.seq + ' (' + s.bar_mm + ' мм)'`, text `s.label + ' · остатък ' + (s.usable_mm ? s.usable_mm + ' мм → ' + s.remnant_name : '0') + ' · брак ' + s.scrap_mm + ' мм'`, a button "Върни пръта" with `dataset.confirm = 'Връщане на прът ' + s.seq + '? Прътът се връща цял в склада, детайлите от него се изваждат от изработеното и от склада, а годният остатък се изважда от остатъчната партида. Записът на пръта се изтрива.'` and `addEventListener('click', function () { uncutBar(s.id, btn); })` (the pattern of `cutPlanCutBlock`); the form rows from `g.lines`; the form hidden when `!g.editable`; `refreshCutBarHint()` on every `input` event; `showModal()`. `uncutBar(sheetId, btn)` = `uncutSheet` posting to `/admin/production/cut-sheets/<id>/undo` with errors into `#cutBarError`. Submit: FormData with `csrf_token`, `order_id`, `material_id`, `counts` (JSON of the non-zero inputs by `data-key`), `bar_mm`, `usable_mm`, `scrap_mm` -> `fetch('/admin/production/cut-bars', ...)`; success -> `location.reload()`, error -> `#cutBarError`.

Do not change the texts of `#remnantDialog` / `#cutPlanDialog`.

- [ ] **Step 5: Run tests**

Run: `py -m pytest testing/test_order_cut_bars.py -q` -> PASS (15).
Run: `py -m pytest testing/test_query_counts.py -q`, `py -m pytest testing/test_smoke_all_pages.py -q`, `py -m pytest testing/test_order_cut_plan.py -q` -> PASS.
Syntax of the template: `py -c "from jinja2 import Environment; Environment().parse(open('templates/production_report.html', encoding='utf-8').read())"`.
A browser check needs PostgreSQL - report "not verified in a browser".

- [ ] **Step 6: Commit**

```bash
git add app.py templates/production_report.html testing/test_order_cut_bars.py
git commit -m "Прътове: бутон и диалог в производствената справка" -m "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>"
```

---

### Task 5: Review-focus tests (pieces_per_unit on a bar, numbering)

**Files:**
- Test: `testing/test_order_cut_bars.py`

- [ ] **Step 1: Write the tests**

```python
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
```

- [ ] **Step 2: Run** `py -m pytest testing/test_order_cut_bars.py -q` -> PASS (17). On a failure fix the code, not the test.

- [ ] **Step 3: Commit**

```bash
git add testing/test_order_cut_bars.py
git commit -m "Прътове: тестове за детайл от една единица и номерацията" -m "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>"
```

---

### Task 6: The old remnant test learns about bars; CLAUDE.md

**Files:**
- Modify: `testing/test_order_material_remnant.py` (`test_non_sheet_material_never_asks`), `CLAUDE.md` (migration list ~line 181; a paragraph after "Cutting plan per sheet" ~line 1103; the Tests list)

- [ ] **Step 1: Extend `test_non_sheet_material_never_asks`**

Keep its three asserts byte for byte, then add: the rod lot never asks the group question even after the old-way production (`from app import _pending_remnants`; inside an app context `_pending_remnants([db.session.get(Order, order_id)]) == {}`); and a bar on a line already produced the old way is refused: `c.post('/admin/production/cut-bars', data={'order_id': order_id, 'material_id': ids['rods'], 'counts': json.dumps({f'item:{item}': 1}), 'bar_mm': 6000, 'usable_mm': 0, 'scrap_mm': 0})` -> 400 with `'без отчет по прътове'` in the message, stock still `60 - 2`.

Run: `py -m pytest testing/test_order_material_remnant.py -q` -> PASS.

- [ ] **Step 2: CLAUDE.md**

- Migration list (the line holding `migrate_add_cut_sheet_copies.py`): add `migration/migrate_add_cut_bar_fields.py`.
- After the "Cutting plan per sheet" paragraph (before "**FSCUT nest per sheet and its remnant**") a paragraph **Отчитане по прътове** (owner's decision 2026-12-22; spec `docs/superpowers/specs/2026-12-22-bar-cutting-report-design.md`, plan `docs/superpowers/plans/2026-12-22-bar-cutting-report.md`): a bar row = `OrderCutSheet` created `cut` with `unit_qty` = the bar's real length in metres (`copies=1`, no nest), `OrderCutSheetItem` = the good pieces per line, `OrderMaterialRemnant` with `cut_sheet_id`, `scrap_mm`, `returned_json=[{length, material_id}]` (`sheets=1`, `scrap_count` 1/0, `extra_taken=0`); `_cut_lot_kind()` ('sheet' / 'bar' / None) gates `_order_cut_groups()` and `admin_cut_plan_save()`; every "1 sheet = 1 unit" spot uses `sheet.unit` (`unit_qty or 1.0`), `_returned_units()` reads both entry shapes; `admin_cut_bar()` (`POST /admin/production/cut-bars`, staff, form fields, the checks, per-bar coverage = free stock minus earlier open orders' reservations >= the bar, no new `MaterialRequest` - `_sync_order_reservation(..., requests=False)`); the remnant through `_sheet_remnant_lot()`'s linear branch (stock in metres, €/m kept, the remnant keeps the source's `notes` in name and key - for sheets too; existing remnant lots not renamed); "Върни пръта" = `admin_uncut_sheet()` deleting the row, the only correction (`admin_order_remnant_undo()` refuses a bar decision, "Промени" hidden via `OrderMaterialRemnant.is_bar`); the report's delta input refused on a lot with bars; `_order_scrap()` with `length`; the dialog `#cutBarDialog` (`openCutBars()`); not done: bars on a `ProductionOrder`, a plan per bar, the cut-off width, a print page; existing DBs `python -m migration.migrate_add_cut_bar_fields` (deploy with `update.sh`); test `testing/test_order_cut_bars.py`.
- Tests section: one bullet for `testing/test_order_cut_bars.py` next to `test_order_cut_batch.py`.

- [ ] **Step 3: Commit**

```bash
git add testing/test_order_material_remnant.py CLAUDE.md
git commit -m "Прътове: CLAUDE.md и допълнение на теста за нелистов материал" -m "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>"
```

---

### Task 7: Whole suite

- [ ] **Step 1:** `py -m testing.run_all -j 4` -> exit 0 or 5. Any failure in a file this feature touched is fixed here; a failure elsewhere is checked against the same file's behaviour on `main` (read the diff, never switch branches) and reported if pre-existing.
- [ ] **Step 2:** `git status` shows nothing of this feature uncommitted; `git log --oneline main..HEAD` lists the commits.
