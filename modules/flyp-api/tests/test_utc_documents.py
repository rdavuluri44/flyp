"""UTC documents: what the space keeps in its Paperless (scanned paper mail, uploads) comes into the threads, by
correspondent, into subjects by tag, searchable, with task suggestions; the UTC's own attachments are not shown twice;
the space's owners get access to what the UTC files."""
from __future__ import annotations

import asyncio
import datetime as dt
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from conftest import ORIGIN, RP_ID, Api
from flyp_api.app import create_app
from flyp_api.models import Base, UtcDocument, UtcIdentity, UtcItem
from flyp_api.settings import Config, Deployment
from flyp_api.utc import documents as doc_rules
from flyp_api.utc.attachments import OWNERS_GROUP, OWNERS_PERMISSIONS, document_id, file_once
from flyp_api.utc.documents import documents_once
from flyp_api.utc.jmap import Jmap
from flyp_api.utc.spaces import load
from flyp_api.utc.worker import mail_once
from softauthn import SoftPasskey
from test_utc import _foreign_keys  # noqa: F401 - SQLite checks foreign keys in these tests too
from utc_fakes import ME, FakeMailServer, FakePaperless

PDF = b'%PDF-1.4\n% a small test document\n%%EOF\n'
NOW = dt.datetime(2026, 12, 16, 8, 0, tzinfo=dt.timezone.utc)
BILL = ('ELECTRICITY BOARD\nConsumer no. 4471\nElectricity bill for November 2026\nAmount due: Rs 1,234.00\n'
        'Please pay by 28/12/2026 to avoid a late fee.\n')


@pytest.fixture(autouse=True)
def fresh_caches():
    doc_rules.forget_caches()
    yield
    doc_rules.forget_caches()


def make_home(tmp_path, kind='user', owners=('alice',)):
    for name, value in (('mail', 'not-a-real-secret'), ('docs', 'admin-password')):
        (tmp_path / name).write_text(value)
    spaces_file = tmp_path / 'spaces.json'
    spaces_file.write_text(json.dumps({'spaces': [
        {'name': 'home', 'kind': kind, 'owners': list(owners),
         'mail': {'url': 'http://mail.test:8080', 'account': ME, 'addresses': [ME], 'login_as': 'admin',
                  'secret_file': str(tmp_path / 'mail')},
         'docs': {'url': 'http://docs.test:8000', 'public_url': 'https://docs.example.test', 'user': 'flyp-admin',
                  'secret_file': str(tmp_path / 'docs')}}]}))
    url = f'sqlite+aiosqlite:///{tmp_path / "d.sqlite"}'
    config = Config(Deployment(rp_id=RP_ID, origin=ORIGIN, cookie_secure=False, database_url=url,
                               utc_spaces_file=str(spaces_file)))
    mail, docs = FakeMailServer(), FakePaperless()
    app = create_app(config, server_secret=b'test')

    async def init():
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(init())

    def route(request: httpx.Request) -> httpx.Response:
        return {'mail.test': mail, 'docs.test': docs}[request.url.host].handle(request)

    class Home:
        pass
    h = Home()
    h.app, h.config, h.mail, h.docs, h.url = app, config, mail, docs, url
    h.space = load(str(spaces_file))['home']

    def run(coro_factory):
        async def go():
            engine = create_async_engine(url)
            http = httpx.AsyncClient(transport=httpx.MockTransport(route))
            jmap = Jmap(h.space.mail.url, h.space.mail.login(), http)
            try:
                return await coro_factory(async_sessionmaker(engine, expire_on_commit=False), http, jmap)
            finally:
                await http.aclose()
                await engine.dispose()
        return asyncio.run(go())
    h.take_mail = lambda: run(lambda f, http, jmap: mail_once(f, h.config, h.space, jmap))
    h.file = lambda: run(lambda f, http, jmap: file_once(f, h.config, h.space, http, jmap))
    h.poll = lambda: run(lambda f, http, jmap: documents_once(f, h.config, h.space, http, clock=lambda: NOW))

    def query(stmt_factory):
        async def go():
            engine = create_async_engine(url)
            async with async_sessionmaker(engine)() as s:
                found = list((await s.execute(stmt_factory())).scalars())
            await engine.dispose()
            return found
        return asyncio.run(go())
    h.query = query
    return h


@pytest.fixture
def home(tmp_path):
    return make_home(tmp_path)


@pytest.fixture
def alice(home):
    with TestClient(home.app) as client:
        api = Api(client)
        api.register('alice', SoftPasskey(RP_ID, ORIGIN))
        yield api


def thread(api, name):
    threads = api.get('/api/utc/home/threads/contacts').json()['threads']
    person = next((t['person'] for t in threads if t['person']['name'] == name), None)
    return api.get(f"/api/utc/home/people/{person['id']}/items").json()['items'] if person else []


def known_friend(home):
    home.mail.contacts = ['friend@example.test']
    home.mail.deliver('friend@example.test', 'Electricity Board', 'Hello', 'A mail first')
    home.take_mail()


# ---------------------------------------------------------------------------------------------------- into threads
def test_scanned_letter_lands_in_the_correspondents_thread_with_a_suggestion_and_a_link(home, alice):
    known_friend(home)
    doc = home.docs.scan('Electricity bill November', BILL, correspondent='Electricity Board')
    assert home.poll() == 1
    items = thread(alice, 'Electricity Board')
    letter = next(i for i in items if i['kind'] == 'document')
    assert letter['channel'] == 'document' and letter['source'] == 'paperless' and letter['folder'] == 'inbox'
    assert letter['title'] == 'Electricity bill November' and letter['sender_name'] == 'Electricity Board'
    assert letter['document'] == {'id': doc, 'link': f'https://docs.example.test/documents/{doc}/details',
                                  'file_name': 'scan.pdf', 'media_type': 'application/pdf', 'date': '2026-12-10',
                                  'correspondent': 'Electricity Board', 'document_type': None, 'tags': [],
                                  'by_hand': False}
    assert letter['can_reply'] is False and letter['attachments'] == []
    sug = letter['suggestion']
    assert sug['state'] == 'suggested' and sug['kind'] == 'bill' and sug['due'] == '2026-12-28'
    assert sug['title'] == 'Electricity bill November'
    # One card: the correspondent is tied to the mail sender of the same name.
    card = alice.get(f"/api/utc/home/people/{letter['person']['id']}").json()
    assert sorted(i['kind'] for i in card['identities']) == ['correspondent', 'email']
    # Search reads Paperless's text.
    found = alice.get('/api/utc/home/search?q=consumer%204471').json()['items']
    assert [i['id'] for i in found] == [letter['id']]


def test_new_correspondent_gets_its_own_card_and_rounds_are_idempotent(home, alice):
    home.docs.scan('Insurance renewal', 'Your policy renews next year.', correspondent='City Insurance Co')
    assert home.poll() == 1
    assert home.poll() == 0  # nothing changed
    assert 'modified__gte' in [c for c in home.docs.list_calls if c.get('fields') != 'id'][-1]
    items = thread(alice, 'City Insurance Co')
    assert len(items) == 1 and items[0]['person']['state'] == 'known' and items[0]['suggestion'] is None
    assert len(home.query(lambda: select(UtcItem))) == 1


def test_two_cards_of_the_same_name_are_not_guessed(home, alice):
    home.mail.contacts = ['a@example.test', 'b@example.test']
    home.mail.deliver('a@example.test', 'Ravi', 'One', 'x')
    home.mail.deliver('b@example.test', 'Ravi', 'Two', 'y')
    home.take_mail()
    home.docs.scan('Letter', 'Hello', correspondent='Ravi')
    home.poll()
    rows = home.query(lambda: select(UtcIdentity).where(UtcIdentity.kind == 'correspondent'))
    owners = {i.person_id for i in home.query(lambda: select(UtcIdentity).where(UtcIdentity.kind == 'email'))}
    assert len(rows) == 1 and rows[0].person_id not in owners  # its own card; "may be the same person" offers more
    card = alice.get(f'/api/utc/home/people/{rows[0].person_id}').json()
    assert len(card['suggestions']) == 2


def test_correspondent_by_mail_address(home, alice):
    home.mail.contacts = ['shop@example.test']
    home.mail.deliver('shop@example.test', '', 'Order', 'x')
    home.take_mail()
    home.docs.scan('Receipt', 'Thank you', correspondent='Shop@Example.test')
    home.poll()
    corr = home.query(lambda: select(UtcIdentity).where(UtcIdentity.kind == 'correspondent'))[0]
    mail = home.query(lambda: select(UtcIdentity).where(UtcIdentity.kind == 'email'))[0]
    assert corr.person_id == mail.person_id


def test_without_correspondent_waits_in_unsorted_until_a_person_is_set(home, alice):
    known_friend(home)
    doc = home.docs.scan('Scan 2026-12-16', 'Some page with no sender')
    home.poll()
    unsorted = alice.get('/api/utc/home/documents/unsorted').json()['items']
    assert len(unsorted) == 1 and unsorted[0]['person'] is None and unsorted[0]['folder'] == 'unsorted'
    assert alice.get('/api/utc/home/counts').json().get('unsorted') == 1
    assert alice.get('/api/utc/home/search?q=no%20sender').json()['items']  # Unsorted is searched
    friend = thread(alice, 'Electricity Board')[0]['person']
    r = alice.post(f"/api/utc/home/items/{unsorted[0]['id']}/person", {'person_id': friend['id']})
    assert r.status_code == 200 and r.json()['person']['id'] == friend['id'] and r.json()['folder'] == 'inbox'
    assert r.json()['document']['by_hand'] is True
    assert alice.get('/api/utc/home/documents/unsorted').json()['items'] == []
    # A correspondent set later in Paperless does not move a document placed by hand.
    home.docs.touch(doc, correspondent='Somebody Else')
    home.poll()
    assert any(i['kind'] == 'document' for i in thread(alice, 'Electricity Board'))
    assert thread(alice, 'Somebody Else') == []


def test_setting_a_person_on_a_message_is_refused(home, alice):
    known_friend(home)
    it = thread(alice, 'Electricity Board')[0]
    r = alice.post(f"/api/utc/home/items/{it['id']}/person", {'person_id': it['person']['id']})
    assert r.status_code == 409 and r.json()['error'] == 'utc_person_not_possible'


def test_correspondent_changed_in_paperless_moves_the_document(home, alice):
    doc = home.docs.scan('Letter', 'Hello', correspondent='First Sender')
    home.poll()
    home.docs.touch(doc, correspondent='Second Sender', title='Letter (renamed)')
    assert home.poll() == 1
    assert thread(alice, 'First Sender') == []
    assert thread(alice, 'Second Sender')[0]['title'] == 'Letter (renamed)'


def test_tags_and_document_type_file_into_existing_subjects_only(home, alice):
    alice.post('/api/utc/home/subjects', {'name': 'Household'})
    home.docs.tag('household', inbox=False)
    home.docs.tag('Inbox', inbox=True)
    alice.post('/api/utc/home/subjects', {'name': 'Inbox'})
    home.docs.scan('Gas bill', 'Gas', correspondent='Gas Co', tags=['household', 'Inbox', 'Misc'],
                   document_type='Bill')
    home.poll()
    it = thread(alice, 'Gas Co')[0]
    assert [s['name'] for s in it['subjects']] == ['Household']  # not the inbox tag, no subject made from "Misc"
    assert it['document']['tags'] == ['Inbox', 'Misc', 'household'] and it['document']['document_type'] == 'Bill'
    names = [s['name'] for s in alice.get('/api/utc/home/subjects').json()['subjects']]
    assert names == ['Household', 'Inbox']


def test_deleted_in_paperless_leaves_the_thread(home, alice):
    doc = home.docs.scan('Old letter', 'x', correspondent='Old Co')
    home.poll()
    del home.docs.documents[doc]
    assert home.poll() == 1
    assert thread(alice, 'Old Co') == [] and home.query(lambda: select(UtcDocument)) == []


def test_old_documents_come_in_without_suggestions(home, alice):
    home.docs.scan('Old bill', BILL.replace('28/12/2026', '28/12/2025'), correspondent='Board',
                   added='2025-12-01T09:00:00+05:30')
    home.poll()
    it = thread(alice, 'Board')[0]
    assert it['suggestion'] is None and it['sent_at'].startswith('2025-12-01')


# ---------------------------------------------------------------------------------------------------- the UTC's own filings
def test_document_filed_from_a_message_is_not_shown_twice(home, alice):
    home.mail.contacts = ['friend@example.test']
    home.mail.deliver('friend@example.test', 'Friend', 'Ticket', 'Attached', files=[('ticket.pdf', 'application/pdf',
                                                                                     PDF)])
    home.take_mail()
    home.file()            # handed to Paperless
    home.docs.consume()    # Paperless made the document; the UTC has not seen the task finish yet
    home.poll()            # the document round sees it first: an item for it, for a moment
    assert len(home.query(lambda: select(UtcItem).where(UtcItem.source == 'paperless'))) == 1
    home.file()            # the filing finishes: the document is the message's attachment only
    assert home.query(lambda: select(UtcItem).where(UtcItem.source == 'paperless')) == []
    home.poll()
    assert home.query(lambda: select(UtcItem).where(UtcItem.source == 'paperless')) == []
    mail = thread(alice, 'Friend')
    assert len(mail) == 1 and mail[0]['attachments'][0]['state'] == 'filed'


# ---------------------------------------------------------------------------------------------------- owners' access
def test_owners_group_and_filed_documents_shared_once_the_owner_signs_in(home, alice):
    home.mail.contacts = ['friend@example.test']
    home.mail.deliver('friend@example.test', 'Friend', 'Ticket', 'Attached', files=[('ticket.pdf', 'application/pdf',
                                                                                     PDF)])
    home.take_mail()
    home.file()
    home.docs.consume()
    home.file()
    filed = document_id(home.query(lambda: select(UtcItem))[0] and
                        thread(alice, 'Friend')[0]['attachments'][0]['link'])
    group = next(g for g in home.docs.groups.values() if g['name'] == OWNERS_GROUP)
    assert group['permissions'] == OWNERS_PERMISSIONS and 'view_document' in group['permissions']
    assert not any(p.startswith(('add_user', 'change_user', 'view_user')) for p in group['permissions'])
    doc = home.docs.documents[filed]
    assert doc['owner'] is None and home.docs.perms[filed]['view']['groups'] == [group['id']]
    # The owner has not signed in to Paperless yet: nothing to add, tried again each round.
    home.poll()
    assert [u['username'] for u in home.docs.users.values()] == ['flyp-admin']
    alice_id = home.docs.sign_in('alice')  # first sign-in through authentik
    assert not home.docs.can_view(alice_id, filed)
    home.poll()
    assert home.docs.users[alice_id]['groups'] == [group['id']]
    assert home.docs.can_view(alice_id, filed)
    home.poll()  # once in the group, not asked again
    assert home.docs.users[alice_id]['groups'] == [group['id']]


def test_documents_filed_before_this_rule_are_shared_with_the_group(home, alice):
    home.mail.contacts = ['friend@example.test']
    home.mail.deliver('friend@example.test', 'Friend', 'Ticket', 'Attached', files=[('ticket.pdf', 'application/pdf',
                                                                                     PDF)])
    home.take_mail()
    home.file()
    home.docs.consume()
    home.file()
    home.docs.perms.clear()      # as filed by the earlier slice: unowned, no object permissions
    doc_rules.forget_caches()    # a new worker process
    home.poll()
    group = next(g for g in home.docs.groups.values() if g['name'] == OWNERS_GROUP)
    assert all(p['view']['groups'] == [group['id']] for p in home.docs.perms.values())


def test_family_space_takes_in_only_what_every_owner_may_see(tmp_path):
    h = make_home(tmp_path, kind='family', owners=('ann', 'ben'))
    ann = h.docs.sign_in('ann')
    h.docs.scan('Shared letter', 'for both', correspondent='Bank')
    h.docs.scan('Ann private', 'only ann', correspondent='Doctor', owner=ann)
    shared_later = h.docs.scan('Ann shares', 'both may see', correspondent='School', owner=ann)
    h.poll()
    titles = {i.title for i in h.query(lambda: select(UtcItem))}
    assert titles == {'Shared letter'}
    group = next(g for g in h.docs.groups.values() if g['name'] == OWNERS_GROUP)
    h.docs.merge_perms(shared_later, {'view': {'groups': [group['id']]}})
    h.docs.touch(shared_later)
    h.poll()
    assert {i.title for i in h.query(lambda: select(UtcItem))} == {'Shared letter', 'Ann shares'}
    # Made private again: it leaves the threads.
    h.docs.perms[shared_later] = {'view': {'users': [], 'groups': []}, 'change': {'users': [], 'groups': []}}
    h.docs.touch(shared_later)
    h.poll()
    assert {i.title for i in h.query(lambda: select(UtcItem))} == {'Shared letter'}


def test_task_title_for_a_document_is_its_title():
    from flyp_api.utc import tasks
    item = UtcItem(channel='document', kind='document', title='Electricity bill November', body='x', preview='x',
                   direction='in')
    assert tasks.default_title(item) == 'Electricity bill November'
