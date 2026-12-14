"""A thin JMAP client (RFC 8620 core, RFC 8621 mail) for one space's mail server: just what the UTC service needs.

JMAP is JSON over HTTP, so a few calls with httpx are enough (web client tool check, 14 December 2026: no JMAP
library for Python met the "one maintainer" point; jmapc is GPL-3.0).
"""
from __future__ import annotations

from typing import Any

import httpx

CORE = 'urn:ietf:params:jmap:core'
MAIL = 'urn:ietf:params:jmap:mail'
SUBMISSION = 'urn:ietf:params:jmap:submission'
CONTACTS = 'urn:ietf:params:jmap:contacts'

EMAIL_PROPERTIES = ['id', 'threadId', 'mailboxIds', 'keywords', 'from', 'to', 'cc', 'subject', 'receivedAt',
                    'sentAt', 'preview', 'messageId', 'inReplyTo', 'references']


class JmapError(Exception):
    def __init__(self, kind: str, detail: Any = None):
        super().__init__(kind)
        self.kind = kind
        self.detail = detail


class Jmap:
    def __init__(self, url: str, login: tuple[str, str], client: httpx.AsyncClient | None = None):
        self.url = url.rstrip('/')
        self.auth = httpx.BasicAuth(*login)
        self.http = client or httpx.AsyncClient(timeout=30)
        self.account_id: str | None = None
        self.api_url: str | None = None

    async def session(self) -> dict:
        r = await self.http.get(self.url + '/.well-known/jmap', auth=self.auth, follow_redirects=True)
        if r.status_code in (401, 403):
            raise JmapError('unauthorized')
        r.raise_for_status()
        data = r.json()
        self.account_id = data['primaryAccounts'][MAIL]
        # The server's own apiUrl names its public address; inside the network we call the same path here.
        self.api_url = self.url + '/jmap'
        return data

    async def calls(self, calls: list[list], using: tuple[str, ...] = (CORE, MAIL)) -> list[list]:
        if self.account_id is None:
            await self.session()
        r = await self.http.post(self.api_url, auth=self.auth, json={'using': list(using), 'methodCalls': calls})
        if r.status_code in (401, 403):
            raise JmapError('unauthorized')
        r.raise_for_status()
        return r.json()['methodResponses']

    async def call(self, method: str, arguments: dict, using: tuple[str, ...] = (CORE, MAIL)) -> dict:
        if self.account_id is None:
            await self.session()
        arguments = {'accountId': self.account_id, **arguments}
        name, result, _ = (await self.calls([[method, arguments, '0']], using))[0]
        if name == 'error':
            raise JmapError(result.get('type', 'error'), result)
        return result

    # ------------------------------------------------------------------------------------------------ reading
    async def mailboxes(self) -> dict[str, str]:
        """Mailbox id -> role (inbox, junk, sent, drafts, trash, or '')."""
        result = await self.call('Mailbox/get', {'ids': None, 'properties': ['id', 'role', 'name']})
        return {m['id']: (m.get('role') or '') for m in result['list']}

    async def emails(self, ids: list[str]) -> tuple[list[dict], str]:
        if not ids:
            return [], ''
        result = await self.call('Email/get', {'ids': ids, 'properties': EMAIL_PROPERTIES})
        return result['list'], result.get('state', '')

    async def recent(self, after_iso: str, limit: int = 500) -> tuple[list[dict], str]:
        """Mail received after a time, newest first, with the Email state to continue from."""
        if self.account_id is None:
            await self.session()
        responses = await self.calls([
            ['Email/query', {'accountId': self.account_id, 'filter': {'after': after_iso},
                             'sort': [{'property': 'receivedAt', 'isAscending': False}], 'limit': limit}, 'q'],
            ['Email/get', {'accountId': self.account_id, '#ids': {'resultOf': 'q', 'name': 'Email/query',
                                                                  'path': '/ids'},
                           'properties': EMAIL_PROPERTIES}, 'g']])
        for name, result, _ in responses:
            if name == 'error':
                raise JmapError(result.get('type', 'error'), result)
        got = responses[1][1]
        return got['list'], got.get('state', '')

    async def changes(self, since: str) -> tuple[list[str], list[str], str, bool]:
        """(created or updated ids, destroyed ids, new state, more to come)."""
        result = await self.call('Email/changes', {'sinceState': since, 'maxChanges': 500})
        return (result.get('created', []) + result.get('updated', []), result.get('destroyed', []),
                result['newState'], bool(result.get('hasMoreChanges')))

    async def contact_addresses(self) -> tuple[set[str], str]:
        """Every mail address in the space's address books, and the ContactCard state."""
        try:
            result = await self.call('ContactCard/get', {'ids': None, 'properties': ['id', 'emails', 'name']},
                                     using=(CORE, CONTACTS))
        except (JmapError, httpx.HTTPError):
            return set(), ''
        found = set()
        for card in result.get('list', []):
            for entry in (card.get('emails') or {}).values():
                if isinstance(entry, dict) and entry.get('address'):
                    found.add(entry['address'].strip().lower())
        return found, result.get('state', '')

    # ------------------------------------------------------------------------------------------------ sending
    async def send(self, sender: str, to: list[dict], subject: str, text: str, in_reply_to: str = '',
                   references: list[str] | None = None) -> str:
        """Create the message in Drafts, submit it, and on success move it to Sent. Returns the new email id."""
        if self.account_id is None:
            await self.session()
        boxes = await self.mailboxes()
        drafts = next((i for i, role in boxes.items() if role == 'drafts'), None)
        sent = next((i for i, role in boxes.items() if role == 'sent'), None)
        if drafts is None:
            raise JmapError('no_drafts_mailbox')
        identities = (await self.call('Identity/get', {'ids': None}, using=(CORE, MAIL, SUBMISSION)))['list']
        identity = next((i for i in identities if i.get('email', '').lower() == sender.lower()),
                        identities[0] if identities else None)
        if identity is None:
            created = await self.call('Identity/set', {'create': {'i': {'email': sender, 'name': ''}}},
                                      using=(CORE, MAIL, SUBMISSION))
            identity = created['created']['i']
        email = {'mailboxIds': {drafts: True}, 'keywords': {'$draft': True, '$seen': True},
                 'from': [{'email': sender}], 'to': to, 'subject': subject,
                 'bodyValues': {'b': {'value': text}}, 'textBody': [{'partId': 'b', 'type': 'text/plain'}]}
        if in_reply_to:
            email['inReplyTo'] = [in_reply_to]
            email['references'] = (references or []) + [in_reply_to]
        on_success = {'keywords/$draft': None}
        if sent:
            on_success.update({f'mailboxIds/{drafts}': None, f'mailboxIds/{sent}': True})
        responses = await self.calls([
            ['Email/set', {'accountId': self.account_id, 'create': {'e': email}}, 'e'],
            ['EmailSubmission/set', {'accountId': self.account_id,
                                     'create': {'s': {'identityId': identity['id'], 'emailId': '#e'}},
                                     'onSuccessUpdateEmail': {'#s': on_success}}, 's']],
            using=(CORE, MAIL, SUBMISSION))
        made = responses[0][1]
        if responses[0][0] == 'error' or 'e' not in (made.get('created') or {}):
            raise JmapError('not_created', made.get('notCreated'))
        submitted = responses[1][1]
        if responses[1][0] == 'error' or 's' not in (submitted.get('created') or {}):
            raise JmapError('not_submitted', submitted.get('notCreated') or submitted)
        return made['created']['e']['id']

    async def close(self) -> None:
        await self.http.aclose()
