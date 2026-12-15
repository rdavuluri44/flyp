"""UTC attachments as links: filed into the space's own Nextcloud (photos, other files) or Paperless (documents), only
for known senders, once, with a link and basic metadata kept in the index."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os

import httpx
import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from conftest import ORIGIN, RP_ID, Api
from flyp_api.app import create_app
from flyp_api.models import Base, UtcAttachment, UtcCursor
from flyp_api.settings import Config, Deployment
from flyp_api.utc import attachments as att_mod
from flyp_api.utc.attachments import FilingError, classify, decrypt_media, file_once, stored_name
from flyp_api.utc.jmap import Jmap
from flyp_api.utc.matrix import Matrix
from flyp_api.utc.spaces import load
from flyp_api.utc.worker import chat_once, mail_once
from softauthn import SoftPasskey
from test_utc import _foreign_keys  # noqa: F401 - SQLite checks foreign keys in these tests too
from utc_fakes import ME, FakeMailServer, FakeMatrix, FakeNextcloud, FakePaperless, joined_room, member, message

ME_CHAT = '@me:chat.test'
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64
PDF = b'%PDF-1.4\n% a small test document\n%%EOF\n'


@pytest.fixture
def home(tmp_path):
    for name, value in (('mail', 'not-a-real-secret'), ('matrix', 'not-a-real-token'), ('files', 'app-password'),
                        ('docs', 'admin-password')):
        (tmp_path / name).write_text(value)
    spaces_file = tmp_path / 'spaces.json'
    spaces_file.write_text(json.dumps({'spaces': [
        {'name': 'home', 'kind': 'user', 'owners': ['alice'],
         'mail': {'url': 'http://mail.test:8080', 'account': ME, 'addresses': [ME], 'login_as': 'admin',
                  'secret_file': str(tmp_path / 'mail')},
         'matrix': {'url': 'http://chat.test:8008', 'user_id': ME_CHAT, 'token_file': str(tmp_path / 'matrix')},
         'files': {'url': 'http://files.test', 'public_url': 'https://files.example.test', 'user': 'alice',
                   'secret_file': str(tmp_path / 'files')},
         'docs': {'url': 'http://docs.test:8000', 'public_url': 'https://docs.example.test', 'user': 'flyp-admin',
                  'secret_file': str(tmp_path / 'docs')}}]}))
    url = f'sqlite+aiosqlite:///{tmp_path / "a.sqlite"}'
    config = Config(Deployment(rp_id=RP_ID, origin=ORIGIN, cookie_secure=False, database_url=url,
                               utc_spaces_file=str(spaces_file)))
    mail, chat, files, docs = FakeMailServer(), FakeMatrix(ME_CHAT), FakeNextcloud('alice'), FakePaperless()
    app = create_app(config, server_secret=b'test')

    async def init():
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(init())

    def route(request: httpx.Request) -> httpx.Response:
        return {'mail.test': mail, 'chat.test': chat, 'files.test': files, 'docs.test': docs}[
            request.url.host].handle(request)

    class Home:
        pass
    h = Home()
    h.app, h.config, h.mail, h.chat, h.files, h.docs, h.url = app, config, mail, chat, files, docs, url
    h.space = load(str(spaces_file))['home']

    def run(coro_factory, config=None):
        async def go():
            engine = create_async_engine(url)
            http = httpx.AsyncClient(transport=httpx.MockTransport(route))
            jmap = Jmap(h.space.mail.url, h.space.mail.login(), http)
            try:
                return await coro_factory(async_sessionmaker(engine, expire_on_commit=False), config or h.config,
                                          http, jmap)
            finally:
                await http.aclose()
                await engine.dispose()
        return asyncio.run(go())

    h.take_mail = lambda: run(lambda f, c, http, jmap: mail_once(f, c, h.space, jmap))
    h.take_chat = lambda: run(lambda f, c, http, jmap: chat_once(
        f, c, h.space, Matrix(h.space.matrix.url, 'x', http), ME_CHAT, wait_seconds=0))
    h.file = lambda config=None: run(lambda f, c, http, jmap: file_once(f, c, h.space, http, jmap), config)

    def rows():
        async def go():
            engine = create_async_engine(url)
            async with async_sessionmaker(engine)() as s:
                found = list((await s.execute(select(UtcAttachment).order_by(UtcAttachment.name))).scalars())
            await engine.dispose()
            return found
        return asyncio.run(go())
    h.rows = rows

    def reset_mail_cursor():
        async def go():
            engine = create_async_engine(url)
            async with engine.begin() as conn:
                await conn.execute(UtcCursor.__table__.delete())
            await engine.dispose()
        asyncio.run(go())
    h.reset_mail_cursor = reset_mail_cursor
    return h


@pytest.fixture
def alice(home):
    with TestClient(home.app) as client:
        api = Api(client)
        api.register('alice', SoftPasskey(RP_ID, ORIGIN))
        yield api


def thread_items(api, name):
    threads = api.get('/api/utc/home/threads/contacts').json()['threads']
    person = next(t['person'] for t in threads if t['person']['name'] == name)
    return api.get(f"/api/utc/home/people/{person['id']}/items").json()['items']


# ---------------------------------------------------------------------------------------------------- rules
def test_classify_and_names():
    assert classify('image/jpeg') == 'photo' and classify('video/mp4') == 'photo'
    assert classify('application/pdf') == 'document' and classify('application/octet-stream', 'scan.PDF') == 'document'
    assert classify('text/plain') == 'document'
    assert classify('application/vnd.openxmlformats-officedocument.wordprocessingml.document') == 'file'
    assert att_mod.clean_file_name('../../etc/pass:wd') == 'etc pass wd'
    assert len(att_mod.clean_file_name('a' * 300 + '.pdf')) <= 120
    assert att_mod.clean_file_name('a' * 300 + '.pdf').endswith('.pdf')


def test_mail_parts_leave_out_inline_layout_images():
    email = {'attachments': [
        {'partId': '2', 'blobId': 'b1', 'name': 'ticket.pdf', 'type': 'application/pdf', 'size': 10,
         'disposition': 'attachment'},
        {'partId': '3', 'blobId': 'b2', 'name': 'logo.png', 'type': 'image/png', 'size': 5, 'disposition': 'inline',
         'cid': 'logo@x'},
        {'partId': '4', 'blobId': 'b3', 'name': None, 'type': 'image/jpeg', 'size': 7, 'disposition': 'inline'}]}
    found = att_mod.mail_attachments(email)
    assert [(a.part, a.name) for a in found] == [('2', 'ticket.pdf'), ('4', 'attachment')]
    assert att_mod.mail_text({'textBody': [{'partId': '1', 'type': 'text/html'}],
                              'bodyValues': {'1': {'value': '<p>Hello&nbsp;<b>there</b></p><style>x{}</style>'}}}
                             ).split() == ['Hello', 'there']


def test_encrypted_chat_file_is_decrypted_and_checked():
    key, iv = os.urandom(32), os.urandom(8) + b'\x00' * 8
    plain = b'a photo' * 100
    enc = Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor()
    cipher = enc.update(plain) + enc.finalize()
    k = base64.urlsafe_b64encode(key).decode().rstrip('=')
    v = base64.b64encode(iv).decode().rstrip('=')
    sha = base64.b64encode(hashlib.sha256(cipher).digest()).decode().rstrip('=')
    assert decrypt_media(cipher, k, v, sha) == plain
    with pytest.raises(FilingError) as wrong:
        decrypt_media(cipher + b'x', k, v, sha)
    assert wrong.value.kind == 'hash_mismatch'


# ---------------------------------------------------------------------------------------------------- mail
def test_known_sender_files_photo_to_nextcloud_and_pdf_to_paperless_once(home, alice):
    home.mail.contacts = ['friend@example.test']
    home.mail.deliver('friend@example.test', 'Friend', 'Trip', 'Tickets attached',
                      files=[('ticket.pdf', 'application/pdf', PDF), ('beach.png', 'image/png', PNG)],
                      inline=[('logo.png', 'image/png', b'logo')])
    home.take_mail()
    assert [a.name for a in home.rows()] == ['beach.png', 'ticket.pdf']  # the layout logo is not an attachment
    assert home.file() == 1  # the photo is filed; the PDF is with Paperless, still being taken in
    photo = next(r for r in home.rows() if r.kind == 'photo')
    folder, name = next(iter(home.files.files)).rsplit('/', 1)
    assert folder == 'Photos/From messages/2026/12' and name.startswith('beach (') and name.endswith(').png')
    assert photo.state == 'filed' and photo.link.startswith('https://files.example.test/f/')
    assert photo.source_ref == '' and photo.target == 'nextcloud'
    home.docs.consume()
    assert home.file() == 1
    pdf = next(r for r in home.rows() if r.kind == 'document')
    assert pdf.state == 'filed' and pdf.link == 'https://docs.example.test/documents/1/details'
    assert home.docs.documents[1]['owner'] is None  # the space's, not the uploading administrator's
    shown = thread_items(alice, 'Friend')[0]['attachments']
    assert [(a['name'], a['kind'], a['state'], a['target']) for a in shown] == [
        ('beach.png', 'photo', 'filed', 'nextcloud'), ('ticket.pdf', 'document', 'filed', 'paperless')]
    assert all(a['link'] for a in shown)
    # Taken in again from the start (a lost cursor) and filed again: nothing new anywhere.
    home.reset_mail_cursor()
    home.take_mail()
    assert home.file() == 0
    assert len(home.rows()) == 2 and home.files.puts == 1 and home.docs.uploads == 1
    assert len(home.mail.downloads) == 2


def test_same_document_already_in_paperless_is_linked_not_uploaded(home, alice):
    # Filed earlier by an older Paperless (MD5 checksums): still found.
    home.docs.documents[7] = {'id': 7, 'checksum': hashlib.md5(PDF).hexdigest(), 'title': 'x', 'owner': 1}
    home.mail.contacts = ['friend@example.test']
    home.mail.deliver('friend@example.test', 'Friend', 'Again', 'Same ticket',
                      files=[('ticket.pdf', 'application/pdf', PDF)])
    home.take_mail()
    home.file()
    (row,) = home.rows()
    assert row.state == 'filed' and row.link.endswith('/documents/7/details') and home.docs.uploads == 0


def test_unknown_senders_attachments_wait_until_accepted_and_junk_never(home, alice):
    home.mail.deliver('stranger@example.test', 'Stranger', 'Photos', 'See',
                      files=[('a.png', 'image/png', PNG)])
    home.mail.deliver('spam@example.test', 'Spam', 'Prize', 'Open', box='mb-junk',
                      files=[('prize.pdf', 'application/pdf', PDF)])
    home.take_mail()
    assert home.file() == 0 and home.mail.downloads == [] and home.files.puts == 0
    shown = alice.get('/api/utc/home/requests').json()['requests'][0]['last']['attachments']
    assert shown[0]['state'] == 'waiting' and shown[0]['link'] == ''
    person = alice.get('/api/utc/home/requests').json()['requests'][0]['person']
    alice.post(f"/api/utc/home/people/{person['id']}/accept")
    assert home.file() == 1 and home.files.puts == 1
    assert {r.name: r.state for r in home.rows()} == {'a.png': 'filed', 'prize.pdf': 'waiting'}


def test_too_large_stays_in_its_source(home, alice):
    home.mail.contacts = ['friend@example.test']
    home.mail.deliver('friend@example.test', 'Friend', 'Video', 'Big one',
                      files=[('film.mp4', 'video/mp4', b'x' * (1024 * 1024 + 1))])
    home.take_mail()
    assert home.file(home.config.with_values(utc_attachment_max_mb=1)) == 1
    (row,) = home.rows()
    assert (row.state, row.reason, row.link) == ('skipped', 'too_large', '') and home.files.puts == 0
    assert home.mail.downloads == []  # the size the mail server gave was enough to decide


def test_failures_retry_then_give_up(home, alice):
    home.mail.contacts = ['friend@example.test']
    home.mail.deliver('friend@example.test', 'Friend', 'Gone', 'x', files=[('a.png', 'image/png', PNG)])
    home.take_mail()
    home.mail.blobs.clear()  # the mail server no longer has the file
    for attempt in range(1, att_mod.MAX_ATTEMPTS):
        home.file()
        (row,) = home.rows()
        assert (row.state, row.reason, row.attempts) == ('waiting', 'blob_not_found', attempt)
    home.file()
    (row,) = home.rows()
    assert (row.state, row.reason, row.source_ref) == ('failed', 'blob_not_found', '')


# ---------------------------------------------------------------------------------------------------- chat
def test_chat_photo_and_encrypted_file_are_filed(home, alice):
    key, iv = os.urandom(32), os.urandom(8) + b'\x00' * 8
    enc = Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor()
    cipher = enc.update(PDF) + enc.finalize()
    home.chat.media.update({'photo1': PNG, 'doc1': cipher})
    secret_file = {'url': 'mxc://chat.test/doc1', 'key': {'k': base64.urlsafe_b64encode(key).decode().rstrip('=')},
                   'iv': base64.b64encode(iv).decode().rstrip('='),
                   'hashes': {'sha256': base64.b64encode(hashlib.sha256(cipher).digest()).decode().rstrip('=')}}
    photo = message('$p', '@bob:chat.test', 'IMG_1.png')
    photo['content'] = {'msgtype': 'm.image', 'body': 'IMG_1.png', 'url': 'mxc://chat.test/photo1',
                        'info': {'mimetype': 'image/png', 'size': len(PNG)}}
    doc = message('$d', '@bob:chat.test', 'contract.pdf')
    doc['content'] = {'msgtype': 'm.file', 'body': 'contract.pdf', 'file': secret_file,
                      'info': {'mimetype': 'application/pdf', 'size': len(PDF)}}
    doc['flyp_encrypted'] = True
    home.chat.syncs.append({'next_batch': 's1', 'rooms': {'join': {'!dm:chat.test': joined_room(
        [member(ME_CHAT, 'Me'), member('@bob:chat.test', 'Bob')],
        [message('$0', ME_CHAT, 'Send me the photo and the contract'), photo, doc])}}})
    home.take_chat()
    home.file()
    home.docs.consume()
    home.file()
    rows = {r.name: r for r in home.rows()}
    assert rows['IMG_1.png'].state == 'filed' and rows['IMG_1.png'].target == 'nextcloud'
    assert rows['contract.pdf'].state == 'filed' and rows['contract.pdf'].target == 'paperless'
    assert rows['contract.pdf'].source_ref == ''  # the file's key is not kept once it is filed
    assert next(iter(home.docs.documents.values()))['checksum'] == hashlib.sha256(PDF).hexdigest()
    items = thread_items(alice, 'Bob')
    assert [i['preview'] for i in items if i['attachments']] == ['[image] IMG_1.png', '[file] contract.pdf']
    # The same events handed on again (a restart of the encryption worker): nothing new.
    home.chat.syncs.append({'next_batch': 's2', 'rooms': {'join': {'!dm:chat.test': joined_room([], [photo, doc])}}})
    home.take_chat()
    assert home.file() == 0 and len(home.rows()) == 2 and home.chat.media_gets == 2


def test_stored_name_is_stable():
    class I:
        source, source_id = 'jmap', 'e1'

    class A:
        part, name = '2', 'ticket.pdf'
    assert stored_name(I, A) == stored_name(I, A) and stored_name(I, A).startswith('ticket (')
    A.name = 'README'
    assert stored_name(I, A).startswith('README (') and stored_name(I, A).endswith(')')


def test_family_space_shares_its_folders_with_its_owners(tmp_path):
    secret = tmp_path / 's'
    secret.write_text('x')
    from flyp_api.utc.spaces import parse
    fam = parse({'spaces': [{'name': 'fam', 'kind': 'family', 'owners': ['ann', 'ben'],
                             'files': {'url': 'http://files.test', 'user': 'fam', 'secret_file': str(secret),
                                       'share_with': ['ann', 'ben']}}]})['fam']
    nc = FakeNextcloud('fam')
    http = httpx.AsyncClient(transport=httpx.MockTransport(nc.handle))

    async def go():
        cloud = att_mod.Nextcloud(http, fam.files.url, fam.files.public_url, fam.files.login())
        await cloud.ensure_folder('Photos/From messages')
        await cloud.share('Photos/From messages', fam.files.share_with)
        await cloud.share('Photos/From messages', fam.files.share_with)
        cloud.shared.clear()  # a restart: the existing shares are found, not made again
        await cloud.share('Photos/From messages', fam.files.share_with)
        await http.aclose()
    asyncio.run(go())
    assert nc.shares == [('/Photos/From messages', 'ann'), ('/Photos/From messages', 'ben')]


def test_paperless_task_in_both_shapes():
    assert att_mod.task_outcome({'status': 'SUCCESS', 'related_document': '4', 'result': 'ok'})[:2] == ('SUCCESS', '4')
    assert att_mod.task_outcome({'status': 'success', 'related_document_ids': [3],
                                 'result_data': {'document_id': 3}})[:2] == ('SUCCESS', '3')
    assert att_mod.task_outcome({'status': 'success', 'result_data': {'document_id': 5}})[:2] == ('SUCCESS', '5')
    assert att_mod.task_outcome({'status': 'started'})[:2] == ('STARTED', None)
    assert att_mod.task_outcome({'status': 'failure', 'result_data': {'error': 'duplicate'}})[0] == 'FAILURE'
