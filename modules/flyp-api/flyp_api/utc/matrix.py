"""Matrix for the UTC: a thin client-server API client (sync, join, send) and a client of the encryption worker.

No Python Matrix library passed the tool check (matrix-nio: no release or commit in the last three months; the Rust
SDK's crypto has no published Python package). So a space whose `matrix.worker_url` is set is served by the Node.js
encryption worker (`modules/utc-matrix-crypto`, matrix-js-sdk with the Rust crypto): it is the space's Matrix device,
decrypts, hands events to the API's intake (`intake.py`) and sends replies, encrypted where the room is
(`WorkerMatrix`). Without a worker, `Matrix` syncs directly and encrypted messages are indexed as "not readable".
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path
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


class WorkerMatrix:
    """The same calls as `Matrix` (join, send_text, close), made through the space's encryption worker over the
    internal network. The worker encrypts in encrypted rooms. Authenticated with the internal secret."""

    def __init__(self, space: str, url: str, secret: str, client: httpx.AsyncClient | None = None):
        self.space = space
        self.url = url.rstrip('/')
        self.headers = {'Authorization': 'Bearer ' + secret}
        self.http = client or httpx.AsyncClient(timeout=60)

    @classmethod
    def from_files(cls, space: str, url: str, secret_file: str) -> 'WorkerMatrix':
        path = Path(secret_file) if secret_file else None
        return cls(space, url, path.read_text(encoding='utf-8').strip() if path and path.is_file() else '')

    async def _post(self, what: str, body: dict) -> dict:
        if self.headers['Authorization'] == 'Bearer ':
            raise MatrixError('utc_internal_secret_missing')
        r = await self.http.post(f'{self.url}/v1/spaces/{quote(self.space, safe="")}/{what}', json=body,
                                 headers=self.headers)
        if r.status_code >= 400:
            try:
                code = r.json().get('error', 'error')
            except ValueError:
                code = 'error'
            raise MatrixError(code, r.status_code)
        return r.json()

    async def join(self, room_id: str) -> None:
        await self._post('join', {'room_id': room_id})

    async def send_text(self, room_id: str, text: str, reply_to: str = '') -> str:
        return (await self._post('send', {'room_id': room_id, 'text': text, 'reply_to': reply_to}))['event_id']

    async def close(self) -> None:
        await self.http.aclose()
