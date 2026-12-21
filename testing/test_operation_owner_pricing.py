"""
pytest: an Operation of a detail with an owner is priced with the owner's per-service discount/markup
(ClientServicePrice, owner's decision 2026-12-21) - live, so it follows an owner change and a change of the terms;
a public detail stays at the list rate; both pages get the factors for their previews.

Run with:
    pytest testing/test_operation_owner_pricing.py -v
"""
import json
import re

import pytest
from flask import g
from werkzeug.security import generate_password_hash

from app import (app as flask_app, db, User, Client, ClientServicePrice, MaterialPrice, Detail, Service, Operation,
                 limiter, seed_material_types)


@pytest.fixture
def ids():
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    limiter.reset()
    with flask_app.app_context():
        db.create_all()
        seed_material_types()
        db.session.add(User(username='oop_admin', password=generate_password_hash('irrelevant123'), role='admin'))
        material = MaterialPrice(key='oop_steel', display_name='Стомана', type='sheets', cost_per_m2=10,
                                 sheet_width_mm=1000, sheet_length_mm=2000, thickness_mm=2)
        bend = Service(name='Огъване', pricing_mode='time', price_per_hour_eur=60)
        a, b = Client(name='Собственик А'), Client(name='Собственик Б')
        db.session.add_all([material, bend, a, b])
        db.session.flush()
        db.session.add_all([
            ClientServicePrice(client_id=a.id, service_id=bend.id, adjustment_type='markup', adjustment_percent=10),
            ClientServicePrice(client_id=b.id, service_id=bend.id, adjustment_type='discount', adjustment_percent=25)])
        detail = Detail(name='Планка', material_key='oop_steel', width=100, height=100, total_length=400,
                        pierce_count=1, calculated_price=1.0)
        db.session.add(detail)
        db.session.flush()
        db.session.add(Operation(detail_id=detail.id, service_id=bend.id, duration_minutes=10))
        db.session.commit()
        yield dict(detail=detail.id, bend=bend.id, a=a.id, b=b.id)
        db.session.remove()
        db.drop_all()


def _admin():
    g.pop('_login_user', None)
    c = flask_app.test_client()
    c.post('/login', data={'username': 'oop_admin', 'password': 'irrelevant123'})
    return c


def _cost():
    db.session.expire_all()
    return Operation.query.one().cost


def test_owner_change_takes_the_new_owners_rate(ids):
    c = _admin()
    assert _cost() == 10.0                                                   # public: list rate
    for owner, expected in ((ids['a'], 11.0), (ids['b'], 7.5), ('', 10.0)):
        c.post(f'/admin/details/{ids["detail"]}/owner', data={'owner_client_id': owner})
        assert _cost() == expected


def test_changed_terms_show_at_once(ids):
    c = _admin()
    c.post(f'/admin/details/{ids["detail"]}/owner', data={'owner_client_id': ids['a']})
    assert _cost() == 11.0
    c.post(f'/admin/clients/{ids["a"]}/pricing/update', data={f'service_{ids["bend"]}_type': 'markup',
                                                       f'service_{ids["bend"]}_percent': '50'})
    assert _cost() == 15.0


def test_pages_get_the_owners_rates(ids):
    c = _admin()
    listing = c.get('/admin/details').get_data(as_text=True)
    factors = json.loads(re.search(r'const ND_FACTORS = (\{.*?\});', listing).group(1))
    assert factors[str(ids['a'])] == {str(ids['bend']): 1.1}
    c.post(f'/admin/details/{ids["detail"]}/owner', data={'owner_client_id': ids['b']})
    page = c.get(f'/details/{ids["detail"]}/files').get_data(as_text=True)
    assert 'Огъване (45.00 €/час)' in page and '7.50 €' in page
