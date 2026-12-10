"""
One-off schema migration: adds the supplier delivery note's extra costs
(transport, packaging, cutting ...; owner's request 2026-12-10):
  - delivery_note.extra_costs_json TEXT - JSON list of the note's extra costs
    (name, amount EUR, the DeliveryNoteItem ids it is spread over);
  - delivery_note_item.extra_cost FLOAT - the line's allocated share of those
    costs, EUR. Safe to run more than once.

    python -m migration.migrate_add_delivery_note_extra_costs
"""
from sqlalchemy import text

from app import app, db

with app.app_context():
    db.session.execute(text('''
        ALTER TABLE delivery_note
        ADD COLUMN IF NOT EXISTS extra_costs_json TEXT
    '''))
    db.session.execute(text('''
        ALTER TABLE delivery_note_item
        ADD COLUMN IF NOT EXISTS extra_cost FLOAT
    '''))
    db.session.commit()

print("delivery_note.extra_costs_json and delivery_note_item.extra_cost added (or already existed).")
