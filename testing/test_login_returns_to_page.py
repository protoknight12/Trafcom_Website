"""
pytest: a login goes back to the page the user was on (owner's request 2026-12-25) - the page that asked for the login
(?next=), else the last page this user opened in this browser, else the role's start page - and never to another site.

Run with: pytest testing/test_login_returns_to_page.py -v
"""
import atexit
import os
import tempfile

_db_fd, _db_path = tempfile.mkstemp(suffix='.db')
os.close(_db_fd)


def _cleanup_db_file():
    try:
        os.remove(_db_path)
    except OSError:
        pass


atexit.register(_cleanup_db_file)

os.environ['SECRET_KEY'] = 'test-secret-key-not-for-production'
os.environ['DATABASE_URL'] = f'sqlite:///{_db_path}'

import pyotp
import pytest
from werkzeug.security import generate_password_hash

from app import app as flask_app, db, User, limiter

TOTP_TEST_SECRET = pyotp.random_base32()


@pytest.fixture
def client():
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    limiter.reset()
    with flask_app.app_context():
        db.create_all()
        pw = generate_password_hash('pw1234567')
        db.session.add_all([User(username='boss', password=pw, role='admin'),
                            User(username='worker1', password=pw, role='worker'),
                            User(username='tfa', password=pw, role='admin', totp_secret=TOTP_TEST_SECRET)])
        db.session.commit()
    yield flask_app.test_client()
    with flask_app.app_context():
        db.session.remove()
        db.drop_all()


def _login(c, name='boss', url='/login'):
    r = c.post(url, data={'username': name, 'password': 'pw1234567'})
    assert r.status_code == 302
    return r.headers['Location']


def test_first_login_opens_the_start_page_of_the_role(client):
    with flask_app.test_request_context():
        from flask import url_for
        admin_start, start = url_for('admin_dashboard'), url_for('dashboard')
    assert _login(client) == admin_start
    client.get('/logout')
    assert _login(client, 'worker1') == start


def test_login_returns_to_the_last_opened_page(client):
    _login(client)
    assert client.get('/admin/materials?owner=x').status_code == 200
    # none of these is "the page I was on"
    client.get('/')
    client.get('/health')
    client.get('/admin/details', headers={'Sec-Fetch-Dest': 'iframe'})
    client.get('/admin/details', headers={'Sec-Fetch-Dest': 'empty'})
    assert client.get('/no-such-page').status_code == 404
    client.delete_cookie('session')                     # idle for too long
    client.get('/')
    assert _login(client) == '/admin/materials?owner=x'
    client.get('/logout')                               # and after a logout by hand
    assert _login(client) == '/admin/materials?owner=x'
    assert client.get('/login').headers['Location'] == '/admin/materials?owner=x'


def test_another_user_does_not_get_my_page(client):
    _login(client)
    client.get('/admin/materials')
    client.get('/logout')
    assert _login(client, 'worker1') == '/dashboard'


def test_the_page_that_asked_for_the_login_wins(client):
    _login(client)
    client.get('/admin/materials')
    client.delete_cookie('session')
    login_url = client.get('/admin/details?q=abc').headers['Location']
    assert login_url.startswith('/login?next=')
    assert 'action="/login?next=' in client.get(login_url).get_data(as_text=True)
    # a wrong password keeps it
    wrong = client.post(login_url, data={'username': 'boss', 'password': 'wrong'})
    assert wrong.status_code == 200 and 'action="/login?next=' in wrong.get_data(as_text=True)
    assert _login(client, url=login_url) == '/admin/details?q=abc'


def test_two_factor_login_keeps_the_page(client):
    assert _login(client, 'tfa', '/login?next=/admin/details') == '/login/2fa'
    r = client.post('/login/2fa', data={'code': pyotp.TOTP(TOTP_TEST_SECRET).now()})
    assert r.headers['Location'] == '/admin/details'


@pytest.mark.parametrize('bad', ['https://other.example/', '//other.example/', '/\\other.example', '/%09/other.example',
                                 'javascript:alert(1)', '/logout', '/no-such-page', '/admin/details/add'])
def test_bad_next_is_ignored(client, bad):
    _login(client)
    client.get('/admin/materials')
    client.get('/logout')
    assert _login(client, url='/login?next=' + bad) == '/admin/materials'
