"""UTC: the index, the screener, taking in mail and chat, the contact card, subjects and reply routing."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from conftest import ORIGIN, RP_ID, Api
from flyp_api.app import create_app
from flyp_api.models import Base
from flyp_api.settings import Config, Deployment
from flyp_api.utc import index
from flyp_api.utc.jmap import Jmap
from flyp_api.utc.matrix import Matrix
from flyp_api.utc.spaces import load
from flyp_api.utc.worker import chat_once, mail_once
from softauthn import SoftPasskey
from utc_fakes import ME, FakeMailServer, FakeMatrix, joined_room, member, message



@event.listens_for(Engine, 'connect')
def _foreign_keys(dbapi_connection, _record):
    # SQLite checks foreign keys only when asked; PostgreSQL always does, so the tests must too.
    if 'sqlite' in type(dbapi_connection).__module__:
        cursor = dbapi_connection.cursor()
        cursor.execute('PRAGMA foreign_keys=ON')
        cursor.close()


ME_CHAT = '@me:chat.test'
BOB_CHAT = '@bob:chat.test'
WA_CAROL = '@wa_home_919800000001:chat.test'
WA_BOT = '@wa_home_bot:chat.test'


@pytest.fixture
def world(tmp_path):
    secret = tmp_path / 'mail-secret'
    secret.write_text('not-a-real-secret')
    token = tmp_path / 'matrix-token'
    token.write_text('not-a-real-token')
    spaces_file = tmp_path / 'spaces.json'
    spaces_file.write_text(json.dumps({'spaces': [
        {'name': 'home', 'kind': 'user', 'owners': ['alice'],
         'mail': {'url': 'http://mail.test:8080', 'account': ME, 'addresses': [ME], 'login_as': 'admin',
                  'secret_file': str(secret)},
         'matrix': {'url': 'http://chat.test:8008', 'user_id': ME_CHAT, 'token_file': str(token)}},
        {'name': 'other', 'owners': ['mallory'],
         'mail': {'url': 'http://mail2.test:8080', 'account': 'm@example.test', 'secret_file': str(secret)}}]}))
    url = f'sqlite+aiosqlite:///{tmp_path / "utc.sqlite"}'
    config = Config(Deployment(rp_id=RP_ID, origin=ORIGIN, cookie_secure=False, database_url=url,
                               utc_spaces_file=str(spaces_file)))
    mail, chat = FakeMailServer(), FakeMatrix(ME_CHAT)
    sources = {'jmap_for': lambda sp: Jmap(sp.mail.url, sp.mail.login(), httpx.AsyncClient(transport=mail.transport())),
               'matrix_for': lambda sp: Matrix(sp.matrix.url, sp.matrix.token(),
                                                httpx.AsyncClient(transport=chat.transport()))}
    app = create_app(config, server_secret=b'test', utc_sources=sources)

    async def init():
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(init())

    class World:
        pass
    w = World()
    w.app, w.config, w.mail, w.chat, w.url = app, config, mail, chat, url
    w.space = load(str(spaces_file))['home']

    def take_mail():
        async def run():
            engine = create_async_engine(url)
            jmap = Jmap(w.space.mail.url, w.space.mail.login(), httpx.AsyncClient(transport=mail.transport()))
            try:
                return await mail_once(async_sessionmaker(engine, expire_on_commit=False), config, w.space, jmap)
            finally:
                await jmap.close()
                await engine.dispose()
        return asyncio.run(run())

    def take_chat():
        async def run():
            engine = create_async_engine(url)
            matrix = Matrix(w.space.matrix.url, 'x', httpx.AsyncClient(transport=chat.transport()))
            try:
                return await chat_once(async_sessionmaker(engine, expire_on_commit=False), config, w.space, matrix,
                                       ME_CHAT, wait_seconds=0)
            finally:
                await matrix.close()
                await engine.dispose()
        return asyncio.run(run())
    w.take_mail, w.take_chat = take_mail, take_chat
    return w


@pytest.fixture
def alice(world):
    with TestClient(world.app) as client:
        api = Api(client)
        api.register('alice', SoftPasskey(RP_ID, ORIGIN))
        yield api


def by_person(api, name):
    threads = api.get('/api/utc/home/threads/contacts').json()['threads']
    return next(t for t in threads if t['person']['name'] == name)


def request_of(api, name):
    return next(r for r in api.get('/api/utc/home/requests').json()['requests'] if r['person']['name'] == name)


# ---------------------------------------------------------------------------------------------------- unit rules
def test_matrix_sender_channels():
    assert index.matrix_sender(BOB_CHAT) == ('matrix', 'matrix', BOB_CHAT)
    assert index.matrix_sender(WA_CAROL) == ('whatsapp', 'whatsapp', '919800000001')
    assert index.matrix_sender('@tg_home_12345:chat.test') == ('telegram', 'telegram', '12345')
    assert index.matrix_sender(WA_BOT) is None


def test_screener_folders():
    assert index.folder_for('known', False) == 'inbox'
    assert index.folder_for('request', False) == 'requests'
    assert index.folder_for('known', True) == 'junk'
    assert index.folder_for('blocked', False) == 'blocked'
    assert index.folder_for('blocked', True) == 'blocked'


def test_space_login_uses_the_administrator_acting_as_the_mailbox(world):
    assert world.space.mail.login() == (ME + '%admin', 'not-a-real-secret')


# ---------------------------------------------------------------------------------------------------- mail
def test_mail_screener_first_import(world, alice):
    world.mail.contacts = ['friend@example.test']
    world.mail.deliver('friend@example.test', 'Friend', 'Dinner', 'See you at eight')
    world.mail.deliver('stranger@example.test', 'Stranger', 'Hello', 'Buy this')
    world.mail.deliver('spam@example.test', 'Spam', 'Win', 'Prize', box='mb-junk')
    world.mail.emails[world.mail.deliver(ME, '', 'Draft', 'unfinished', box='mb-drafts')]['keywords'] = {
        '$draft': True}
    world.mail.deliver(ME, 'Me', 'Quote', 'Please send a quote', box='mb-sent', to='shop@example.test')
    assert world.take_mail() == 4
    assert by_person(alice, 'Friend')['last']['preview'] == 'See you at eight'
    assert request_of(alice, 'Stranger')['count'] == 1
    junk = alice.get('/api/utc/home/junk').json()['items']
    assert [i['title'] for i in junk] == ['Win']
    # Writing first makes the other side known: the shop's thread exists, not a request.
    assert by_person(alice, 'shop@example.test')['last']['direction'] == 'out'


def test_mail_changes_and_unknown_sender_waits(world, alice):
    world.take_mail()
    first = world.mail.deliver('new@example.test', 'New Person', 'Question', 'Are you there?')
    assert world.take_mail() == 1
    req = request_of(alice, 'New Person')
    assert alice.get('/api/utc/home/threads/contacts').json()['threads'] == []
    r = alice.post(f"/api/utc/home/people/{req['person']['id']}/accept")
    assert r.status_code == 200 and r.json()['state'] == 'known'
    assert by_person(alice, 'New Person')['count'] == 1
    world.mail.deliver('new@example.test', 'New Person', 'Re: Question', 'Answer')
    world.take_mail()
    assert by_person(alice, 'New Person')['count'] == 2
    world.mail.destroy(first)
    world.take_mail()
    assert by_person(alice, 'New Person')['count'] == 1


# ---------------------------------------------------------------------------------------------------- chat
def test_chat_rooms_bridges_encryption_and_invites(world, alice):
    world.chat.syncs.append({'next_batch': 's1', 'rooms': {
        'join': {
            '!dm:chat.test': joined_room([member(ME_CHAT, 'Me'), member(BOB_CHAT, 'Bob Example')],
                                         [message('$1', BOB_CHAT, 'Hi from Matrix'),
                                          message('$2', ME_CHAT, 'Hi Bob')]),
            '!wa:chat.test': joined_room([member(ME_CHAT, 'Me'), member(WA_CAROL, 'Carol'), member(WA_BOT, 'bot')],
                                         [message('$3', WA_CAROL, 'Hello from WhatsApp'),
                                          message('$4', WA_BOT, 'Bridge status')]),
            '!sec:chat.test': joined_room([member(ME_CHAT, 'Me'), member('@dan:chat.test', 'Dan'),
                                           {'type': 'm.room.encryption', 'state_key': '', 'content': {}}],
                                          [{'type': 'm.room.encrypted', 'event_id': '$5', 'sender': '@dan:chat.test',
                                            'origin_server_ts': 1, 'content': {}}])},
        'invite': {'!inv:chat.test': {'invite_state': {'events': [
            member(ME_CHAT, 'Me', 'invite', sender='@eve:chat.test'), member('@eve:chat.test', 'Eve')]}}}}})
    assert world.take_chat() == 5
    # The space's owner answered Bob in their room, so Bob is known: his thread, not Requests.
    bob = by_person(alice, 'Bob Example')
    assert bob['channels'] == ['matrix'] and bob['count'] == 2
    carol = request_of(alice, 'Carol')
    assert carol['channels'] == ['whatsapp'] and carol['last']['identity']['kind'] == 'whatsapp'
    dan = request_of(alice, 'Dan')
    assert dan['last']['kind'] == 'encrypted'
    eve = request_of(alice, 'Eve')
    assert eve['last']['kind'] == 'invite'
    # Accepting Eve joins her room.
    alice.post(f"/api/utc/home/people/{eve['person']['id']}/accept")
    assert len(world.chat.joined) == 1
    # An invitation from a known person is joined by the worker itself.
    world.chat.syncs.append({'next_batch': 's2', 'rooms': {'invite': {'!inv2:chat.test': {'invite_state': {
        'events': [member(ME_CHAT, 'Me', 'invite', sender=BOB_CHAT)]}}}}})
    world.take_chat()
    assert len(world.chat.joined) == 2


# ---------------------------------------------------------------------------------------------------- the card, subjects, replies
def _bob_on_two_channels(world, alice):
    world.mail.deliver('bob@example.test', 'Bob Example', 'Trip', 'Train tickets attached?')
    world.mail.deliver('ann@example.test', 'Ann', 'Trip', 'I booked the hotel')
    world.take_mail()
    world.chat.syncs.append({'next_batch': 's1', 'rooms': {'join': {
        '!dm:chat.test': joined_room([member(ME_CHAT, 'Me'), member(BOB_CHAT, 'Bob Example')],
                                     [message('$1', BOB_CHAT, 'Did you get my mail?')]),
        '!wa:chat.test': joined_room([member(ME_CHAT, 'Me'), member(WA_CAROL, 'Carol')],
                                     [message('$3', WA_CAROL, 'Pick-up at 6')])}}})
    world.take_chat()


def test_contact_card_suggests_and_links_identities(world, alice):
    _bob_on_two_channels(world, alice)
    mail_bob = request_of(alice, 'Bob Example')
    card = alice.get(f"/api/utc/home/people/{mail_bob['person']['id']}").json()
    assert len(card['suggestions']) == 1
    other = card['suggestions'][0]['id']
    card = alice.post(f"/api/utc/home/people/{mail_bob['person']['id']}/link", {'person_id': other}).json()
    assert sorted(i['kind'] for i in card['identities']) == ['email', 'matrix']
    alice.post(f"/api/utc/home/people/{card['id']}/accept")
    thread = by_person(alice, 'Bob Example')
    assert thread['count'] == 2 and thread['channels'] == ['mail', 'matrix']
    items = alice.get(f"/api/utc/home/people/{card['id']}/items").json()['items']
    assert [i['channel'] for i in items] == ['mail', 'matrix'] or [i['channel'] for i in items] == ['matrix', 'mail']
    # A phone number added by hand is normalised.
    card = alice.post(f"/api/utc/home/people/{card['id']}/identities", {'kind': 'phone', 'value': '+91 98000 00002'}
                      ).json()
    assert any(i['kind'] == 'phone' and i['value'] == '+919800000002' for i in card['identities'])
    assert alice.post(f"/api/utc/home/people/{card['id']}/identities", {'kind': 'email', 'value': 'nope'}
                      ).json() == {'error': 'utc_identity_invalid'}


def test_subject_collects_two_people_and_two_channels(world, alice):
    _bob_on_two_channels(world, alice)
    ann = request_of(alice, 'Ann')
    r = alice.post(f"/api/utc/home/people/{ann['person']['id']}/file", {'name': 'Trip'})
    assert r.status_code == 200
    carol = request_of(alice, 'Carol')
    alice.post(f"/api/utc/home/people/{carol['person']['id']}/accept")
    alice.post(f"/api/utc/home/items/{carol['last']['id']}/subjects", {'name': 'Trip'})
    alice.post(f"/api/utc/home/items/{carol['last']['id']}/tags", {'tag': 'Urgent'})
    subjects = alice.get('/api/utc/home/threads/subjects').json()['threads']
    trip = next(t for t in subjects if t['subject']['name'] == 'Trip')
    assert trip['count'] == 2 and trip['people'] == 2 and trip['channels'] == ['mail', 'whatsapp']
    items = alice.get(f"/api/utc/home/subjects/{trip['subject']['id']}/items").json()['items']
    assert {i['sender_name'] for i in items} == {'Ann', 'Carol'}
    assert next(i for i in items if i['channel'] == 'whatsapp')['tags'] == ['urgent']


def test_replies_go_back_the_way_they_came(world, alice):
    _bob_on_two_channels(world, alice)
    mail_item = request_of(alice, 'Ann')['last']
    r = alice.post(f"/api/utc/home/items/{mail_item['id']}/reply", {'text': 'Thanks!'})
    assert r.status_code == 200, r.text
    assert r.json()['channel'] == 'mail' and r.json()['direction'] == 'out'
    sent = world.mail.sent[-1]
    assert sent['to'] == [{'email': 'ann@example.test'}] and sent['subject'] == 'Re: Trip'
    assert sent['inReplyTo'] == [world.mail.emails[[k for k, e in world.mail.emails.items()
                                                    if e['from'][0]['email'] == 'ann@example.test'][0]]
                                 ['messageId'][0]]
    assert world.chat.sent == []
    wa_item = request_of(alice, 'Carol')['last']
    r = alice.post(f"/api/utc/home/items/{wa_item['id']}/reply", {'text': 'On my way'})
    assert r.status_code == 200 and r.json()['channel'] == 'whatsapp'
    room, content = world.chat.sent[-1]
    assert 'wa' in room and content['body'] == 'On my way'
    assert content['m.relates_to']['m.in_reply_to']['event_id'] == '$3'
    assert len(world.mail.sent) == 1
    # Replying made both people known.
    assert by_person(alice, 'Carol')['count'] == 2


def test_blocking_blocks_every_linked_identity(world, alice):
    _bob_on_two_channels(world, alice)
    mail_bob = request_of(alice, 'Bob Example')
    card = alice.get(f"/api/utc/home/people/{mail_bob['person']['id']}").json()
    alice.post(f"/api/utc/home/people/{card['id']}/link", {'person_id': card['suggestions'][0]['id']})
    alice.post(f"/api/utc/home/people/{card['id']}/block")
    world.chat.syncs.append({'next_batch': 's2', 'rooms': {'join': {'!dm:chat.test': joined_room(
        [], [message('$9', BOB_CHAT, 'Again')])}}})
    world.take_chat()
    world.mail.deliver('bob@example.test', 'Bob Example', 'Again', 'Hello?')
    world.take_mail()
    names = [r['person']['name'] for r in alice.get('/api/utc/home/requests').json()['requests']]
    assert 'Bob Example' not in names
    assert all(t['person']['name'] != 'Bob Example'
               for t in alice.get('/api/utc/home/threads/contacts').json()['threads'])
    counts = alice.get('/api/utc/home/counts').json()
    assert counts['blocked'] == 4
    item = alice.get(f"/api/utc/home/people/{card['id']}/items").json()['items'][0]
    assert alice.post(f"/api/utc/home/items/{item['id']}/reply", {'text': 'x'}).json() == {
        'error': 'utc_person_blocked'}


def test_not_junk_accepts_the_sender(world, alice):
    world.mail.deliver('shop@example.test', 'Shop', 'Order', 'Your order', box='mb-junk')
    world.take_mail()
    item = alice.get('/api/utc/home/junk').json()['items'][0]
    out = alice.post(f"/api/utc/home/items/{item['id']}/not-junk").json()
    assert out['folder'] == 'inbox' and out['person']['state'] == 'known'


def test_refusals_and_space_access(world, alice):
    assert alice.get('/api/utc/spaces').json()['spaces'] == [
        {'name': 'home', 'kind': 'user', 'channels': {'mail': True, 'chat': True}, 'tasks': False,
         'suggestions': True}]
    assert alice.get('/api/utc/other/threads/contacts').json() == {'error': 'utc_unknown_space'}
    world.mail.deliver('ann@example.test', 'Ann', 'Hi', 'Hi')
    world.take_mail()
    item = request_of(alice, 'Ann')['last']
    assert alice.post(f"/api/utc/home/items/{item['id']}/reply", {'text': '   '}).json() == {
        'error': 'utc_reply_empty'}
    assert alice.post(f"/api/utc/home/items/{item['id']}/reply", {'text': 'x' * 10001}).json() == {
        'error': 'utc_reply_too_long'}
    assert alice.post('/api/utc/home/subjects', {'name': '  '}).json() == {'error': 'utc_name_invalid'}
    assert alice.get('/api/utc/home/people/00000000-0000-0000-0000-000000000000').json() == {
        'error': 'utc_not_found'}


def test_reply_to_an_invitation_is_refused(world, alice):
    world.chat.syncs.append({'next_batch': 's1', 'rooms': {'invite': {'!inv:chat.test': {'invite_state': {
        'events': [member(ME_CHAT, 'Me', 'invite', sender='@eve:chat.test')]}}}}})
    world.take_chat()
    item = request_of(alice, '@eve:chat.test')['last']
    assert alice.post(f"/api/utc/home/items/{item['id']}/reply", {'text': 'hi'}).json() == {
        'error': 'utc_reply_not_possible'}


def test_reply_source_down_is_reported(world, alice):
    world.mail.deliver('ann@example.test', 'Ann', 'Hi', 'Hi')
    world.take_mail()
    item = request_of(alice, 'Ann')['last']
    world.mail.method = lambda method, args: ('error', {'type': 'serverFail'})
    r = alice.post(f"/api/utc/home/items/{item['id']}/reply", {'text': 'hello'})
    assert r.status_code == 502 and r.json() == {'error': 'utc_source_unavailable'}


def test_junk_is_emptied_after_its_days(world, alice):
    world.mail.deliver('spam@example.test', 'Spam', 'Win', 'Prize', box='mb-junk')
    world.take_mail()

    async def age():
        engine = create_async_engine(world.url)
        async with async_sessionmaker(engine)() as s:
            from sqlalchemy import update
            from flyp_api.models import UtcItem
            import datetime as dt
            await s.execute(update(UtcItem).values(created_at=dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc)))
            await s.commit()
        await engine.dispose()
    asyncio.run(age())
    world.take_mail()
    assert alice.get('/api/utc/home/junk').json()['items'] == []


def test_not_signed_in_is_refused(world):
    with TestClient(world.app) as client:
        assert client.get('/api/utc/spaces').json() == {'error': 'not_signed_in'}
