"""
One-time data step (run by migration/run_once.py; owner's decision 2026-12-14): the stock ledger (StockMovement) for
the documents that existed before it - one row per movement, of the same shape the live routes write (doc_kind,
doc_id, sign, note), dated by the document. Stock is NOT touched (it is already there): the rows are inserted
directly, never through _bump_stock().

  delivery_note     +quantity per line on its target                       created_at, created_by_id
  client_note       -quantity per line; +remnant_qty on remnant_material_id created_at, created_by_id
  production_order  'done': material -stock delta, detail +quantity        completed_at, completed_by_id
                    reversed: the two opposite rows                        reversed_at, reversed_by_id
  order             produced lines / components +quantity_produced on their target, -material_consumed on the
                    frozen lot (one net row per line and lot)              created_at, no user
                    remnant decision: -extra_taken on the cut lot, +count per remnant lot, note 'остатък от лист'
                                                                           decided_at, decided_by_id
                    soft-deleted: the opposite of all of it                deleted_at, deleted_by_id
  transfer          -quantity source lot, +quantity target lot             created_at, created_by_id

Idempotent per document: a (doc_kind, doc_id) that already has rows (written by the live routes) is skipped. Then
every material / detail / product whose ledger does not add up to its stock_quantity gets ONE 'data' row with the
difference (note 'заден запис: разлика до наличността') - stock no document explains (e.g. a document deleted by an
older code path). Two deliberate choices: the 'data' row's ts is the target's created_at when the model has one, else
(MaterialPrice) its earliest ledger row minus one second, else now - so it reads as an opening balance before every document; order production rows have user_id NULL (Order.user_id is who
placed the order, not who produced it - nothing records that). Finally a lot's source_material_id is inferred where it is NULL (never overwritten).

    python -m migration.data_backfill_stock_movements
"""
import json
from collections import Counter
from datetime import datetime, timedelta

from app import (app, db, StockMovement, MaterialPrice, Detail, Product, DeliveryNote, ClientDeliveryNote,
                 ProductionOrder, Order, OrderItem, OrderMaterialRemnant, MaterialTransfer, TRANSFER_LOT_IDENTITY,
                 _material_stock_delta)

TOLERANCE = 1e-6
DIFF_NOTE = 'заден запис: разлика до наличността'
REMNANT_NOTE = 'остатък от лист'
REMNANT_SUFFIX = ' - остатък'
DOC_KINDS = ('delivery_note', 'client_note', 'production_order', 'order', 'transfer')
TARGETS = (('material', MaterialPrice), ('detail', Detail), ('product', Product))


def _reverse(moves):
    return [(t, i, -q, n) for t, i, q, n in moves]


def _order_moves(order):
    """(target_type, target_id, quantity, note) of what producing the order's lines moved."""
    moves = []
    for item in order.items:
        target = item.stock_target
        if item.quantity_produced and target is not None:
            moves.append(('detail' if isinstance(target, Detail) else 'product', target.id, item.quantity_produced,
                          None))
        rows = [item]
        for comp in item.components:
            if comp.quantity_produced and comp.detail_id:
                moves.append(('detail', comp.detail_id, comp.quantity_produced, None))
            rows.append(comp)
        moves += [('material', r.consumed_material_id, -r.material_consumed, None)
                  for r in rows if r.material_consumed and r.consumed_material_id]
    return moves


def _remnant_moves(decision):
    moves = [('material', decision.material_id, -decision.extra_taken, REMNANT_NOTE)] if decision.extra_taken > 0 else []
    returned = Counter(s.get('material_id') for s in json.loads(decision.returned_json or '[]') if s.get('material_id'))
    return moves + [('material', mid, n, REMNANT_NOTE) for mid, n in returned.items()]


def _lineage():
    """Fills source_material_id where it is NULL; returns how many lots got one."""
    lots = MaterialPrice.query.all()
    by_id = {m.id: m for m in lots}
    found = 0

    def link(lot_id, source_id):
        nonlocal found
        lot = by_id.get(lot_id)
        if lot is not None and source_id in by_id and source_id != lot_id and lot.source_material_id is None:
            lot.source_material_id = source_id
            found += 1

    for r in OrderMaterialRemnant.query.order_by(OrderMaterialRemnant.id):
        for s in json.loads(r.returned_json or '[]'):
            link(s.get('material_id'), r.material_id)
    for note in ClientDeliveryNote.query.order_by(ClientDeliveryNote.id):
        for it in note.items:
            if it.remnant_width and it.remnant_material_id:
                link(it.remnant_material_id, it.target_id)
    for t in MaterialTransfer.query.order_by(MaterialTransfer.id):
        for it in sorted(t.items, key=lambda i: i.id):
            link(it.target_material_id, it.source_material_id)
    # ponytail: O(lots^2) scans, fine for a one-off over a few thousand lots
    for lot in lots:
        if lot.source_material_id is not None:
            continue
        name = lot.display_name or ''
        cut = name.find(REMNANT_SUFFIX)
        if cut > 0:     # "<source name> - остатък[ tag]": the same-owner lot of that name and kind, when only one
            same = [m for m in lots if m.id != lot.id and m.display_name == name[:cut]
                    and all(getattr(m, f) == getattr(lot, f)
                            for f in ('owner_client_id', 'type', 'thickness_mm', 'brand', 'grade_id'))]
            if len(same) == 1:
                link(lot.id, same[0].id)
                continue
        if lot.owner_client_id is not None:     # a client's copy of our lot (receipt / transfer): our single twin
            same = [m for m in lots if m.owner_client_id is None
                    and all(getattr(m, f) == getattr(lot, f) for f in TRANSFER_LOT_IDENTITY)]
            if len(same) == 1:
                link(lot.id, same[0].id)
    return found


def run(verbose=True):
    """Backfills the ledger (see the module docstring); expects an app context. Returns the counts."""
    done = {(k, d) for k, d in db.session.query(StockMovement.doc_kind, StockMovement.doc_id).distinct()
            if d is not None}
    counts = dict.fromkeys(DOC_KINDS, 0)
    skipped = 0

    def todo(kind, doc_id):
        nonlocal skipped
        if (kind, doc_id) in done:
            skipped += 1
            return False
        return True

    def add(kind, doc_id, ts, user_id, moves):
        for target_type, target_id, qty, note in moves:
            if target_id is not None and abs(qty or 0) > TOLERANCE:
                db.session.add(StockMovement(ts=ts, target_type=target_type, target_id=target_id, quantity=qty,
                                             doc_kind=kind, doc_id=doc_id, user_id=user_id, note=note))
                counts[kind] += 1

    for note in DeliveryNote.query.options(db.selectinload(DeliveryNote.items)).order_by(DeliveryNote.id):
        if todo('delivery_note', note.id):
            add('delivery_note', note.id, note.created_at, note.created_by_id,
                [(it.target_type, it.target_id, it.quantity, None) for it in note.items])

    for note in ClientDeliveryNote.query.options(db.selectinload(ClientDeliveryNote.items)).order_by(ClientDeliveryNote.id):
        if todo('client_note', note.id):
            moves = []
            for it in note.items:
                moves.append((it.target_type, it.target_id, -it.quantity, None))
                if it.remnant_material_id and it.remnant_qty:
                    moves.append(('material', it.remnant_material_id, it.remnant_qty, None))
            add('client_note', note.id, note.created_at, note.created_by_id, moves)

    for job in (ProductionOrder.query.filter_by(status='done').options(db.joinedload(ProductionOrder.material))
                .order_by(ProductionOrder.id)):
        if todo('production_order', job.id):
            taken = _material_stock_delta(job.material, job.actual_material_qty or 0) if job.material else 0
            moves = [('material', job.material_id, -taken, None), ('detail', job.detail_id, job.quantity, None)]
            add('production_order', job.id, job.completed_at, job.completed_by_id, moves)
            if job.reversed_at is not None:
                add('production_order', job.id, job.reversed_at, job.reversed_by_id, _reverse(moves))

    decisions = {}
    for r in OrderMaterialRemnant.query.order_by(OrderMaterialRemnant.id):
        decisions.setdefault(r.order_id, []).append(r)
    for order in (Order.query.options(db.selectinload(Order.items).selectinload(OrderItem.components),
                                      db.selectinload(Order.items).joinedload(OrderItem.detail),
                                      db.selectinload(Order.items).joinedload(OrderItem.product))
                  .order_by(Order.id)):
        if not todo('order', order.id):
            continue
        moves = _order_moves(order)
        add('order', order.id, order.created_at, None, moves)
        for r in decisions.get(order.id, []):
            remnant = _remnant_moves(r)
            add('order', order.id, r.decided_at, r.decided_by_id, remnant)
            moves += remnant
        if order.deleted_at is not None:
            add('order', order.id, order.deleted_at, order.deleted_by_id, _reverse(moves))

    for t in MaterialTransfer.query.options(db.selectinload(MaterialTransfer.items)).order_by(MaterialTransfer.id):
        if todo('transfer', t.id):
            moves = []
            for it in t.items:
                moves += [('material', it.source_material_id, -it.quantity, None),
                          ('material', it.target_material_id, it.quantity, None)]
            add('transfer', t.id, t.created_at, t.created_by_id, moves)

    lineage = _lineage()

    db.session.flush()
    sums = {(t, i): s for t, i, s in db.session.query(StockMovement.target_type, StockMovement.target_id,
                                                         db.func.sum(StockMovement.quantity))
            .group_by(StockMovement.target_type, StockMovement.target_id)}
    now = datetime.utcnow()
    first_ts = {(t, i): m for t, i, m in db.session.query(StockMovement.target_type, StockMovement.target_id,
                                                          db.func.min(StockMovement.ts))
                .group_by(StockMovement.target_type, StockMovement.target_id)}
    diff_rows = 0
    for kind, model in TARGETS:
        for row in model.query.order_by(model.id):
            diff = (row.stock_quantity or 0) - (sums.get((kind, row.id)) or 0)
            if abs(diff) > TOLERANCE:
                earliest = first_ts.get((kind, row.id))
                ts = getattr(row, 'created_at', None) or (earliest - timedelta(seconds=1) if earliest else now)
                db.session.add(StockMovement(ts=ts, target_type=kind,
                                             target_id=row.id, quantity=diff, doc_kind='data', note=DIFF_NOTE))
                diff_rows += 1
                if verbose:
                    name = getattr(row, 'display_name', None) or getattr(row, 'name', '') or f'#{row.id}'
                    print(f'data: {kind} #{row.id} {name} {diff:+g}')
    db.session.commit()

    result = {'rows': sum(counts.values()), 'diff_rows': diff_rows, 'lineage': lineage, 'skipped_docs': skipped,
              **counts, 'data': diff_rows}
    if verbose:
        print(f'stock ledger backfill: {result}')
    return result


if __name__ == '__main__':
    with app.app_context():
        run()
