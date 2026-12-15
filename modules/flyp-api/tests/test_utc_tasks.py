"""UTC tasks from messages: a mail or chat item becomes a task in the space's Vikunja ("From messages"), once, with a
short excerpt and a link back; the thread shows the task's title, due date and done state as Vikunja has them."""
from __future__ import annotations

import asyncio
import datetime as dt
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import create_async_engine

from conftest import ORIGIN, RP_ID, Api
from flyp_api.app import create_app
from flyp_api.models import Base, UtcItem, UtcItemTask
from flyp_api.settings import Config, Deployment
from flyp_api.utc import tasks as task_rules
from flyp_api.utc.jmap import Jmap
from flyp_api.utc.matrix import Matrix
from flyp_api.utc.spaces import load
from flyp_api.utc.tasks import Vikunja
from flyp_api.utc.worker import chat_once, mail_once
from softauthn import SoftPasskey
from test_utc import _foreign_keys  # noqa: F401 - SQLite checks foreign keys in these tests too
from utc_fakes import ME, FakeMailServer, FakeMatrix, FakeVikunja, joined_room, member, message

ME_CHAT = '@me:chat.test'
BOB_CHAT = '@bob:chat.test'


@pytest.fixture
def home(tmp_path):
    task_rules.forget_caches()
    for name, value in (('mail', 'not-a-real-secret'), ('matrix', 'not-a-real-token'), ('tasks', FakeVikunja.TOKEN)):
        (tmp_path / name).write_text(value)
    spaces_file = tmp_path / 'spaces.json'
    spaces_file.write_text(json.dumps({'spaces': [
        {'name': 'home', 'kind': 'family', 'owners': ['alice', 'bob'],
         'mail': {'url': 'http://mail.test:8080', 'account': ME, 'addresses': [ME], 'login_as': 'admin',
                  'secret_file': str(tmp_path / 'mail')},
         'matrix': {'url': 'http://chat.test:8008', 'user_id': ME_CHAT, 'token_file': str(tmp_path / 'matrix')},
         'tasks': {'url': 'http://tasks.test:3456', 'public_url': 'https://tasks.example.test', 'user': 'flyp-utc',
                   'secret_file': str(tmp_path / 'tasks')}},
        {'name': 'plain', 'owners': ['alice'],
         'mail': {'url': 'http://mail.test:8080', 'account': ME, 'secret_file': str(tmp_path / 'mail')}}]}))
    url = f'sqlite+aiosqlite:///{tmp_path / "t.sqlite"}'
    config = Config(Deployment(rp_id=RP_ID, origin=ORIGIN, cookie_secure=False, database_url=url,
                               utc_spaces_file=str(spaces_file)))
    mail, chat, vikunja = FakeMailServer(), FakeMatrix(ME_CHAT), FakeVikunja()
    sources = {'jmap_for': lambda sp: Jmap(sp.mail.url, sp.mail.login(), httpx.AsyncClient(transport=mail.transport())),
               'vikunja_for': lambda sp: Vikunja.for_space(sp, httpx.AsyncClient(transport=vikunja.transport()))}
    app = create_app(config, server_secret=b'test', utc_sources=sources)

    async def init():
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(init())

    class Home:
        pass
    h = Home()
    h.app, h.config, h.mail, h.chat, h.vikunja, h.url = app, config, mail, chat, vikunja, url
    h.space = load(str(spaces_file))['home']

    def run(factory):
        async def go():
            from sqlalchemy.ext.asyncio import async_sessionmaker
            engine = create_async_engine(url)
            http = httpx.AsyncClient(transport=httpx.MockTransport(
                lambda r: {'mail.test': mail, 'chat.test': chat}[r.url.host].handle(r)))
            try:
                return await factory(async_sessionmaker(engine, expire_on_commit=False), http)
            finally:
                await http.aclose()
                await engine.dispose()
        return asyncio.run(go())
    h.take_mail = lambda: run(lambda f, http: mail_once(f, config, h.space, Jmap(h.space.mail.url,
                                                                                 h.space.mail.login(), http)))
    h.take_chat = lambda: run(lambda f, http: chat_once(f, config, h.space, Matrix(h.space.matrix.url, 'x', http),
                                                        ME_CHAT, wait_seconds=0))

    def sql(statement):
        async def go():
            engine = create_async_engine(url)
            async with engine.begin() as conn:
                await conn.execute(statement)
            await engine.dispose()
        asyncio.run(go())
    h.sql = sql
    return h


@pytest.fixture
def alice(home):
    with TestClient(home.app) as client:
        api = Api(client)
        api.register('alice', SoftPasskey(RP_ID, ORIGIN))
        yield api


def thread(api, name):
    threads = api.get('/api/utc/home/threads/contacts').json()['threads']
    person = next(t['person'] for t in threads if t['person']['name'] == name)
    return api.get(f"/api/utc/home/people/{person['id']}/items").json()['items']


def mail_item(home, api):
    home.mail.contacts = ['friend@example.test']
    home.mail.deliver('friend@example.test', 'Friend', 'Book the hall', 'Please book the hall for Sunday.\n'
                      + 'It needs forty chairs. ' * 40)
    home.take_mail()
    return thread(api, 'Friend')[0]


# ---------------------------------------------------------------------------------------------------- rules
def test_titles_dues_and_description():
    item = UtcItem(channel='matrix', kind='message', direction='in', body='Buy milk\nand bread', preview='Buy milk',
                   title='', sender_name='Bob', sent_at=dt.datetime(2026, 12, 16, 9, 30, tzinfo=dt.timezone.utc))
    assert task_rules.default_title(item) == 'Buy milk'
    mail = UtcItem(channel='mail', kind='message', direction='in', title='Invoice 42', body='', preview='Pay it',
                   sender_name='Shop', sent_at=item.sent_at)
    assert task_rules.default_title(mail) == 'Invoice 42'
    assert task_rules.default_title(UtcItem(channel='matrix', kind='message', direction='in', body='', preview='',
                                            title='', sender_name='Bob')) == 'Message from Bob'
    assert len(task_rules.default_title(UtcItem(channel='mail', kind='message', title='x' * 400))) == 250
    long_chat = UtcItem(channel='matrix', kind='message', direction='in', body='word ' * 100, title='')
    assert len(task_rules.default_title(long_chat)) <= task_rules.CHAT_TITLE_CHARS
    assert task_rules.clean_title('  two\nlines ') == 'two lines'
    assert task_rules.clean_title(' ') is None and task_rules.clean_title('x' * 251) is None
    assert task_rules.parse_due('2026-12-20') == dt.datetime(2026, 12, 20, 12, tzinfo=dt.timezone.utc)
    assert task_rules.parse_due('2026-12-20T18:00:00+05:30') == dt.datetime(2026, 12, 20, 12, 30,
                                                                            tzinfo=dt.timezone.utc)
    assert task_rules.parse_due(None) is None and task_rules.parse_due(' ') is None
    for bad in ('tomorrow', '2026-13-01', '2026-12-20T18:00', '1999-12-31', '2101-01-01'):
        with pytest.raises(ValueError):
            task_rules.parse_due(bad)
    link = task_rules.link_back('https://app.example.test/', 'home', 'abc')
    assert link == 'https://app.example.test/?utc=home&item=abc'
    text = task_rules.description(item, link, 5, 'Bob <script>')
    assert '<blockquote><p>Buy…</p></blockquote>' in text and 'Bob &lt;script&gt;' in text
    assert 'chat message' in text and '16 Dec 2026 09:30 UTC' in text
    assert 'href="https://app.example.test/?utc=home&amp;item=abc"' in text
    assert '<blockquote>' not in task_rules.description(item, link, 0, 'Bob')


# ---------------------------------------------------------------------------------------------------- the API
def test_task_from_mail_once_with_excerpt_and_link_back(home, alice):
    it = mail_item(home, alice)
    r = alice.post(f"/api/utc/home/items/{it['id']}/task", {})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out['created'] and out['task']['title'] == 'Book the hall' and not out['task']['done']
    assert out['task']['link'] == f"https://tasks.example.test/tasks/{out['task']['id']}"
    made = home.vikunja.tasks[out['task']['id']]
    project = home.vikunja.projects[made['project_id']]
    assert project['title'] == 'From messages' and project['owner']['username'] == 'flyp-utc'
    assert f"{ORIGIN}/?utc=home&amp;item={it['id']}" in made['description']
    quoted = made['description'].split('<blockquote><p>')[1].split('</p>')[0]
    assert len(quoted) <= home.config.utc_task_excerpt_chars
    # The same item again: the same task, nothing new in Vikunja.
    again = alice.post(f"/api/utc/home/items/{it['id']}/task", {'title': 'Other'}).json()
    assert not again['created'] and again['task']['id'] == out['task']['id'] and len(home.vikunja.tasks) == 1
    # Unless another one is asked for.
    other = alice.post(f"/api/utc/home/items/{it['id']}/task", {'title': 'Pay the deposit', 'again': True}).json()
    assert other['created'] and other['task']['id'] != out['task']['id'] and len(home.vikunja.tasks) == 2
    shown = thread(alice, 'Friend')[0]['tasks']
    assert [t['title'] for t in shown] == ['Book the hall', 'Pay the deposit']
    # One project only, made once.
    assert sum(1 for p in home.vikunja.projects.values() if p['title'] == 'From messages') == 1


def test_task_from_chat_with_title_and_due_and_done_state(home, alice):
    home.chat.syncs.append({'next_batch': 's1', 'rooms': {'join': {'!dm:chat.test': joined_room(
        [member(ME_CHAT, 'Me'), member(BOB_CHAT, 'Bob Example')],
        [message('$1', BOB_CHAT, 'Pick up the cake\nat six'), message('$2', ME_CHAT, 'ok')])}}})
    home.take_chat()
    it = next(i for i in thread(alice, 'Bob Example') if i['direction'] == 'in')
    r = alice.post(f"/api/utc/home/items/{it['id']}/task", {'due': '2026-12-24'}).json()
    assert r['task']['title'] == 'Pick up the cake at six' and r['task']['due'].startswith('2026-12-24T12:00')
    assert home.vikunja.tasks[r['task']['id']]['due_date'] == '2026-12-24T12:00:00Z'
    # Marked done in Vikunja: the thread shows it once the cached state is older than utc_task_cache_seconds.
    home.vikunja.tasks[r['task']['id']]['done'] = True
    assert not next(i for i in thread(alice, 'Bob Example') if i['id'] == it['id'])['tasks'][0]['done']
    home.sql(update(UtcItemTask).values(checked_at=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)))
    shown = next(i for i in thread(alice, 'Bob Example') if i['id'] == it['id'])['tasks'][0]
    assert shown['done'] and shown['title'] == 'Pick up the cake at six'
    assert alice.get(f"/api/utc/home/items/{it['id']}").json()['tasks'][0]['done']


def test_deleted_task_is_shown_gone_and_a_new_one_can_be_made(home, alice):
    it = mail_item(home, alice)
    first = alice.post(f"/api/utc/home/items/{it['id']}/task", {}).json()['task']
    del home.vikunja.tasks[first['id']]
    home.sql(update(UtcItemTask).values(checked_at=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)))
    assert thread(alice, 'Friend')[0]['tasks'][0]['gone']
    second = alice.post(f"/api/utc/home/items/{it['id']}/task", {}).json()
    assert second['created'] and second['task']['id'] != first['id']


def test_project_is_shared_with_owners_once_they_have_an_account(home, alice):
    it = mail_item(home, alice)
    alice.post(f"/api/utc/home/items/{it['id']}/task", {})
    project = next(p for p in home.vikunja.projects.values() if p['title'] == 'From messages')
    assert home.vikunja.shares.get(project['id'], []) == []  # nobody has signed in to Vikunja yet
    home.vikunja.users['Alice'] = 7  # alice signs in for the first time (username in Vikunja's own case)
    alice.post(f"/api/utc/home/items/{it['id']}/task", {'again': True})
    assert home.vikunja.shares[project['id']] == ['Alice']
    home.vikunja.users['bob'] = 8
    alice.post(f"/api/utc/home/items/{it['id']}/task", {'again': True})
    alice.post(f"/api/utc/home/items/{it['id']}/task", {'again': True})
    assert home.vikunja.shares[project['id']] == ['Alice', 'bob']  # each once


def test_project_made_again_when_deleted_in_vikunja(home, alice):
    it = mail_item(home, alice)
    alice.post(f"/api/utc/home/items/{it['id']}/task", {})
    pid = next(p['id'] for p in home.vikunja.projects.values() if p['title'] == 'From messages')
    del home.vikunja.projects[pid]
    r = alice.post(f"/api/utc/home/items/{it['id']}/task", {'again': True})
    assert r.status_code == 200 and sum(p['title'] == 'From messages' for p in home.vikunja.projects.values()) == 1


def test_refusals(home, alice):
    it = mail_item(home, alice)
    path = f"/api/utc/home/items/{it['id']}/task"
    for body, code in (({'title': ' '}, 'utc_task_title_invalid'), ({'title': 'x' * 251}, 'utc_task_title_invalid'),
                       ({'due': 'friday'}, 'utc_task_due_invalid'), ({'due': '1990-01-01'}, 'utc_task_due_invalid')):
        r = alice.post(path, body)
        assert (r.status_code, r.json()['error']) == (400, code), body
    r = alice.post('/api/utc/home/items/00000000-0000-0000-0000-000000000000/task', {})
    assert (r.status_code, r.json()['error']) == (404, 'utc_not_found')
    r = alice.post(f"/api/utc/plain/items/{it['id']}/task", {})
    assert (r.status_code, r.json()['error']) == (409, 'utc_tasks_unavailable')
    home.vikunja.down = True
    r = alice.post(path, {})
    assert (r.status_code, r.json()['error']) == (502, 'utc_tasks_unreachable')
    assert home.vikunja.tasks == {}
    # The thread still opens when Vikunja is down; the last known state is shown.
    home.vikunja.down = False
    made = alice.post(path, {}).json()['task']
    home.vikunja.down = True
    home.sql(update(UtcItemTask).values(checked_at=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)))
    assert thread(alice, 'Friend')[0]['tasks'][0]['id'] == made['id']


def test_invitations_cannot_become_tasks(home, alice):
    home.chat.syncs.append({'next_batch': 's1', 'rooms': {'invite': {'!inv:chat.test': {'invite_state': {'events': [
        member(ME_CHAT, 'Me', 'invite', sender='@eve:chat.test'), member('@eve:chat.test', 'Eve')]}}}}})
    home.take_chat()
    req = next(r for r in alice.get('/api/utc/home/requests').json()['requests'] if r['person']['name'] == 'Eve')
    r = alice.post(f"/api/utc/home/items/{req['last']['id']}/task", {})
    assert (r.status_code, r.json()['error']) == (409, 'utc_task_not_possible')


def test_token_refused_is_unreachable(home, alice, tmp_path):
    it = mail_item(home, alice)
    (tmp_path / 'tasks').write_text('tk_wrong')
    r = alice.post(f"/api/utc/home/items/{it['id']}/task", {})
    assert (r.status_code, r.json()['error']) == (502, 'utc_tasks_unreachable')
