"""In-memory stand-ins for a space's mail server (JMAP) and for Matrix, served through httpx's MockTransport, so the
UTC tests run the real clients against predictable answers."""
from __future__ import annotations

import json
import uuid

import httpx

ME = 'me@example.test'


class FakeMailServer:
    def __init__(self):
        self.boxes = {'mb-in': 'inbox', 'mb-junk': 'junk', 'mb-sent': 'sent', 'mb-drafts': 'drafts'}
        self.emails: dict[str, dict] = {}
        self.state = 0
        self.log: list[tuple[str, list[str], str]] = []  # (state, changed, destroyed) history
        self.history: list[tuple[int, list[str], list[str]]] = []
        self.contacts: list[str] = []
        self.sent: list[dict] = []
        self.logins: list[str] = []

    # --- building the mailbox
    def deliver(self, sender: str, name: str, subject: str, text: str, box: str = 'mb-in', to: str = ME,
                when: str = '2026-12-14T09:00:00Z', keywords: dict | None = None) -> str:
        email_id = 'e' + uuid.uuid4().hex[:8]
        self.emails[email_id] = {
            'id': email_id, 'threadId': 't-' + subject.lower().removeprefix('re: '), 'mailboxIds': {box: True},
            'keywords': keywords or {}, 'from': [{'email': sender, 'name': name}], 'to': [{'email': to}], 'cc': [],
            'subject': subject, 'receivedAt': when, 'sentAt': when, 'preview': text,
            'messageId': [f'<{email_id}@example.test>'], 'inReplyTo': None, 'references': None}
        self._changed([email_id], [])
        return email_id

    def move(self, email_id: str, box: str):
        self.emails[email_id]['mailboxIds'] = {box: True}
        self._changed([email_id], [])

    def destroy(self, email_id: str):
        del self.emails[email_id]
        self._changed([], [email_id])

    def _changed(self, changed, destroyed):
        self.state += 1
        self.history.append((self.state, changed, destroyed))

    # --- the protocol
    def handle(self, request: httpx.Request) -> httpx.Response:
        self.logins.append(request.headers.get('authorization', ''))
        if request.url.path == '/.well-known/jmap':
            return httpx.Response(200, json={'primaryAccounts': {'urn:ietf:params:jmap:mail': 'acc'},
                                             'apiUrl': 'https://public.example.test/jmap'})
        body = json.loads(request.content)
        out = []
        results: dict[str, dict] = {}
        for method, args, tag in body['methodCalls']:
            args = dict(args)
            for key in list(args):
                if key.startswith('#'):
                    ref = args.pop(key)
                    args[key[1:]] = results[ref['resultOf']]['ids']
            name, result = self.method(method, args)
            results[tag] = result
            out.append([name, result, tag])
        return httpx.Response(200, json={'methodResponses': out})

    def method(self, method: str, args: dict):
        if method == 'Mailbox/get':
            return method, {'list': [{'id': i, 'role': r, 'name': r} for i, r in self.boxes.items()]}
        if method == 'Email/query':
            ids = sorted((e for e in self.emails.values() if e['receivedAt'] > args['filter']['after']),
                         key=lambda e: e['receivedAt'], reverse=True)
            return method, {'ids': [e['id'] for e in ids][:args.get('limit', 500)]}
        if method == 'Email/get':
            return method, {'list': [self.emails[i] for i in args['ids'] if i in self.emails],
                            'state': str(self.state)}
        if method == 'Email/changes':
            since = int(args['sinceState'])
            changed, destroyed = [], []
            for state, c, d in self.history:
                if state > since:
                    changed += c
                    destroyed += d
            return method, {'created': [], 'updated': sorted(set(changed) - set(destroyed)),
                            'destroyed': destroyed, 'newState': str(self.state), 'hasMoreChanges': False}
        if method == 'ContactCard/get':
            return method, {'list': [{'id': f'c{i}', 'emails': {'e': {'address': a}}}
                                     for i, a in enumerate(self.contacts)], 'state': str(len(self.contacts))}
        if method == 'Identity/get':
            return method, {'list': [{'id': 'id1', 'email': ME}]}
        if method == 'Email/set':
            email = args['create']['e']
            email_id = 'e' + uuid.uuid4().hex[:8]
            self.sent.append(email)
            return method, {'created': {'e': {'id': email_id}}}
        if method == 'EmailSubmission/set':
            return method, {'created': {'s': {'id': 'sub1'}}}
        return 'error', {'type': 'unknownMethod'}

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)


class FakeMatrix:
    def __init__(self, me: str = '@me:chat.test'):
        self.me = me
        self.syncs: list[dict] = []
        self.sent: list[tuple[str, dict]] = []
        self.joined: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith('/account/whoami'):
            return httpx.Response(200, json={'user_id': self.me})
        if path.endswith('/sync'):
            data = self.syncs.pop(0) if self.syncs else {'next_batch': 'empty'}
            return httpx.Response(200, json=data)
        if '/join/' in path:
            self.joined.append(httpx.URL(str(request.url)).path.split('/join/')[1])
            return httpx.Response(200, json={'room_id': 'x'})
        if '/send/m.room.message/' in path:
            room = path.split('/rooms/')[1].split('/send/')[0]
            self.sent.append((room, json.loads(request.content)))
            return httpx.Response(200, json={'event_id': '$sent' + uuid.uuid4().hex[:6]})
        return httpx.Response(404, json={'errcode': 'M_NOT_FOUND'})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)


def member(user: str, name: str, membership: str = 'join', sender: str | None = None) -> dict:
    return {'type': 'm.room.member', 'state_key': user, 'sender': sender or user,
            'content': {'membership': membership, 'displayname': name}}


def message(event_id: str, sender: str, text: str, ts: int = 1_765_700_000_000) -> dict:
    return {'type': 'm.room.message', 'event_id': event_id, 'sender': sender, 'origin_server_ts': ts,
            'content': {'msgtype': 'm.text', 'body': text}}


def joined_room(state: list[dict], timeline: list[dict]) -> dict:
    return {'state': {'events': state}, 'timeline': {'events': timeline}}
