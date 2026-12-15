"""
One-off schema migration: adds the lot a material lot was born from (stock
ledger, owner's request 2026-12-14):
  - material_price.source_material_id INTEGER -> material_price.id - NULL
    for a lot with no known origin (the first delivery of a material, a lot
    created by hand); set when the lot was born from another lot (a remnant, a
    transfer copy, a new price lot split from a picked lot), plus its index.
The stock_movement table itself comes from db.create_all(). Safe to run more
than once.

    python -m migration.migrate_add_material_source
"""
from sqlalchemy import text

from app import app, db

with app.app_context():
    db.session.execute(text('''
        ALTER TABLE material_price
        ADD COLUMN IF NOT EXISTS source_material_id INTEGER REFERENCES material_price(id)
    '''))
    db.session.execute(text('''
        CREATE INDEX IF NOT EXISTS ix_material_price_source_material_id ON material_price (source_material_id)
    '''))
    db.session.commit()

print("material_price.source_material_id added (or already existed).")
