"""UTC search: one space only, every word as a prefix, subject lines, people and message text; Junk left out."""
from __future__ import annotations

import asyncio
import uuid

from sqlalchemy.ext.asyncio import create_async_engine

from flyp_api.models import UtcItem, now
from flyp_api.utc import index, search
from test_utc import ME_CHAT, alice, world  # noqa: F401 - fixtures
from utc_fakes import joined_room, member, message

LONG = 'Lorem ipsum dolor sit amet. ' * 20  # pushes the interesting words out of the 200-character preview


def find(api, q, space='home'):
    r = api.get(f'/api/utc/{space}/search?q={q}')
    assert r.status_code == 200, r.text
    return r.json()


def test_words_and_query():
    assert search.words('  Train TICKETS ') == ['train', 'tickets']
    assert search.words('a') is None and search.words('') is None and search.words('x' * 201) is None
    assert search.words('!!') is None
    assert search.words('a.b-c d_e') == ['a', 'b', 'c', 'd_e']
    assert search.ts_query(['train', 'tick']) == 'train:* & tick:*'
    assert len(search.words(' '.join(f'w{i}' for i in range(20)))) == search.MAX_WORDS


def test_search_mail_text_beyond_the_preview_subject_and_people(world, alice):
    world.mail.contacts = ['friend@example.test']
    world.mail.deliver('friend@example.test', 'Friend Example', 'Weekend trip', 'short preview',
                       body=LONG + 'The train tickets are booked for Friday.')
    world.mail.deliver('stranger@example.test', 'Stranger', 'Offer', 'Buy cheap tickets now')
    world.mail.deliver('spam@example.test', 'Spam', 'Win tickets', 'Prize tickets', box='mb-junk')
    world.take_mail()
    found = find(alice, 'train tick')  # every word, as a prefix
    assert [i['title'] for i in found['items']] == ['Weekend trip']
    assert found['items'][0]['preview'] == 'short preview' and 'body' not in found['items'][0]  # text never shown
    # Requests are searched; Junk is not.
    assert {i['title'] for i in find(alice, 'tickets')['items']} == {'Weekend trip', 'Offer'}
    assert find(alice, 'prize')['items'] == []
    assert find(alice, 'weekend')['items'][0]['title'] == 'Weekend trip'  # the subject line
    people = find(alice, 'friend')['people']
    assert [p['name'] for p in people] == ['Friend Example']
    assert [p['name'] for p in find(alice, 'stranger@example')['people']] == ['Stranger']  # an address
    assert find(alice, 'train zebra')['items'] == []


def test_search_chat_text_subjects_and_counts(world, alice):
    world.chat.syncs.append({'next_batch': 's1', 'rooms': {'join': {
        '!dm:chat.test': joined_room([member(ME_CHAT, 'Me'), member('@bob:chat.test', 'Bob')],
                                     [message('$1', '@bob:chat.test', LONG + 'Pick-up at six near the station'),
                                      message('$2', ME_CHAT, 'Fine')])}}})
    world.take_chat()
    item = find(alice, 'station six')['items'][0]
    assert item['channel'] == 'matrix'
    alice.post(f"/api/utc/home/items/{item['id']}/subjects", {'name': 'Station pick-up'})
    found = find(alice, 'station')
    assert found['subjects'] == [{'id': found['subjects'][0]['id'], 'name': 'Station pick-up', 'count': 1}]


def test_search_stays_in_its_space(world, alice):
    async def other_space_item():
        engine = create_async_engine(world.url)
        async with engine.begin() as conn:
            await conn.execute(UtcItem.__table__.insert().values(
                id=uuid.uuid4(), space='other', source='jmap', source_id='x1', source_thread='', message_id='',
                channel='mail', kind='message', direction='in', identity_id=None, sender_name='Elsewhere',
                title='Secret elsewhere', preview='Only in the other space', body='zebra crossing', spam=False,
                folder='inbox', sent_at=now(), created_at=now()))
        await engine.dispose()
    asyncio.run(other_space_item())
    assert find(alice, 'zebra')['items'] == [] and find(alice, 'elsewhere')['items'] == []
    r = alice.get('/api/utc/other/search?q=zebra')
    assert r.status_code == 404 and r.json()['error'] == 'utc_unknown_space'


def test_search_refuses_unsearchable_queries(world, alice):
    for q in ('', 'a', '%25%25', 'x' * 201):
        r = alice.get(f'/api/utc/home/search?q={q}')
        assert r.status_code == 400 and r.json()['error'] == 'utc_search_invalid', q


def test_search_text_is_cut_and_can_be_switched_off():
    assert index.search_text('a  b\n c', ['x.pdf', ''], 100) == 'a b c x.pdf'
    assert index.search_text('abcdef', [], 3) == 'abc'
    assert index.search_text('anything', ['x.pdf'], 0) == ''
