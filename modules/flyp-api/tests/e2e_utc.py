"""End-to-end check of UTC on the test system, run on the test machine in a throw-away container of the API image:

    deployment/web/e2e-utc.sh            (wraps the docker run; see deployment/web/README.md)

With the real spaces `demo1` (a person) and `family` (demo1 and demo2), the real mail servers, the mail front and
Synapse, it:

1. sends mail between the spaces (family to demo1, demo1 to family) through the mail front;
2. sends a Matrix invitation and messages from demo2 to demo1 (an unencrypted room);
3. sends mail from an unknown outside address to demo1 through the mail front;
4. signs in to the Flyp API as demo1 with a software passkey and checks: the unknown sender and the first chat
   invitation wait in Requests; accepting demo2 joins the room and the next message lands in demo2's thread;
   a subject collects items from two people on two channels; replies go back by mail and by chat and arrive.

The Flyp API user `demo1` made for the check is removed again at the end (the name stays free for the person's real
passkey). Prints one line per step, never a secret or a message's content beyond the test texts; exits 1 on the
first failure.
"""
from __future__ import annotations

import asyncio
import os
import smtplib
import sys
import time
import uuid
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from softauthn import SoftPasskey  # noqa: E402

DOMAIN = os.environ['FLYP_TEST_DOMAIN']
ORIGIN = f'https://app.{DOMAIN}'
CA = os.environ.get('FLYP_CA', '/ca/flyp-test-ca.crt')
RUN = Path(os.environ.get('FLYP_UTC_RUN', '/run/flyp/utc'))
TEST = Path(os.environ.get('FLYP_UTC_TEST', '/run/flyp-test'))
SYNAPSE = 'http://flyp-synapse:8008'
CHAT_SERVER = f'matrix.{DOMAIN}'
TAG = uuid.uuid4().hex[:6]
WAIT = int(os.environ.get('FLYP_E2E_WAIT', '120'))


def step(text: str, ok: bool) -> None:
    print(('ok    ' if ok else 'FAIL  ') + text, flush=True)
    if not ok:
        sys.exit(1)


def wait_for(what: str, test, seconds: int = WAIT):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = test()
        if found:
            return found
        time.sleep(3)
    step(what + f' (waited {seconds} s)', False)


# ---------------------------------------------------------------------------------------------------- mail
class Mailbox:
    """JMAP as a space's mailbox, through its administrator acting as the mailbox (the same access the UTC uses)."""

    def __init__(self, space: str):
        secret = (RUN / space / 'mail').read_text().strip()
        self.address = f'{space}@{DOMAIN}'
        self.url = f'http://flyp-space-{space}-stalwart:8080'
        self.c = httpx.Client(auth=(f'{self.address}%admin', secret), timeout=30)
        session = self.c.get(self.url + '/.well-known/jmap').json()
        self.account = session['primaryAccounts']['urn:ietf:params:jmap:mail']

    def call(self, calls, using=('urn:ietf:params:jmap:core', 'urn:ietf:params:jmap:mail',
                                 'urn:ietf:params:jmap:submission')):
        r = self.c.post(self.url + '/jmap', json={'using': list(using), 'methodCalls': calls})
        r.raise_for_status()
        return r.json()['methodResponses']

    def send(self, to: str, subject: str, text: str):
        boxes = {m['role']: m['id'] for m in self.call([['Mailbox/get', {'accountId': self.account}, 'm']])[0][1]['list']
                 if m.get('role')}
        ident = self.call([['Identity/get', {'accountId': self.account}, 'i']])[0][1]['list']
        ident_id = next((i['id'] for i in ident if i['email'].lower() == self.address), ident[0]['id'] if ident else None)
        responses = self.call([
            ['Email/set', {'accountId': self.account, 'create': {'e': {
                'mailboxIds': {boxes['drafts']: True}, 'keywords': {'$draft': True, '$seen': True},
                'from': [{'email': self.address}], 'to': [{'email': to}], 'subject': subject,
                'bodyValues': {'b': {'value': text}}, 'textBody': [{'partId': 'b', 'type': 'text/plain'}]}}}, 'e'],
            ['EmailSubmission/set', {'accountId': self.account, 'create': {'s': {'identityId': ident_id,
                                                                                 'emailId': '#e'}},
                                     'onSuccessUpdateEmail': {'#s': {f'mailboxIds/{boxes["drafts"]}': None,
                                                                     f'mailboxIds/{boxes["sent"]}': True,
                                                                     'keywords/$draft': None}}}, 's']])
        return 's' in (responses[1][1].get('created') or {})

    def has(self, subject_part: str, sender: str) -> bool:
        responses = self.call([
            ['Email/query', {'accountId': self.account, 'filter': {'subject': subject_part, 'from': sender}}, 'q']])
        return bool(responses[0][1].get('ids'))


# ---------------------------------------------------------------------------------------------------- chat
class ChatUser:
    def __init__(self, token: str):
        self.c = httpx.Client(base_url=SYNAPSE, headers={'Authorization': 'Bearer ' + token}, timeout=60)
        self.me = self.c.get('/_matrix/client/v3/account/whoami').json()['user_id']

    def dm(self, other: str, name: str) -> str:
        r = self.c.post('/_matrix/client/v3/createRoom', json={
            'preset': 'private_chat', 'is_direct': True, 'invite': [other], 'name': name})
        r.raise_for_status()
        return r.json()['room_id']

    def say(self, room: str, text: str) -> str:
        r = self.c.put(f'/_matrix/client/v3/rooms/{quote(room, safe="")}/send/m.room.message/{uuid.uuid4().hex}',
                       json={'msgtype': 'm.text', 'body': text})
        r.raise_for_status()
        return r.json()['event_id']

    def messages(self, room: str) -> list[dict]:
        r = self.c.get(f'/_matrix/client/v3/rooms/{quote(room, safe="")}/messages', params={'dir': 'b', 'limit': 30})
        r.raise_for_status()
        return r.json()['chunk']


# ---------------------------------------------------------------------------------------------------- the Flyp API
class Browser:
    def __init__(self):
        self.c = httpx.Client(base_url=ORIGIN, verify=CA, timeout=30)

    def get(self, path):
        return self.c.get('/api/' + path).json()

    def post(self, path, body=None):
        return self.c.post('/api/' + path, json=body or {}, headers={'Origin': ORIGIN})


def remove_api_user(name: str) -> None:
    from sqlalchemy import delete
    from sqlalchemy.ext.asyncio import create_async_engine

    from flyp_api.models import User
    from flyp_api.settings import from_environment

    async def run():
        engine = create_async_engine(from_environment().deployment.database_url)
        async with engine.begin() as conn:
            await conn.execute(delete(User).where(User.username == name))
        await engine.dispose()
    asyncio.run(run())


def main() -> None:
    family, demo1 = Mailbox('family'), Mailbox('demo1')
    demo2 = ChatUser((TEST / 'demo2-matrix-token').read_text().strip())
    step(f'test people ready (demo2 is {demo2.me})', demo2.me == f'@demo2:{CHAT_SERVER}')

    trip = f'Trip {TAG}'
    step('mail family -> demo1 sent through the front', family.send(demo1.address, trip, 'Train tickets for Friday'))

    stranger = f'stranger-{TAG}@outside.example'
    msg = EmailMessage()
    msg['From'], msg['To'], msg['Subject'] = stranger, demo1.address, f'Offer {TAG}'
    msg.set_content('A message from someone demo1 does not know.')
    with smtplib.SMTP('flyp-mail-front', 25, timeout=30) as smtp:
        smtp.send_message(msg)
    step('mail from an unknown outside address handed to the front', True)

    room = demo2.dm(f'@demo1:{CHAT_SERVER}', f'Trip chat {TAG}')
    demo2.say(room, f'First chat message {TAG}')
    step('demo2 invited demo1 to a chat and wrote in it', bool(room))

    # --- as demo1 in the Flyp API (software passkey)
    browser = Browser()
    pk = SoftPasskey(urlparse(ORIGIN).hostname, ORIGIN)
    o = browser.post('register/options', {'username': 'demo1', 'display_name': 'Demo One'}).json()
    if o.get('error'):
        step('the Flyp name demo1 is free for the check (it is taken: a person registered it)', False)
    r = browser.post('register/verify', {'challenge_id': o['challenge_id'], 'credential': pk.create(o['options'])})
    step('signed in to the Flyp API as demo1 (software passkey)', r.status_code == 200)
    try:
        spaces = {s['name'] for s in browser.get('utc/spaces')['spaces']}
        step(f'demo1 sees the spaces {sorted(spaces)}', spaces == {'demo1', 'family'})

        def request_from(name_part, space='demo1', where=('requests',)):
            rows = []
            if 'requests' in where:
                rows += browser.get(f'utc/{space}/requests')['requests']
            if 'contacts' in where:
                rows += browser.get(f'utc/{space}/threads/contacts')['threads']
            for req in rows:
                if name_part in (req['person']['name'] or '') or name_part in (req['last']['identity'] or {}).get(
                        'value', ''):
                    return req
            return None

        unknown = wait_for('the unknown sender waits in Requests', lambda: request_from(stranger))
        step('the unknown sender waits in Requests', unknown['last']['title'] == f'Offer {TAG}')
        # The family mailbox may already be known to demo1 from earlier test mail: then it is in its thread.
        fam = wait_for('the family mail is in the index', lambda: (lambda r: r if r and r['last']['title'] == trip
                                                                   else None)(request_from(
                                                                       family.address, where=('requests', 'contacts'))))
        step(f"the family mail is in the index, as mail ({fam['last']['folder']})", fam['last']['channel'] == 'mail')
        invite = wait_for('the chat invitation from demo2 waits in Requests', lambda: request_from('demo2'))
        step('the chat invitation from demo2 waits in Requests', invite['last']['kind'] == 'invite')

        # Accept demo2: the device joins the room; demo2's next message goes straight to the thread.
        browser.post(f"utc/demo1/people/{invite['person']['id']}/accept")
        wait_for('demo1 joined the room', lambda: any(
            e.get('type') == 'm.room.member' and e.get('state_key') == f'@demo1:{CHAT_SERVER}'
            and e['content'].get('membership') == 'join' for e in demo2.messages(room)))
        step('accepting demo2 joined the chat room', True)
        demo2.say(room, f'Pick-up at six {TAG}')

        def chat_thread():
            items = browser.get(f"utc/demo1/people/{invite['person']['id']}/items")['items']
            return [i for i in items if i['preview'] == f'Pick-up at six {TAG}']
        chat_item = wait_for("demo2's message lands in demo2's thread", chat_thread)[0]
        step("demo2's message lands in demo2's thread (Matrix channel)", chat_item['channel'] == 'matrix'
             and chat_item['folder'] == 'inbox')

        # A subject from two people and two channels.
        if fam['last']['folder'] == 'requests':
            r = browser.post(f"utc/demo1/people/{fam['person']['id']}/file", {'name': f'Trip {TAG}'})
            step('family accepted and filed into the subject from Requests', r.status_code == 200)
        else:
            r = browser.post(f"utc/demo1/items/{fam['last']['id']}/subjects", {'name': f'Trip {TAG}'})
            step("family's mail tagged into the subject from its thread", r.status_code == 200)
        r = browser.post(f"utc/demo1/items/{chat_item['id']}/subjects", {'name': f'Trip {TAG}'})
        step("demo2's chat message tagged into the subject", r.status_code == 200)
        subj = next(t for t in browser.get('utc/demo1/threads/subjects')['threads']
                    if t['subject']['name'] == f'Trip {TAG}')
        step(f"subject collects {subj['count']} items from {subj['people']} people on {subj['channels']}",
             subj['people'] == 2 and set(subj['channels']) == {'mail', 'matrix'})

        # Replies go back the way each item came.
        r = browser.post(f"utc/demo1/items/{fam['last']['id']}/reply", {'text': f'Thanks for the tickets {TAG}'})
        step('reply to the mail sent (by mail)', r.status_code == 200 and r.json()['channel'] == 'mail')
        wait_for('the mail reply arrived in family', lambda: family.has(f'Re: {trip}', demo1.address))
        step('the mail reply arrived in the family mailbox', True)
        r = browser.post(f"utc/demo1/items/{chat_item['id']}/reply", {'text': f'See you then {TAG}'})
        step('reply to the chat message sent (by chat)', r.status_code == 200 and r.json()['channel'] == 'matrix')
        wait_for('the chat reply arrived in the room', lambda: any(
            e.get('sender') == f'@demo1:{CHAT_SERVER}' and (e.get('content') or {}).get('body') == f'See you then {TAG}'
            for e in demo2.messages(room)))
        step('the chat reply arrived in the room demo2 wrote in', True)

        thread = browser.get(f"utc/demo1/people/{invite['person']['id']}/items")['items']
        step('the thread with demo2 shows the reply as sent by demo1',
             any(i['direction'] == 'out' and i['preview'] == f'See you then {TAG}' for i in thread))
        step('mail demo1 -> family sent through the front', demo1.send(family.address, f'Groceries {TAG}', 'Milk'))
        wait_for('mail arrived in family', lambda: family.has(f'Groceries {TAG}', demo1.address))
        step('mail arrived in the family mailbox', True)
        family_side = wait_for('the family space indexed demo1 (as mail)', lambda: request_from(
            demo1.address, 'family', ('requests', 'contacts')))
        step('the family space indexed the mail from demo1', family_side['last']['channel'] == 'mail')
    finally:
        remove_api_user('demo1')
        print('cleanup: Flyp API user demo1 removed (its name is free again)')


if __name__ == '__main__':
    main()

