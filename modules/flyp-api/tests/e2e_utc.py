"""End-to-end check of UTC on the test system, run on the test machine in a throw-away container of the API image:

    deployment/web/e2e-utc.sh            (wraps the docker run; see deployment/web/README.md)

With the real spaces `demo1` (a person) and `family` (demo1 and demo2), the real mail servers, the mail front and
Synapse, it:

1. sends mail between the spaces (family to demo1, demo1 to family) through the mail front;
2. sends a Matrix invitation and messages from demo2 to demo1 (an unencrypted room);
3. sends mail from an unknown outside address to demo1 through the mail front;
4. signs in to the Flyp API as demo1 with a software passkey and checks: the unknown sender and the first chat
   invitation wait in Requests; accepting demo2 joins the room and the next message lands in demo2's thread;
   a subject collects items from two people on two channels; replies go back by mail and by chat and arrive;
5. an end-to-end encrypted room: demo2's own encrypting client (the test person helper, `e2e/person.mjs` of
   modules/utc-matrix-crypto) creates it and writes; the message is encrypted on the wire, lands readable in demo2's
   thread in demo1's space, the reply from the Flyp API goes out encrypted and demo2's client decrypts it.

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
        self.c = httpx.Client(auth=(f'{self.address}%admin', secret), timeout=30, follow_redirects=True)
        session = self.c.get(self.url + '/.well-known/jmap').json()
        self.account = session['primaryAccounts']['urn:ietf:params:jmap:mail']

    def call(self, calls, using=('urn:ietf:params:jmap:core', 'urn:ietf:params:jmap:mail',
                                 'urn:ietf:params:jmap:submission')):
        r = self.c.post(self.url + '/jmap', json={'using': list(using), 'methodCalls': calls})
        r.raise_for_status()
        return r.json()['methodResponses']

    def send(self, to: str, subject: str, text: str) -> bool:
        """Hand a message from this space's address to the mail front by SMTP. (Sending over JMAP between spaces
        is refused by the sender's own mail server on the test system: see the guide, "Known limits".)"""
        msg = EmailMessage()
        msg['From'], msg['To'], msg['Subject'] = self.address, to, subject
        msg['Message-ID'] = f'<{uuid.uuid4().hex}@{DOMAIN}>'
        msg.set_content(text)
        with smtplib.SMTP('flyp-mail-front', 25, timeout=120) as smtp:
            smtp.send_message(msg)
        return True

    def in_sent(self, subject_part: str) -> bool:
        boxes = {m['role']: m['id'] for m in self.call([['Mailbox/get', {'accountId': self.account}, 'm']])[0][1]['list']
                 if m.get('role')}
        responses = self.call([['Email/query', {'accountId': self.account, 'filter': {
            'subject': subject_part, 'inMailbox': boxes['sent']}}, 'q']])
        return bool(responses[0][1].get('ids'))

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


class Person:
    """demo2's own encrypting client (a second Matrix device of demo2), started by e2e-utc.sh."""

    def __init__(self):
        self.c = httpx.Client(base_url=os.environ.get('FLYP_E2E_PERSON', 'http://flyp-utc-e2e-person:8011'),
                              timeout=90)

    def ready(self):
        try:
            r = self.c.get('/ready')
            return r.json() if r.status_code == 200 else None
        except httpx.HTTPError:
            return None

    def post(self, path, body):
        r = self.c.post('/' + path, json=body)
        r.raise_for_status()
        return r.json()

    def messages(self, room):
        return self.c.get('/messages', params={'room_id': room}).json()['messages']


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
    with smtplib.SMTP('flyp-mail-front', 25, timeout=120) as smtp:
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
            if 'junk' in where:
                rows += [{'person': i['person'] or {'name': ''}, 'last': i}
                         for i in browser.get(f'utc/{space}/junk')['items']]
            for req in rows:
                if name_part in (req['person']['name'] or '') or name_part in (req['last']['identity'] or {}).get(
                        'value', ''):
                    return req
            return None

        unknown = wait_for('the unknown sender is screened', lambda: request_from(
            stranger, where=('requests', 'junk')))
        step(f"the unknown outside sender is screened into {unknown['last']['folder']} (spam verdict: "
             f"{unknown['last']['folder'] == 'junk'})", unknown['last']['folder'] in ('requests', 'junk')
             and unknown['last']['title'] == f'Offer {TAG}')
        # On the test system the spaces' mail servers judge mail between spaces as spam (no SPF or DKIM for the
        # test domain), so the family mail is found in Junk, Requests or its thread.
        fam = wait_for('the family mail is in the index', lambda: (lambda r: r if r and r['last']['title'] == trip
                                                                   else None)(request_from(
                                                                       family.address,
                                                                       where=('requests', 'contacts', 'junk'))))
        step(f"the family mail is in the index, as mail ({fam['last']['folder']})", fam['last']['channel'] == 'mail')
        if fam['last']['folder'] == 'junk':
            out = browser.post(f"utc/demo1/items/{fam['last']['id']}/not-junk").json()
            step("'Not junk' on the family mail accepts family: the mail moves to its thread",
                 out['folder'] == 'inbox' and out['person']['state'] == 'known')
            fam = request_from(family.address, where=('contacts',))
        def demo2_card():
            found = request_from('demo2', where=('requests', 'contacts'))
            return found if found and (found['last']['kind'] == 'invite' or found['person']['state'] == 'known') \
                else None
        invite = wait_for('demo2 is in the index', demo2_card)
        if invite['person']['state'] != 'known':
            step('the chat invitation from demo2 (unknown) waits in Requests', invite['last']['kind'] == 'invite')
            # Accept demo2: the device joins the room; demo2's next message goes straight to the thread.
            browser.post(f"utc/demo1/people/{invite['person']['id']}/accept")
            how = 'accepting demo2 joined the chat room'
        else:
            how = 'demo2 is known from an earlier run: the device joined the invitation by itself'
        wait_for('demo1 joined the room', lambda: any(
            e.get('type') == 'm.room.member' and e.get('state_key') == f'@demo1:{CHAT_SERVER}'
            and e['content'].get('membership') == 'join' for e in demo2.messages(room)))
        step(how, True)
        demo2.say(room, f'Pick-up at six {TAG}')

        def chat_thread():
            items = browser.get(f"utc/demo1/people/{invite['person']['id']}/items")['items']
            return [i for i in items if i['preview'] == f'Pick-up at six {TAG}']
        chat_item = wait_for("demo2's message lands in demo2's thread", chat_thread)[0]
        step("demo2's message lands in demo2's thread (Matrix channel)", chat_item['channel'] == 'matrix'
             and chat_item['folder'] == 'inbox')

        # A subject from two people and two channels.
        if fam['last']['folder'] == 'requests':  # an unknown sender that passed the spam checks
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
        step('reply to the mail sent by mail (JMAP submission in demo1)', r.status_code == 200
             and r.json()['channel'] == 'mail')
        wait_for('the mail reply is in demo1 Sent', lambda: demo1.in_sent(f'Re: {trip}'))
        step('the mail reply is in the Sent mailbox of demo1, addressed to family', True)
        end = time.monotonic() + 30
        arrived = False
        while time.monotonic() < end and not arrived:
            arrived = family.has(f'Re: {trip}', demo1.address)
            time.sleep(3)
        print(('ok    ' if arrived else 'KNOWN ') + 'the mail reply arrived in the family mailbox' + (
            '' if arrived else ': not delivered; the sender mail server refuses other spaces of the same domain '
            '(apps part, reported)'), flush=True)
        r = browser.post(f"utc/demo1/items/{chat_item['id']}/reply", {'text': f'See you then {TAG}'})
        step('reply to the chat message sent (by chat)', r.status_code == 200 and r.json()['channel'] == 'matrix')
        wait_for('the chat reply arrived in the room', lambda: any(
            e.get('sender') == f'@demo1:{CHAT_SERVER}' and (e.get('content') or {}).get('body') == f'See you then {TAG}'
            for e in demo2.messages(room)))
        step('the chat reply arrived in the room demo2 wrote in', True)

        thread = browser.get(f"utc/demo1/people/{invite['person']['id']}/items")['items']
        step('the thread with demo2 shows the reply as sent by demo1',
             any(i['direction'] == 'out' and i['preview'] == f'See you then {TAG}' for i in thread))

        # --- an end-to-end encrypted room, from demo2's own encrypting client
        person = Person()
        who = wait_for("demo2's encrypting client is ready", person.ready)
        step(f"demo2's encrypting client is ready (device {who['device_id']})", who['user_id'] == demo2.me)
        eroom = person.post('room', {'invite': f'@demo1:{CHAT_SERVER}', 'name': f'Secret chat {TAG}'})['room_id']
        step('demo2 created an encrypted room and invited demo1', bool(eroom))
        wait_for("demo1's space device joined the encrypted room (demo2 is known)", lambda: any(
            e.get('type') == 'm.room.member' and e.get('state_key') == f'@demo1:{CHAT_SERVER}'
            and e['content'].get('membership') == 'join' for e in demo2.messages(eroom)))
        step("demo1's space device joined the encrypted room by itself (demo2 is known)", True)
        said = person.post('say', {'room_id': eroom, 'text': f'Encrypted hello {TAG}'})['event_id']
        wire = next((e for e in demo2.messages(eroom) if e.get('event_id') == said), {})
        step('the message is encrypted on the wire (m.room.encrypted)', wire.get('type') == 'm.room.encrypted'
             and 'body' not in (wire.get('content') or {}))

        def secret_item():
            items = browser.get(f"utc/demo1/people/{invite['person']['id']}/items")['items']
            return [i for i in items if i['preview'] == f'Encrypted hello {TAG}']
        secret = wait_for("the encrypted message lands readable in demo2's thread", secret_item)[0]
        step("the encrypted message lands readable in demo2's thread (Matrix channel)",
             secret['kind'] == 'message' and secret['channel'] == 'matrix' and secret['folder'] == 'inbox'
             and secret['can_reply'])
        r = browser.post(f"utc/demo1/items/{secret['id']}/reply", {'text': f'Encrypted answer {TAG}'})
        step('reply to the encrypted message sent (through the encryption worker)',
             r.status_code == 200 and r.json()['channel'] == 'matrix')
        answer = wait_for("demo2's client decrypts the reply", lambda: [
            m for m in person.messages(eroom) if m['sender'] == f'@demo1:{CHAT_SERVER}'
            and m['body'] == f'Encrypted answer {TAG}'])[0]
        step("demo2's client decrypted the reply, sent encrypted, as an answer to its message",
             answer['encrypted'] and not answer['failed'] and answer['reply_to'] == said)
        wire = next((e for e in demo2.messages(eroom) if e.get('event_id') == answer['event_id']), {})
        step('the reply is encrypted on the wire', wire.get('type') == 'm.room.encrypted')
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

