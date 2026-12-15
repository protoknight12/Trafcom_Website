"""
One-time data step (run by migration/run_once.py; owner's decision 2026-12-14): the fake client "БРАК" (id 5) was used
to write material off as scrap by transferring it to that "client". Now that there is a real "Протокол за брак":

  1. every MaterialTransfer to / from the client is reversed (_reverse_transfer(), in id order) - the material goes
     back to the lots it came from;
  2. the client's lots, now empty, are deleted (their ledger rows sum to 0 and are deleted first);
  3. our 3 mm 1250x2500 sheet lot (id 136) gets a scrap protocol for 1 sheet with one usable 1250x1250 piece kept
     (_record_scrap(), user NULL) - that sheet really was cut outside an order;
  4. the client is deleted.

Everything is checked before anything changes; when the database is not the expected one (another name, another
lot, a transfer that cannot be reversed, the lot would have nothing to scrap, something else still points at the
client) it prints why and changes nothing (run() returns False). Exits 1 when a pre-check fails, so run_once does not
record it; fix the data and run again. One transaction: any failure rolls back everything. Idempotent: no client = already
done, prints "nothing to do".

    python -m migration.data_scrap_client_cleanup
"""
import sys
from datetime import datetime

from app import (app, db, APP_TZ, PRODUCTION_STOCK_TOLERANCE, Client, MaterialPrice, MaterialTransfer,
                 MaterialTransferItem, StockMovement, DeliveryNoteItem, ClientDeliveryNoteItem, Offer,
                 ClientDeliveryNote, CustomerSatisfactionRecord, Detail, Product, DeliveryNote, MaterialScrap, Order,
                 User, _fk_references, _reverse_transfer, _record_scrap)

REASON = 'Рязан извън поръчка (почистване на данните)'
NOTES = 'Еднократна стъпка data_scrap_client_cleanup'
KEPT_PIECE = {'width': 1250, 'height': 1250, 'count': 1}

# admin_delete_client()'s list minus MaterialTransfer (reversed here) and MaterialPrice (checked lot by lot), plus the
# Order / User links admin_delete_client() would silently detach.
CLIENT_REFERENCES = (
    (Offer, Offer.client_id, 'оферти'), (ClientDeliveryNote, ClientDeliveryNote.client_id, 'издадени стокови разписки'),
    (CustomerSatisfactionRecord, CustomerSatisfactionRecord.client_id, 'анкети за удовлетвореност'),
    (Detail, Detail.owner_client_id, 'собствени детайли'), (Product, Product.owner_client_id, 'собствени продукти'),
    (DeliveryNote, DeliveryNote.client_id, 'приемания на съхранение'),
    (MaterialScrap, MaterialScrap.client_id, 'протоколи за брак'),
    (Order, Order.client_id, 'поръчки'), (User, User.client_id, 'потребители'),
)


def _lot_unused_but_transfers(lot):
    """_material_unused() not counting transfer lines (all of them are reversed and deleted before the lot)."""
    if _fk_references(lot, skip=(MaterialTransferItem.__tablename__,)):
        return False
    return not any(model.query.filter_by(target_type='material', target_id=lot.id).first()
                   for model in (DeliveryNoteItem, ClientDeliveryNoteItem))


def _problems(client, sheet, transfers):
    """Every reason the step must not run - empty list = go."""
    problems = []
    if client.name.strip().upper() != 'БРАК':
        problems.append(f'клиент #{client.id} се казва "{client.name}", не "БРАК"')
    if sheet is None:
        return problems + ['няма такава партида за листа']
    if sheet.owner_client_id is not None or sheet.type != 'sheets' or sheet.thickness_mm != 3 \
            or sorted((sheet.sheet_width_mm or 0, sheet.sheet_length_mm or 0)) != [1250, 2500]:
        problems.append(f'партида #{sheet.id} "{sheet.display_name}" не е наш лист 3 мм 1250x2500')

    # the reversal simulated in the order it runs: the same check _reverse_transfer() makes, transfer by transfer
    stock, targets = {}, set()
    for transfer in transfers:
        received = {}
        for item in transfer.items:
            for lot in (item.source_material, item.target_material):
                stock.setdefault(lot.id, lot.stock_quantity or 0)
            received[item.target_material_id] = received.get(item.target_material_id, 0) + item.quantity
            if transfer.to_client_id == client.id:
                targets.add(item.target_material_id)
        for mid, quantity in received.items():
            if stock[mid] < quantity - PRODUCTION_STOCK_TOLERANCE:
                problems.append(f'протокол за прехвърляне №{transfer.doc_number}: от партида #{mid} вече е използвано '
                                f'(наличност {stock[mid]:g}, прехвърлени {quantity:g})')
        for item in transfer.items:
            stock[item.target_material_id] -= item.quantity
            stock[item.source_material_id] += item.quantity
    if stock.get(sheet.id, sheet.stock_quantity or 0) < 1 - PRODUCTION_STOCK_TOLERANCE:
        problems.append(f'партида #{sheet.id} няма да има цял лист за бракуване след връщането')

    for lot in MaterialPrice.query.filter_by(owner_client_id=client.id).order_by(MaterialPrice.id):
        if lot.id not in targets:
            problems.append(f'партида #{lot.id} "{lot.display_name}" на клиента не е получена с прехвърляне към него')
        elif abs(stock[lot.id]) > PRODUCTION_STOCK_TOLERANCE:
            problems.append(f'партида #{lot.id} "{lot.display_name}" на клиента няма да остане празна ({stock[lot.id]:g})')
        elif not _lot_unused_but_transfers(lot):
            problems.append(f'партида #{lot.id} "{lot.display_name}" на клиента се използва другаде')
    for model, column, label in CLIENT_REFERENCES:
        if model.query.filter(column == client.id).first():
            problems.append(f'клиентът има {label}')
    return problems


def run(client_id=5, sheet_lot_id=136, verbose=True):
    def say(text):
        if verbose:
            print(text)

    client = db.session.get(Client, client_id)
    if client is None:
        say(f'data_scrap_client_cleanup: няма клиент #{client_id} - nothing to do')
        return True
    sheet = db.session.get(MaterialPrice, sheet_lot_id)
    transfers = (MaterialTransfer.query.filter(db.or_(MaterialTransfer.to_client_id == client_id,
                                                      MaterialTransfer.from_client_id == client_id))
                 .order_by(MaterialTransfer.id).all())
    problems = _problems(client, sheet, transfers)
    if problems:
        db.session.rollback()
        say('data_scrap_client_cleanup: нищо не е променено -\n  ' + '\n  '.join(problems))
        return False

    try:
        numbers = []
        for transfer in transfers:
            numbers.append(transfer.doc_number)
            error = _reverse_transfer(transfer)
            if error:
                db.session.rollback()
                say(f'data_scrap_client_cleanup: нищо не е променено - {error}')
                return False
        lots = MaterialPrice.query.filter_by(owner_client_id=client_id).order_by(MaterialPrice.id).all()
        lot_ids = [lot.id for lot in lots]
        for lot in lots:
            StockMovement.query.filter_by(target_type='material', target_id=lot.id).delete(synchronize_session=False)
            db.session.delete(lot)
        db.session.flush()
        scrap, error = _record_scrap(scrap_date=datetime.now(APP_TZ).date(), reason=REASON, notes=NOTES,
                                     items=[{'type': 'material', 'id': sheet_lot_id, 'quantity': 1,
                                             'pieces': [dict(KEPT_PIECE)]}], user_id=None)
        if error:   # _record_scrap() already rolled back
            say(f'data_scrap_client_cleanup: нищо не е променено - {error}')
            return False
        remnant_id = scrap.items[0].pieces[0].material_id
        db.session.delete(client)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    say(f'data_scrap_client_cleanup: върнати прехвърляния {", ".join(numbers) or "-"}; изтрити партиди на клиента '
        f'{", ".join(f"#{lot_id}" for lot_id in lot_ids) or "-"}; протокол за брак '
        f'№{scrap.doc_number} (остатък в партида #{remnant_id}); клиент #{client_id} изтрит')
    return True


if __name__ == '__main__':
    with app.app_context():
        if not run():
            sys.exit(1)
