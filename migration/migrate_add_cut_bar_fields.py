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
