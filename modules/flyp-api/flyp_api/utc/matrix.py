"""A thin Matrix client-server API client for the space's own device: sync, join, send.

End-to-end encrypted rooms are not read in this slice: no Python Matrix library passed the tool check (matrix-nio:
no release or commit in the last three months; the Rust SDK's crypto has no published Python package). Encrypted
messages are indexed as "encrypted, not readable yet" so nothing is silently missing; unencrypted and bridged rooms
(the WhatsApp and Telegram bridges run without encryption) are read in full.
"""
from __future__ import annotations

import json
import uuid
from urllib.parse import quote

import httpx

SYNC_FILTER = {
    'presence': {'not_types': ['*']},
    'account_data': {'not_types': ['*']},
    'room': {
        'timeline': {'limit': 50, 'types': ['m.room.message', 'm.room.encrypted', 'm.room.member']},
        'state': {'types': ['m.room.member', 'm.room.name', 'm.room.encryption'], 'lazy_load_members': False},
        'ephemeral': {'not_types': ['*']},
        'account_data': {'not_types': ['*']},
    },
}


class MatrixError(Exception):
    def __init__(self, kind: str, status: int = 0):
        super().__init__(kind)
        self.kind = kind
        self.status = status


class Matrix:
    def __init__(self, url: str, token: str, client: httpx.AsyncClient | None = None):
        self.url = url.rstrip('/')
        self.headers = {'Authorization': 'Bearer ' + token}
        self.http = client or httpx.AsyncClient(timeout=150)

    async def _request(self, method: str, path: str, **kw) -> dict:
        r = await self.http.request(method, self.url + path, headers=self.headers, **kw)
        if r.status_code in (401, 403):
            body = r.json() if r.headers.get('content-type', '').startswith('application/json') else {}
            raise MatrixError(body.get('errcode', 'unauthorized'), r.status_code)
        if r.status_code >= 400:
            try:
                code = r.json().get('errcode', 'error')
            except ValueError:
                code = 'error'
            raise MatrixError(code, r.status_code)
        return r.json()

    async def whoami(self) -> str:
        return (await self._request('GET', '/_matrix/client/v3/account/whoami'))['user_id']

    async def sync(self, since: str | None, wait_seconds: int) -> dict:
        params = {'filter': json.dumps(SYNC_FILTER, separators=(',', ':')), 'timeout': str(wait_seconds * 1000)}
        if since:
            params['since'] = since
        return await self._request('GET', '/_matrix/client/v3/sync', params=params,
                                   timeout=wait_seconds + 30)

    async def join(self, room_id: str) -> None:
        await self._request('POST', f'/_matrix/client/v3/join/{quote(room_id, safe="")}', json={})

    async def send_text(self, room_id: str, text: str, reply_to: str = '') -> str:
        content: dict = {'msgtype': 'm.text', 'body': text}
        if reply_to:
            content['m.relates_to'] = {'m.in_reply_to': {'event_id': reply_to}}
        txn = uuid.uuid4().hex
        result = await self._request(
            'PUT', f'/_matrix/client/v3/rooms/{quote(room_id, safe="")}/send/m.room.message/{txn}', json=content)
        return result['event_id']

    async def close(self) -> None:
        await self.http.aclose()
