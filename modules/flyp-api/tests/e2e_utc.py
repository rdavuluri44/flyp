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
   thread in demo1's space, the reply from the Flyp API goes out encrypted and demo2's client decrypts it;
6. search (third slice): message text beyond the preview, a chat message, people and subjects are found in demo1's
   space, a query is refused when too short, and a word only in the family space is not found in demo1's;
7. attachments (third slice): a photo and a PDF mailed from family land in demo1's Nextcloud (Photos) and Paperless,
   a photo sent in chat by demo2 lands in Nextcloud, each item keeps a link; taking the mail in again from the start
   files nothing twice;
8. tasks from messages (fourth slice): the UTC's token works in demo1's Vikunja; a task made from the family mail
   and one from demo2's chat message land in "From messages" with the title, due date, a capped excerpt and a link
   back; asking again gives the same task (another one only when asked for); the thread shows the tasks, and shows
   one done once it is marked done in Vikunja; bad titles, bad due dates and unknown items are refused;
9. task suggestions (fifth slice): a family mail with a request and a date, a bill mail and demo2's chat request each
   carry a suggestion with the right due date (read in India's time zone); an OTP-style chat message carries none;
   making a task from a suggestion makes it in Vikunja with the suggested title and due date and marks it made;
   dismissing sticks, also after the mail is taken in again from the start;
10. documents and paper mail (sixth slice): the owners' group is in demo1's Paperless, the PDF filed from the mail is
   shared with it and a reader in the group (made for the check, removed after) sees it; a bill letter scanned straight
   into Paperless with the family card's name as correspondent and the subject's name as tag lands in family's thread,
   in the subject, with a bill suggestion and its due date, found by a word of its scanned text, and a task is made
   from it; a page without a correspondent waits in Unsorted until its person is set; documents read again from the
   start give no second item and none for the PDF filed from the mail.

The Flyp API user `demo1` made for the check is removed again at the end (the name stays free for the person's real
passkey). Prints one line per step, never a secret or a message's content beyond the test texts; exits 1 on the
first failure.
"""
from __future__ import annotations

import asyncio
import base64
import datetime as dt
import hashlib
import os
import smtplib
import struct
import zlib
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

    def send(self, to: str, subject: str, text: str, files: list[tuple[str, str, bytes]] = ()) -> bool:
        """Hand a message from this space's address to the mail front by SMTP. (Sending over JMAP between spaces
        is refused by the sender's own mail server on the test system: see the guide, "Known limits".)"""
        msg = EmailMessage()
        msg['From'], msg['To'], msg['Subject'] = self.address, to, subject
        msg['Message-ID'] = f'<{uuid.uuid4().hex}@{DOMAIN}>'
        msg.set_content(text)
        for name, kind, data in files:
            main, sub = kind.split('/')
            msg.add_attachment(data, maintype=main, subtype=sub, filename=name)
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

    def send_image(self, room: str, name: str, data: bytes) -> str:
        r = self.c.post('/_matrix/media/v3/upload', params={'filename': name}, content=data,
                        headers={'Content-Type': 'image/png'})
        r.raise_for_status()
        r = self.c.put(f'/_matrix/client/v3/rooms/{quote(room, safe="")}/send/m.room.message/{uuid.uuid4().hex}',
                       json={'msgtype': 'm.image', 'body': name, 'url': r.json()['content_uri'],
                             'info': {'mimetype': 'image/png', 'size': len(data)}})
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


# ---------------------------------------------------------------------------------------------------- test files
def png(tag: str) -> bytes:
    """A small real PNG (8 x 8, grey), different for every run (the tag is in a text chunk)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    raw = b''.join(b'\x00' + b'\x80' * 8 for _ in range(8))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 8, 8, 8, 0, 0, 0, 0)) +
            chunk(b'tEXt', b'Comment\x00' + tag.encode()) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


def pdf(text: str | list[str]) -> bytes:
    """A small real one-page PDF with a line (or lines) of text, different for every run."""
    lines = [text] if isinstance(text, str) else text
    shown = ' T* '.join('(%s) Tj' % x.replace('\\', '').replace('(', '').replace(')', '') for x in lines)
    stream = f'BT /F1 14 Tf 72 720 Td 20 TL {shown} ET'.encode()
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R '
               b'/Resources << /Font << /F1 5 0 R >> >> >>',
               b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    out, offsets = bytearray(b'%PDF-1.4\n'), []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b'%d 0 obj\n' % n + body + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1)
    out += b''.join(b'%010d 00000 n \n' % o for o in offsets)
    out += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, xref)
    return bytes(out)


class SpaceApps:
    """demo1's Nextcloud and Paperless, with the access the UTC has (to check what it filed)."""

    def __init__(self, space: str):
        self.space = space
        self.files = httpx.Client(auth=(space, (RUN / space / 'files').read_text().strip()), timeout=30,
                                  headers={'Host': f'files-{space}.{DOMAIN}'})
        self.docs = httpx.Client(auth=('flyp-admin', (RUN / space / 'docs').read_text().strip()), timeout=30,
                                 headers={'Host': f'docs-{space}.{DOMAIN}', 'Accept': 'application/json'})

    def files_in(self, folder: str) -> list[str]:
        r = self.files.request('PROPFIND', f'http://flyp-space-{self.space}-nextcloud/remote.php/dav/files/'
                                           f'{self.space}/{quote(folder)}', headers={'Depth': '1'})
        if r.status_code != 207:
            return []
        from urllib.parse import unquote
        import re
        return [unquote(h).rstrip('/').rsplit('/', 1)[-1] for h in re.findall(r'<d:href>([^<]+)</d:href>', r.text)][1:]

    def paperless(self, method: str, path: str, **kw) -> httpx.Response:
        return self.docs.request(method, f'http://flyp-space-{self.space}-paperless:8000{path}', **kw)

    def named(self, kind: str, name: str) -> int:
        """A correspondent or tag of this name (made once, with Paperless's own matching off)."""
        r = self.paperless('GET', f'/api/{kind}/', params={'name__iexact': name})
        r.raise_for_status()
        if r.json()['results']:
            return r.json()['results'][0]['id']
        r = self.paperless('POST', f'/api/{kind}/', json={'name': name, 'matching_algorithm': 0})
        r.raise_for_status()
        return r.json()['id']

    def scan(self, name: str, data: bytes, title: str, correspondent: int | None = None,
             tags: tuple[int, ...] = ()) -> int:
        """Hand a document to Paperless as a scanned letter would come in (not through the UTC); its id once taken in."""
        fields = {'title': title, **({'correspondent': str(correspondent)} if correspondent else {}),
                  **({'tags': [str(t) for t in tags]} if tags else {})}
        r = self.paperless('POST', '/api/documents/post_document/', files={'document': (name, data, 'application/pdf')},
                           data=fields)
        r.raise_for_status()
        task = r.json()

        def done():
            rows = self.paperless('GET', '/api/tasks/', params={'task_id': task}).json()
            rows = rows if isinstance(rows, list) else rows.get('results') or []
            if not rows:
                return None
            row = rows[0]
            status = str(row.get('status') or '').upper()
            ids = row.get('related_document_ids') or []
            found = row.get('related_document') or (ids[0] if ids else None) or (
                row.get('result_data') or {}).get('document_id')
            if status == 'FAILURE':
                step(f'Paperless took the scanned letter in (it refused: {str(row.get("result"))[:80]})', False)
            return int(found) if status == 'SUCCESS' and found else None
        return wait_for('Paperless took the scanned letter in', done, 240)

    def documents_with(self, data: bytes) -> int:
        r = self.docs.get(f'http://flyp-space-{self.space}-paperless:8000/api/documents/',
                          params={'checksum__iexact': hashlib.sha256(data).hexdigest()})  # 3.x
        r.raise_for_status()
        return r.json()['count']


def db(statement_factory) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from flyp_api.settings import from_environment

    async def run():
        engine = create_async_engine(from_environment().deployment.database_url)
        async with engine.begin() as conn:
            result = await conn.execute(statement_factory())
            rows = result.all() if result.returns_rows else None
        await engine.dispose()
        return rows
    return asyncio.run(run())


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
    step('mail family -> demo1 sent through the front', family.send(
        demo1.address, trip, 'Train tickets for Friday. ' + 'More details follow below. ' * 12 + f'Seat code S{TAG}.'))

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
        # --- search, within one space (third slice)
        def search(q, space='demo1'):
            return browser.c.get(f'/api/utc/{space}/search', params={'q': q})
        found = search(f'S{TAG}').json()
        step('search finds the family mail by a word deep in its text (beyond the preview)',
             [i['title'] for i in found['items']] == [trip])
        found = search(f'six {TAG}').json()
        step("search finds demo2's chat message by two of its words",
             any(i['preview'] == f'Pick-up at six {TAG}' for i in found['items']))
        found = search(f'trip {TAG}').json()
        step('search finds the subject by its name, with its items counted',
             any(sj['name'] == f'Trip {TAG}' and sj['count'] >= 2 for sj in found['subjects']))
        step('search finds demo2 among the people', any(p['id'] == invite['person']['id']
                                                        for p in search('demo2').json()['people']))
        r = search('a')
        step('a one-letter search is refused (utc_search_invalid)', r.status_code == 400
             and r.json()['error'] == 'utc_search_invalid')
        r = search('anything', 'demo2')
        step("a space that is not demo1's is refused (utc_unknown_space)", r.status_code == 404)

        # --- tasks from messages (fourth slice)
        vik = httpx.Client(base_url='http://flyp-space-demo1-vikunja:3456/api/v1', timeout=30,
                           headers={'Authorization': 'Bearer ' + (RUN / 'demo1' / 'tasks').read_text().strip()})
        tester = httpx.Client(base_url='http://flyp-space-demo1-vikunja:3456/api/v1', timeout=30, headers={
            'Authorization': 'Bearer ' + (TEST / 'demo1-tasks-token').read_text().strip()})
        r = vik.get('/projects', params={'per_page': 1})
        step("the UTC's own Vikunja token works in demo1's Vikunja (an authenticated read)", r.status_code == 200)
        r = browser.post(f"utc/demo1/items/{fam['last']['id']}/task")
        mail_task = r.json().get('task') or {}
        step('a task is made from the family mail, titled with its subject, linked to demo1\'s Vikunja',
             r.status_code == 200 and r.json()['created'] and mail_task['title'] == trip
             and mail_task['link'] == f"https://tasks-demo1.{DOMAIN}/tasks/{mail_task['id']}")
        r = browser.post(f"utc/demo1/items/{fam['last']['id']}/task", {'title': 'Something else'})
        step('the same mail again gives the same task (idempotent)', r.status_code == 200
             and not r.json()['created'] and r.json()['task']['id'] == mail_task['id'])
        seen = tester.get(f"/tasks/{mail_task['id']}").json()
        text = seen.get('description') or ''
        step('the task\'s description has a short excerpt and the link back, not the whole mail',
             f"?utc=demo1&amp;item={fam['last']['id']}" in text and 'Train tickets for Friday' in text
             and f'S{TAG}' not in text)
        projects = vik.get('/projects', params={'s': 'From messages'}).json()
        step('the task is in the project "From messages" of the UTC\'s account',
             any(p['id'] == seen['project_id'] and p['title'] == 'From messages'
                 and p['owner']['username'] == 'flyp-utc' for p in projects))
        r = browser.post(f"utc/demo1/items/{chat_item['id']}/task", {'title': f'Pick-up {TAG}', 'due': '2026-12-31'})
        chat_task = r.json().get('task') or {}
        step("a task is made from demo2's chat message with its own title and a due date",
             r.status_code == 200 and chat_task['title'] == f'Pick-up {TAG}'
             and (chat_task['due'] or '').startswith('2026-12-31'))
        r = browser.post(f"utc/demo1/items/{chat_item['id']}/task", {'again': True})
        step('a second task from the same message only when asked for',
             r.status_code == 200 and r.json()['created'] and r.json()['task']['id'] != chat_task['id'])
        extra_id = r.json()['task']['id']

        def chat_tasks():
            items = browser.get(f"utc/demo1/people/{invite['person']['id']}/items")['items']
            return next(i for i in items if i['id'] == chat_item['id'])['tasks']
        shown = chat_tasks()
        step("demo2's thread shows the message's tasks with title, due date and open",
             [t['id'] for t in shown] == [chat_task['id'], extra_id] and shown[0]['title'] == f'Pick-up {TAG}'
             and shown[0]['due'].startswith('2026-12-31') and not shown[0]['done'])
        task = tester.get(f"/tasks/{chat_task['id']}").json()
        task['done'] = True
        r = tester.post(f"/tasks/{chat_task['id']}", json=task)
        step('the task is marked done in Vikunja (through its API)', r.status_code == 200 and r.json()['done'])
        wait_for('the thread shows the task done', lambda: next(
            (t for t in chat_tasks() if t['id'] == chat_task['id'] and t['done']), None), 150)
        step('the thread shows the task done (read again from Vikunja after the cache time)', True)
        for body, code in (({'title': '   '}, 'utc_task_title_invalid'),
                           ({'title': 'x' * 300}, 'utc_task_title_invalid'),
                           ({'due': 'someday'}, 'utc_task_due_invalid')):
            r = browser.post(f"utc/demo1/items/{chat_item['id']}/task", body)
            step(f'a task with {list(body)[0]} {body[list(body)[0]][:10]!r} is refused ({code})',
                 r.status_code == 400 and r.json()['error'] == code)
        r = browser.post(f'utc/demo1/items/{uuid.uuid4()}/task')
        step('a task from an item that is not in the space is refused (utc_not_found)',
             r.status_code == 404 and r.json()['error'] == 'utc_not_found')

        # --- task suggestions (fifth slice)
        ist = dt.timezone(dt.timedelta(hours=5, minutes=30))  # the spaces' time zone (default Asia/Kolkata)
        due_ask = dt.datetime.now(ist).date() + dt.timedelta(days=10)
        due_bill = dt.datetime.now(ist).date() + dt.timedelta(days=20)
        ask, bill = f'Hall {TAG}', f'Water bill {TAG}'
        family.send(demo1.address, ask, f'Hi, could you please book the community hall for the party by '
                                        f'{due_ask:%d/%m/%Y}? We need forty chairs.')
        family.send(demo1.address, bill, f'Your water bill of Rs 640 is due on {due_bill:%d-%m-%Y}. Pay before the due '
                                         f'date to avoid a late fee.')
        step('a mail with a request and a date, and a bill mail, sent family -> demo1', True)
        family_person = fam['person']['id']

        def family_item(title):
            items = browser.get(f'utc/demo1/people/{family_person}/items')['items']
            return next((i for i in items if i['title'] == title), None)

        def in_thread(title):
            it = wait_for(f'the mail "{title}" is in the index', lambda: family_item(title))
            if it['folder'] == 'junk':  # on the test system mail between spaces is judged spam
                it = browser.post(f"utc/demo1/items/{it['id']}/not-junk").json()
            return it
        ask_item, bill_item = in_thread(ask), in_thread(bill)
        sug = ask_item['suggestion'] or {}
        step(f"the request mail carries a suggestion: request, due {due_ask} ({sug.get('due')}), titled by the sentence "
             f"that asks", sug.get('state') == 'suggested' and sug.get('kind') == 'request'
             and sug.get('due') == due_ask.isoformat() and sug.get('title', '').startswith('Could you please book')
             and {'kind': 'request', 'text': 'could you please book'} in sug.get('reason', []))
        sug = bill_item['suggestion'] or {}
        step(f"the bill mail carries a suggestion: bill, due {due_bill} ({sug.get('due')}), titled by its subject",
             sug.get('state') == 'suggested' and sug.get('kind') == 'bill' and sug.get('due') == due_bill.isoformat()
             and sug.get('title') == bill)
        sent_day = dt.datetime.now(ist).date()
        demo2.say(room, f'Can you pick up the cake from the bakery tomorrow? {TAG}')
        otp = f'{int(TAG, 16) % 900000 + 100000}'
        demo2.say(room, f'{otp} is your OTP for login. Do not share it with anyone. Valid till tomorrow. {TAG}')

        def chat_items():
            items = browser.get(f"utc/demo1/people/{invite['person']['id']}/items")['items']
            cake = next((i for i in items if i['preview'].startswith('Can you pick up the cake') and TAG in i['preview']),
                        None)
            code = next((i for i in items if i['preview'].startswith(otp)), None)
            return (cake, code) if cake and code else None
        cake, code = wait_for("demo2's chat request and OTP message are in demo2's thread", chat_items)
        sug = cake['suggestion'] or {}
        tomorrow = sent_day + dt.timedelta(days=1)
        step(f"demo2's chat request carries a suggestion due tomorrow ({tomorrow}; {sug.get('due')})",
             sug.get('state') == 'suggested' and sug.get('due') == tomorrow.isoformat())
        step('the OTP-style chat message carries no suggestion', code['suggestion'] is None)
        listed = {i['id'] for i in browser.get('utc/demo1/suggestions')['items']}
        step('"Suggested tasks" lists the three open suggestions', {ask_item['id'], bill_item['id'], cake['id']} <= listed
             and code['id'] not in listed)
        sug = ask_item['suggestion']
        r = browser.post(f"utc/demo1/items/{ask_item['id']}/task", {'title': sug['title'], 'due': sug['due']})
        made = r.json().get('task') or {}
        step('Make on the suggestion makes the task with the suggested title and due date',
             r.status_code == 200 and r.json()['created'] and made['title'] == sug['title']
             and (made['due'] or '').startswith(due_ask.isoformat()))
        seen = tester.get(f"/tasks/{made['id']}").json()
        step("the task is in demo1's Vikunja with that due date", seen.get('title') == sug['title']
             and str(seen.get('due_date', '')).startswith(due_ask.isoformat()))
        after = family_item(ask)['suggestion']
        step('the suggestion is marked made and linked to the task', after['state'] == 'made' and after['task_id'])
        r = browser.post(f"utc/demo1/items/{ask_item['id']}/suggestion/dismiss")
        step('dismissing a suggestion already made is refused (utc_suggestion_made)',
             r.status_code == 409 and r.json()['error'] == 'utc_suggestion_made')
        r = browser.post(f"utc/demo1/items/{cake['id']}/suggestion/dismiss")
        again = browser.post(f"utc/demo1/items/{cake['id']}/suggestion/dismiss")
        step('Dismiss on the chat suggestion: dismissed, and dismissing again changes nothing',
             r.status_code == 200 and r.json()['suggestion']['state'] == 'dismissed' and again.status_code == 200)
        browser.post(f"utc/demo1/items/{bill_item['id']}/suggestion/dismiss")
        listed = {i['id'] for i in browser.get('utc/demo1/suggestions')['items']}
        step('dismissed and made suggestions leave "Suggested tasks"',
             not listed & {ask_item['id'], bill_item['id'], cake['id']})
        r = browser.post(f"utc/demo1/items/{code['id']}/suggestion/dismiss")
        step('dismissing on a message without a suggestion is refused (utc_suggestion_not_found)',
             r.status_code == 404 and r.json()['error'] == 'utc_suggestion_not_found')

        # --- attachments as links (third slice)
        apps = SpaceApps('demo1')
        photo, document = png(f'flyp-e2e-{TAG}'), pdf(f'Flyp test document {TAG}')
        family.send(demo1.address, f'Photos {TAG}', 'The beach photo and the booking.',
                    [(f'beach-{TAG}.png', 'image/png', photo), (f'booking-{TAG}.pdf', 'application/pdf', document)])
        step('mail with a photo and a PDF sent family -> demo1', True)

        def with_files():
            for where in ('contacts', 'junk', 'requests'):
                got = request_from(family.address, where=(where,))
                if got and got['last']['title'] == f'Photos {TAG}':
                    return got
            return None
        mail = wait_for('the mail with attachments is in the index', with_files)
        if mail['last']['folder'] == 'junk':
            browser.post(f"utc/demo1/items/{mail['last']['id']}/not-junk")
        elif mail['last']['folder'] == 'requests':
            browser.post(f"utc/demo1/people/{mail['person']['id']}/accept")
        step(f"the mail with attachments is in family's thread (it came in as {mail['last']['folder']})", True)

        def filed(item_title, count):
            items = browser.get(f"utc/demo1/people/{mail['person']['id']}/items")['items']
            it = next((i for i in items if i['title'] == item_title), None)
            if it and len(it['attachments']) == count and all(a['state'] == 'filed' for a in it['attachments']):
                return it
            return None
        it = wait_for('both attachments are filed', lambda: filed(f'Photos {TAG}', 2), 240)
        kinds = {a['kind']: a for a in it['attachments']}
        step('the photo is filed in Nextcloud and the PDF in Paperless, each item keeps a link', set(kinds) == {
            'photo', 'document'} and kinds['photo']['target'] == 'nextcloud' and kinds['document']['target'] ==
             'paperless' and kinds['photo']['link'].startswith(f'https://files-demo1.{DOMAIN}/f/') and
             kinds['document']['link'].startswith(f'https://docs-demo1.{DOMAIN}/documents/'))
        month = time.strftime('%Y/%m', time.gmtime())
        in_photos = [n for n in apps.files_in(f'Photos/From messages/{month}') if n.startswith(f'beach-{TAG} (')]
        step(f'the photo is in demo1\'s Nextcloud under Photos/From messages/{month}', len(in_photos) == 1)
        step("the PDF is one document in demo1's Paperless", apps.documents_with(document) == 1)

        from sqlalchemy import delete, func, select

        from flyp_api.models import UtcAttachment, UtcCursor
        db(lambda: delete(UtcCursor).where(UtcCursor.space == 'demo1', UtcCursor.source == 'jmap'))
        time.sleep(75)  # two mail rounds and two filing rounds
        rows = db(lambda: select(func.count()).select_from(UtcAttachment).where(UtcAttachment.space == 'demo1',
                                                                                  UtcAttachment.name.contains(TAG)))
        again = [n for n in apps.files_in(f'Photos/From messages/{month}') if n.startswith(f'beach-{TAG} (')]
        step('mail taken in again from the start: no new attachment, file or document (idempotent)',
             rows[0][0] == 2 and len(again) == 1 and apps.documents_with(document) == 1)
        from flyp_api.models import UtcItem, UtcItemSuggestion
        states = sorted(s for (s,) in db(lambda: select(UtcItemSuggestion.state).join(
            UtcItem, UtcItem.id == UtcItemSuggestion.item_id).where(
            UtcItem.space == 'demo1', UtcItem.title.in_([ask, bill]))))
        step(f'the suggestions on the mails taken in again: one each, still made and dismissed ({states})',
             states == ['dismissed', 'made'])

        chat_photo = png(f'flyp-e2e-chat-{TAG}')
        demo2.send_image(room, f'snap-{TAG}.png', chat_photo)

        def chat_filed():
            items = browser.get(f"utc/demo1/people/{invite['person']['id']}/items")['items']
            it = next((i for i in items if i['attachments'] and i['attachments'][0]['name'] == f'snap-{TAG}.png'),
                      None)
            return it if it and it['attachments'][0]['state'] == 'filed' else None
        it = wait_for("demo2's chat photo is filed", chat_filed)
        step("demo2's chat photo is filed in demo1's Nextcloud, linked from the chat item",
             it['attachments'][0]['target'] == 'nextcloud' and it['attachments'][0]['link'].startswith('https://'))

        # --- documents and paper mail (sixth slice)
        r = apps.paperless('GET', '/api/groups/', params={'name__iexact': 'Flyp space owners'})
        groups = r.json()['results'] if r.status_code == 200 else []
        step("the owners' group \"Flyp space owners\" is in demo1's Paperless, with document permissions only",
             len(groups) == 1 and 'view_document' in groups[0]['permissions']
             and not any(p.endswith('_user') or p.endswith('_group') for p in groups[0]['permissions']))
        group = groups[0]['id']
        filed_id = int(kinds['document']['link'].rstrip('/').split('/')[-2])
        doc = apps.paperless('GET', f'/api/documents/{filed_id}/', params={'full_perms': 'true'}).json()
        step('the PDF the UTC filed has no owner and is shared (view, change) with the owners\' group',
             doc['owner'] is None and group in doc['permissions']['view']['groups']
             and group in doc['permissions']['change']['groups'])
        owner = apps.paperless('GET', '/api/users/', params={'username__iexact': 'demo1'}).json()['results']
        if owner:
            step("demo1's own Paperless account is in the owners' group", group in owner[0]['groups'])
        else:
            step("demo1 has not signed in to Paperless yet (no account): the group waits for it", True)
        # A reader in the group, for this check only (never an owner's name), sees the filed document.
        reader, reader_secret = f'flyp-e2e-reader-{TAG}', uuid.uuid4().hex + uuid.uuid4().hex
        r = apps.paperless('POST', '/api/users/', json={'username': reader, 'password': reader_secret,
                                                         'groups': [group]})
        reader_id = r.json().get('id') if r.status_code in (200, 201) else None
        try:
            as_reader = httpx.Client(auth=(reader, reader_secret), timeout=30, headers=apps.docs.headers)
            seen = as_reader.get(f'http://flyp-space-demo1-paperless:8000/api/documents/{filed_id}/')
            step(f'a reader in the owners\' group sees the filed PDF in Paperless (status {seen.status_code})',
                 reader_id is not None and seen.status_code == 200 and seen.json()['id'] == filed_id)
        finally:
            if reader_id is not None:
                apps.paperless('DELETE', f'/api/users/{reader_id}/')
        family_card = browser.get(f'utc/demo1/people/{family_person}')
        due_letter = dt.datetime.now(ist).date() + dt.timedelta(days=12)
        letter = pdf(['ELECTRICITY BOARD', f'Meter number M{TAG}', 'Electricity bill for this month',
                      'Amount due: Rs 1,234.00', f'Please pay by {due_letter:%d/%m/%Y} to avoid a late fee.'])
        stray = pdf([f'A page without a sender S{TAG}', 'Nothing to do here.'])
        correspondent = apps.named('correspondents', family_card['name'])
        tag = apps.named('tags', f'Trip {TAG}')
        letter_id = apps.scan(f'letter-{TAG}.pdf', letter, f'Electricity bill {TAG}', correspondent, (tag,))
        stray_id = apps.scan(f'stray-{TAG}.pdf', stray, f'Stray page {TAG}')
        step(f'a bill letter (correspondent {family_card["name"]!r}, tag "Trip {TAG}") and a page without a '
             f'correspondent scanned into demo1\'s Paperless (documents {letter_id} and {stray_id})', True)

        def document_item():
            items = browser.get(f'utc/demo1/people/{family_person}/items')['items']
            return next((i for i in items if (i.get('document') or {}).get('id') == letter_id), None)
        it = wait_for("the letter is in family's thread in demo1", document_item, 360)
        step("the letter is in the thread of its correspondent's card (family), as a document with a link to Paperless",
             it['channel'] == 'document' and it['kind'] == 'document' and it['folder'] == 'inbox'
             and it['document']['link'] == f'https://docs-demo1.{DOMAIN}/documents/{letter_id}/details'
             and it['can_reply'] is False)
        sug = it['suggestion'] or {}
        step(f"the letter carries a bill suggestion due {due_letter} ({sug.get('due')}), titled by its title",
             sug.get('state') == 'suggested' and sug.get('kind') == 'bill' and sug.get('due') == due_letter.isoformat()
             and sug.get('title') == f'Electricity bill {TAG}')
        step(f'the letter joined the subject "Trip {TAG}" by its Paperless tag',
             any(x['name'] == f'Trip {TAG}' for x in it['subjects']))
        found = browser.c.get('/api/utc/demo1/search', params={'q': f'M{TAG}'}).json().get('items', [])
        step("search finds the letter by a word only in its scanned text", [x['id'] for x in found] == [it['id']])
        unsorted = wait_for('the page without a correspondent is in Unsorted', lambda: next(
            (i for i in browser.get('utc/demo1/documents/unsorted')['items']
             if (i.get('document') or {}).get('id') == stray_id), None))
        step('the page without a correspondent waits in Unsorted', unsorted['person'] is None)
        r = browser.post(f"utc/demo1/items/{unsorted['id']}/person", {'person_id': family_person})
        step('setting the person on the page moves it to that thread', r.status_code == 200
             and r.json()['folder'] == 'inbox' and r.json()['person']['id'] == family_person)
        r = browser.post(f"utc/demo1/items/{fam['last']['id']}/person", {'person_id': family_person})
        step('setting a person on a mail is refused (utc_person_not_possible)',
             r.status_code == 409 and r.json()['error'] == 'utc_person_not_possible')
        r = browser.post(f"utc/demo1/items/{it['id']}/task", {'title': '', 'due': sug.get('due')})
        step('Make on the letter\'s suggestion makes the task in demo1\'s Vikunja',
             r.status_code == 200 and r.json()['task']['title'] == f'Electricity bill {TAG}')
        from flyp_api.models import UtcDocument
        db(lambda: delete(UtcCursor).where(UtcCursor.space == 'demo1', UtcCursor.source == 'paperless'))
        time.sleep(150)  # at least one full document round from the start
        rows = db(lambda: select(UtcDocument.document_id).where(UtcDocument.space == 'demo1', UtcDocument.document_id
                                                                .in_([letter_id, stray_id, filed_id])))
        again = browser.get(f'utc/demo1/people/{family_person}/items')['items']
        step(f'documents read again from the start: one item each, none for the PDF filed from the mail '
             f'({sorted(d for (d,) in rows)})', sorted(d for (d,) in rows) == sorted([letter_id, stray_id])
             and sum(1 for i in again if (i.get('document') or {}).get('id') in (letter_id, stray_id)) == 2
             and next(i for i in again if i['id'] == it['id'])['suggestion']['state'] == 'made')

        step('mail demo1 -> family sent through the front', demo1.send(family.address, f'Groceries {TAG}', 'Milk'))
        wait_for('mail arrived in family', lambda: family.has(f'Groceries {TAG}', demo1.address))
        step('mail arrived in the family mailbox', True)
        family_side = wait_for('the family space indexed demo1 (as mail)', lambda: request_from(
            demo1.address, 'family', ('requests', 'contacts')))
        step('the family space indexed the mail from demo1', family_side['last']['channel'] == 'mail')
        # The family space may know demo1 from an earlier run (the step above then finds an older mail): wait until
        # this run's mail is taken in there.
        wait_for("this run's mail is in the family space's index", lambda: browser.c.get(
            '/api/utc/family/search', params={'q': f'Groceries {TAG}'}).json().get('items'))
        theirs = browser.c.get('/api/utc/family/search', params={'q': f'Groceries {TAG}'})
        mine = browser.c.get('/api/utc/demo1/search', params={'q': f'Groceries {TAG}'})
        found = (theirs.status_code, len(theirs.json().get('items', [])), mine.status_code,
                 len(mine.json().get('items', [])))
        step(f"search in family finds the family-only mail; the same search in demo1 does not (one space at a time; "
             f"status and items: {found})", found == (200, 1, 200, 0))
    finally:
        remove_api_user('demo1')
        print('cleanup: Flyp API user demo1 removed (its name is free again)')


if __name__ == '__main__':
    main()

