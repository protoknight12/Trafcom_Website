"""
One-off schema migration: everything FusionSolar reports about the office is kept (owner 2026-12-22).
office_solar_day.data_json / hours_json (TEXT, NULL = not asked for yet) and the table office_solar_alarm.
See _office_history_tick() in app.py. Safe to run more than once.

    python -m migration.migrate_add_office_solar_log
"""
from sqlalchemy import text

from app import app, db, OfficeSolarAlarm, OfficeSolarDay

with app.app_context():
    OfficeSolarDay.__table__.create(db.engine, checkfirst=True)
    OfficeSolarAlarm.__table__.create(db.engine, checkfirst=True)
    db.session.execute(text('ALTER TABLE office_solar_day ADD COLUMN IF NOT EXISTS data_json TEXT'))
    db.session.execute(text('ALTER TABLE office_solar_day ADD COLUMN IF NOT EXISTS hours_json TEXT'))
    db.session.commit()

print('office_solar_day.data_json / hours_json and office_solar_alarm added (or already present).')
