"""
pytest: photo gallery of finished parts - uploads are hidden by default, stored without EXIF (rotated by it first),
non-images are refused, a hidden photo is visible to admins only (page and file URLs), delete removes the files,
the management routes are admin only.

Run with:
    pytest testing/test_gallery.py -v
"""
import io
import os

import pytest
from flask import g
from PIL import Image
from werkzeug.security import generate_password_hash

from app import app as flask_app, db, User, GalleryPhoto, limiter


@pytest.fixture
def folder(tmp_path):
    old = flask_app.config['GALLERY_FOLDER']
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, GALLERY_FOLDER=str(tmp_path))
    limiter.reset()
    with flask_app.app_context():
        db.create_all()
        pw = generate_password_hash('irrelevant123')
        db.session.add_all([User(username='g_admin', password=pw, role='admin'),
                            User(username='g_worker', password=pw, role='worker')])
        db.session.commit()
        yield tmp_path
        db.session.remove()
        db.drop_all()
    flask_app.config['GALLERY_FOLDER'] = old


def _client(username=None):
    g.pop('_login_user', None)
    c = flask_app.test_client()
    if username:
        c.post('/login', data={'username': username, 'password': 'irrelevant123'})
    return c


def _get(client, url):
    g.pop('_login_user', None)  # the fixture's app context is reused between clients
    return client.get(url)


def _post(client, url, **kwargs):
    g.pop('_login_user', None)
    return client.post(url, **kwargs)


def _jpeg_with_exif():
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: rotate 90
    exif[0x8825] = {1: 'N', 2: (43.0, 0.0, 0.0)}  # GPS
    buf = io.BytesIO()
    Image.new('RGB', (2000, 1000), 'red').save(buf, 'JPEG', exif=exif)
    buf.seek(0)
    return buf


def _upload(client, *files):
    return _post(client, '/admin/gallery/upload', data={'photos': list(files)},
                 content_type='multipart/form-data', follow_redirects=True)


def _photos():
    db.session.expire_all()
    return GalleryPhoto.query.all()


def test_upload_is_hidden_rotated_resized_without_exif(folder):
    _upload(_client('g_admin'), (_jpeg_with_exif(), 'part.JPG'))
    [p] = _photos()
    assert not p.is_public
    with Image.open(folder / p.filename) as full:
        assert full.size == (800, 1600)  # rotated by EXIF, then max side 1600
        assert not full.getexif() and 'exif' not in full.info
    with Image.open(folder / p.thumb_filename) as thumb:
        assert max(thumb.size) == 500
        assert not thumb.getexif()


def test_transparent_png_is_flattened_on_white(folder):
    buf = io.BytesIO()
    Image.new('RGBA', (10, 10), (0, 0, 0, 0)).save(buf, 'PNG')
    buf.seek(0)
    _upload(_client('g_admin'), (buf, 'logo.png'))
    [p] = _photos()
    with Image.open(folder / p.filename) as img:
        assert img.getpixel((5, 5)) == (255, 255, 255)


def test_non_images_are_skipped_with_their_name(folder):
    r = _upload(_client('g_admin'), (io.BytesIO(b'not an image'), 'broken.jpg'), (io.BytesIO(b'x'), 'notes.txt'),
                (_jpeg_with_exif(), 'good.jpg'))
    assert r.status_code == 200
    assert 'broken.jpg' in r.get_data(as_text=True) and 'notes.txt' in r.get_data(as_text=True)
    assert len(_photos()) == 1
    assert len(os.listdir(folder)) == 2


def test_decompression_bomb_is_skipped(folder, monkeypatch):
    monkeypatch.setattr(Image, 'MAX_IMAGE_PIXELS', 1000)
    r = _upload(_client('g_admin'), (_jpeg_with_exif(), 'bomb.jpg'))
    assert r.status_code == 200 and 'bomb.jpg' in r.get_data(as_text=True)
    assert not _photos() and not os.listdir(folder)


def test_hidden_until_toggled(folder):
    admin, anon, worker = _client('g_admin'), _client(), _client('g_worker')
    _upload(admin, (_jpeg_with_exif(), 'part.jpg'))
    [p] = _photos()
    _post(admin, f'/admin/gallery/{p.id}/edit', data={'title': 'Фланец', 'description': 'Алуминий', 'sort_order': '3'})
    urls = [f'/gallery/photo/{p.id}', f'/gallery/photo/{p.id}/thumb']
    page = _get(anon, '/gallery')
    assert page.status_code == 200 and 'Фланец' not in page.get_data(as_text=True)
    for url in urls:
        assert _get(anon, url).status_code == 404
        assert _get(worker, url).status_code == 404
        r = _get(admin, url)
        assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
        r.close()

    _post(admin, f'/admin/gallery/{p.id}/visibility', data={'is_public': '1'})
    html = _get(anon, '/gallery').get_data(as_text=True)
    assert 'Фланец' in html and urls[1] in html
    for url in urls:
        r = _get(anon, url)
        assert r.status_code == 200 and r.mimetype == 'image/jpeg' and 'no-store' not in r.headers.get('Cache-Control', '')
        r.close()

    _post(admin, f'/admin/gallery/{p.id}/visibility', data={'is_public': '0'})
    assert _get(anon, urls[0]).status_code == 404


def test_order_sort_order_then_newest(folder):
    db.session.add_all([GalleryPhoto(filename='a.jpg', title='AAA', is_public=True, sort_order=1),
                        GalleryPhoto(filename='b.jpg', title='BBB', is_public=True),
                        GalleryPhoto(filename='c.jpg', title='CCC', is_public=True)])
    db.session.commit()
    html = _get(_client(), '/gallery').get_data(as_text=True)
    assert html.index('CCC') < html.index('BBB') < html.index('AAA')


def test_delete_removes_row_and_files(folder):
    admin = _client('g_admin')
    _upload(admin, (_jpeg_with_exif(), 'part.jpg'))
    [p] = _photos()
    assert len(os.listdir(folder)) == 2
    _post(admin, f'/admin/gallery/{p.id}/delete')
    assert not _photos() and not os.listdir(folder)


def test_admin_routes_refuse_others(folder):
    db.session.add(GalleryPhoto(filename='a.jpg', title='AAA'))
    db.session.commit()
    [p] = _photos()
    for client in (_client(), _client('g_worker')):
        assert _get(client, '/admin/gallery').status_code == 302
        for url, data in [(f'/admin/gallery/{p.id}/edit', {'title': 'x'}),
                          (f'/admin/gallery/{p.id}/visibility', {'is_public': '1'}),
                          (f'/admin/gallery/{p.id}/delete', {})]:
            assert _post(client, url, data=data).status_code == 302
        assert _upload(client, (_jpeg_with_exif(), 'part.jpg')).status_code == 200  # landed on the redirect target
    [p] = _photos()
    assert p.title == 'AAA' and not p.is_public and not os.listdir(folder)
    assert _get(_client('g_admin'), '/admin/gallery').status_code == 200
