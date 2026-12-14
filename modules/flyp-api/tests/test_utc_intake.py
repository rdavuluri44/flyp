"""UTC with the encryption worker: the intake of decrypted chat, its guards, and replies and joins through the worker.

The worker itself (matrix-js-sdk with the Rust crypto) has its own tests in modules/utc-matrix-crypto; here a fake
worker records what the API asks of it.
"""
from __future__ import annotations

import asyncio
import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import ORIGIN, RP_ID, Api
from flyp_api.app import create_app
from flyp_api.models import Base
from flyp_api.settings import Config, Deployment
from flyp_api.utc.matrix import WorkerMatrix
from flyp_api.utc.routes import default_matrix
from flyp_api.utc.spaces import load
from softauthn import SoftPasskey
from utc_fakes import member

ME = '@alice:chat.test'
BOB = '@bob:chat.test'
FAMILY = '@family:chat.test'
SECRET = 'not-a-real-internal-secret'
WORKER = 'http://worker.test:8010'
ENCRYPTION = {'type': 'm.room.encryption', 'state_key': '', 'content': {'algorithm': 'm.megolm.v1.aes-sha2'}}


class FakeWorker:
    def __init__(self):
        self.calls: list[tuple[str, str, dict, str]] = []
        self.fail = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        _, _, _, space, what = request.url.path.split('/')
        body = json.loads(request.content)
        self.calls.append((space, what, body, request.headers.get('authorization', '')))
        if self.fail:
            return httpx.Response(503, json={'error': 'utc_crypto_not_ready'})
        if what == 'send':
            return httpx.Response(200, json={'event_id': f'$reply{len(self.calls)}'})
        return httpx.Response(200, json={})


def decrypted(event_id: str, sender: str, text: str, ts: int = 1_765_700_000_000) -> dict:
    """An event as the worker hands it after decrypting it: the clear type and content, marked as encrypted."""
    return {'type': 'm.room.message', 'event_id': event_id, 'sender': sender, 'origin_server_ts': ts,
            'content': {'msgtype': 'm.text', 'body': text}, 'flyp_encrypted': True}


def waiting(event_id: str, sender: str) -> dict:
    """An encrypted event whose room key has not arrived yet."""
    return {'type': 'm.room.encrypted', 'event_id': event_id, 'sender': sender, 'origin_server_ts': 1,
            'content': {}, 'flyp_encrypted': True}


@pytest.fixture
def world(tmp_path):
    token = tmp_path / 'matrix-token'
    token.write_text('not-a-real-token')
    secret = tmp_path / 'internal'
    secret.write_text(SECRET)
    spaces_file = tmp_path / 'spaces.json'
    spaces_file.write_text(json.dumps({'spaces': [
        {'name': 'home', 'kind': 'user', 'owners': ['alice'],
         'matrix': {'url': 'http://chat.test:8008', 'user_id': ME, 'token_file': str(token),
                    'worker_url': WORKER, 'store_key_file': str(tmp_path / 'key')}},
        {'name': 'family', 'kind': 'family', 'owners': ['alice', 'bob'],
         'matrix': {'url': 'http://chat.test:8008', 'user_id': FAMILY, 'token_file': str(token),
                    'worker_url': WORKER}},
        {'name': 'plain', 'owners': ['alice'],
         'matrix': {'url': 'http://chat.test:8008', 'user_id': '@plain:chat.test', 'token_file': str(token)}}]}))
    url = f'sqlite+aiosqlite:///{tmp_path / "utc.sqlite"}'
    config = Config(Deployment(rp_id=RP_ID, origin=ORIGIN, cookie_secure=False, database_url=url,
                               utc_spaces_file=str(spaces_file), utc_internal_secret_file=str(secret)))
    worker = FakeWorker()
    sources = {'matrix_for': lambda sp: WorkerMatrix(sp.name, sp.matrix.worker_url, SECRET,
                                                     httpx.AsyncClient(transport=httpx.MockTransport(worker.handle)))}
    app = create_app(config, server_secret=b'test', utc_sources=sources)

    async def init():
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(init())
    with TestClient(app) as client:
        api = Api(client)
        api.register('alice', SoftPasskey(RP_ID, ORIGIN))

        class World:
            pass
        w = World()
        w.api, w.client, w.worker, w.config, w.spaces_file = api, client, worker, config, spaces_file

        def hand(space: str, rooms: dict, secret: str = SECRET, headers: dict | None = None):
            return client.post(f'/internal/utc/{space}/chat', json={'rooms': rooms},
                               headers={'Authorization': 'Bearer ' + secret, **(headers or {})})
        w.hand = hand
        yield w


def thread_items(api, space: str, name: str) -> list[dict]:
    threads = api.get(f'/api/utc/{space}/threads/contacts').json()['threads'] + \
        api.get(f'/api/utc/{space}/requests').json()['requests']
    person = next(t['person'] for t in threads if t['person']['name'] == name)
    return api.get(f"/api/utc/{space}/people/{person['id']}/items").json()['items']


def test_intake_guards(world):
    rooms = {'join': {}}
    assert world.client.post('/internal/utc/home/chat', json={'rooms': rooms}).json() == {
        'error': 'utc_intake_refused'}
    assert world.hand('home', rooms, secret='wrong').status_code == 401
    # A request that came through the reverse proxy is refused even with the right secret.
    r = world.hand('home', rooms, headers={'X-Forwarded-For': '203.0.113.9'})
    assert r.status_code == 401 and r.json() == {'error': 'utc_intake_refused'}
    assert world.hand('nowhere', rooms).json() == {'error': 'utc_unknown_space'}
    assert world.hand('plain', rooms).json() == {'error': 'utc_unknown_space'}  # no worker for that space
    r = world.client.post('/internal/utc/home/chat', content=b'not json',
                          headers={'Authorization': 'Bearer ' + SECRET})
    assert r.status_code == 400 and r.json() == {'error': 'utc_intake_invalid'}
    assert world.hand('home', {'join': []}).json() == {'error': 'utc_intake_invalid'}
    assert world.hand('home', rooms).json() == {'count': 0, 'join': []}


def test_decrypted_message_lands_readable_and_a_late_key_upgrades_the_placeholder(world, caplog):
    caplog.set_level(logging.INFO)
    room = {'state': {'events': [member(ME, 'Alice'), member(BOB, 'Bob Example'), ENCRYPTION]},
            'timeline': {'events': [decrypted('$1', BOB, 'Secret plans for Friday'), waiting('$2', BOB)]}}
    r = world.hand('home', {'join': {'!sec:chat.test': room}})
    assert r.status_code == 200 and r.json()['count'] == 2
    items = {i['preview']: i for i in thread_items(world.api, 'home', 'Bob Example')}
    assert items['Secret plans for Friday']['kind'] == 'message'
    assert items['Secret plans for Friday']['channel'] == 'matrix'
    assert items['Encrypted message: its key has not reached this space yet']['kind'] == 'encrypted'
    # The key arrives: the worker hands the same event again, decrypted.
    world.hand('home', {'join': {'!sec:chat.test': {'timeline': {'events': [
        decrypted('$2', BOB, 'Bring the tickets')]}}}})
    previews = sorted(i['preview'] for i in thread_items(world.api, 'home', 'Bob Example'))
    assert previews == ['Bring the tickets', 'Secret plans for Friday']
    # Handing the same events again changes nothing (the worker re-sends after a restart).
    world.hand('home', {'join': {'!sec:chat.test': room}})
    assert len(thread_items(world.api, 'home', 'Bob Example')) == 2
    assert 'Secret plans' not in caplog.text and 'Bring the tickets' not in caplog.text


def test_invitations_and_accepting_join_through_the_worker(world):
    invite = {'invite_state': {'events': [member(ME, 'Alice', 'invite', sender=BOB), member(BOB, 'Bob Example'),
                                          ENCRYPTION]}}
    r = world.hand('home', {'invite': {'!inv:chat.test': invite}})
    assert r.json() == {'count': 1, 'join': []}  # unknown: waits in Requests
    req = next(x for x in world.api.get('/api/utc/home/requests').json()['requests']
               if x['person']['name'] == 'Bob Example')
    world.api.post(f"/api/utc/home/people/{req['person']['id']}/accept")
    assert world.worker.calls == [('home', 'join', {'room_id': '!inv:chat.test'}, 'Bearer ' + SECRET)]
    # Bob is known now: his next invitation is joined by the worker itself.
    r = world.hand('home', {'invite': {'!inv2:chat.test': {'invite_state': {'events': [
        member(ME, 'Alice', 'invite', sender=BOB)]}}}})
    assert r.json()['join'] == ['!inv2:chat.test']


def test_reply_in_an_encrypted_room_goes_through_the_worker(world):
    world.hand('home', {'join': {'!sec:chat.test': {
        'state': {'events': [member(ME, 'Alice'), member(BOB, 'Bob Example'), ENCRYPTION]},
        'timeline': {'events': [decrypted('$1', BOB, 'Lunch?')]}}}})
    item = thread_items(world.api, 'home', 'Bob Example')[0]
    r = world.api.post(f"/api/utc/home/items/{item['id']}/reply", {'text': 'Yes, at one'})
    assert r.status_code == 200, r.text
    assert r.json()['direction'] == 'out' and r.json()['preview'] == 'Yes, at one'
    space, what, body, auth = world.worker.calls[-1]
    assert (space, what, auth) == ('home', 'send', 'Bearer ' + SECRET)
    assert body == {'room_id': '!sec:chat.test', 'text': 'Yes, at one', 'reply_to': '$1'}
    # The worker's echo of the reply (from its sync) is the same item, not a second one.
    world.hand('home', {'join': {'!sec:chat.test': {'timeline': {'events': [
        decrypted(r.json()['source_id'] if 'source_id' in r.json() else '$reply1', ME, 'Yes, at one')]}}}})
    outs = [i for i in thread_items(world.api, 'home', 'Bob Example') if i['direction'] == 'out']
    assert len(outs) == 1
    # The worker down: nothing is shown as sent.
    world.worker.fail = True
    r = world.api.post(f"/api/utc/home/items/{item['id']}/reply", {'text': 'Still there?'})
    assert r.status_code == 502 and r.json() == {'error': 'utc_source_unavailable'}


def test_family_space_owners_are_known(world):
    r = world.hand('family', {'invite': {'!fam:chat.test': {'invite_state': {'events': [
        member(FAMILY, 'Family', 'invite', sender=BOB), member(BOB, 'Bob Example')]}}}})
    assert r.json()['join'] == ['!fam:chat.test']  # an owner's invitation is joined at once
    r = world.hand('family', {'invite': {'!x:chat.test': {'invite_state': {'events': [
        member(FAMILY, 'Family', 'invite', sender='@stranger:chat.test')]}}}})
    assert r.json()['join'] == []  # anyone else waits in Requests


def test_default_matrix_uses_the_worker_when_the_space_has_one(world):
    spaces = load(str(world.spaces_file))
    home = default_matrix(spaces['home'], world.config)
    assert isinstance(home, WorkerMatrix) and home.headers['Authorization'] == 'Bearer ' + SECRET
    assert not isinstance(default_matrix(spaces['plain'], world.config), WorkerMatrix)
    asyncio.run(home.close())
