"""Attachments as links: what arrives by mail or chat is filed into the space's own apps; the index keeps a link.

Rules (docs/guides/unified-threaded-communication.md, "Attachments"):

* Neither the phone nor the app keeps files. A photo or video goes to the space's Nextcloud, under
  `Photos/From messages/<year>/<month>/` (Memories shows it with the rest of the photos); a PDF or plain-text document
  to the space's Paperless-ngx; anything else to Nextcloud under `Documents/From messages/<year>/<month>/`. The item
  keeps the name, type, size and a link.
* Only attachments of known people (and the space's own messages) are filed. An unknown sender's attachments wait
  until the person is accepted; junk and blocked senders' attachments are never fetched.
* Filing is idempotent: one row per item and part; the Nextcloud file name carries a short fingerprint of the
  message and part, so filing again writes the same file; Paperless is asked for a document with the same checksum
  before anything is uploaded.
* Inline images of a mail's layout (with a Content-ID, shown inside the text) are not attachments.
* Larger than `utc_attachment_max_mb`: not filed, the original stays in its mail or chat.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
from dataclasses import dataclass
from html import unescape
from urllib.parse import quote, urlparse

import httpx
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from .. import logs
from ..models import (ATTACHMENT_FAILED, ATTACHMENT_FILED, ATTACHMENT_PROCESSING, ATTACHMENT_SKIPPED,
                      ATTACHMENT_WAITING, FOLDER_INBOX, UtcAttachment, UtcItem, now)

KIND_PHOTO, KIND_DOCUMENT, KIND_FILE = 'photo', 'document', 'file'
DOCUMENT_TYPES = {'application/pdf', 'text/plain'}
MEDIA_MSGTYPES = {'m.image': 'image/', 'm.video': 'video/', 'm.audio': 'audio/', 'm.file': ''}
MAX_ATTEMPTS = 5
BATCH = 20
PHOTOS_FOLDER = 'Photos/From messages'
FILES_FOLDER = 'Documents/From messages'


class FilingError(Exception):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


@dataclass
class NewAttachment:
    part: str
    name: str
    media_type: str
    size: int
    source_ref: str  # JSON: {"blob": ...} for mail, {"mxc": ..., ["key", "iv", "sha256"]} for chat


# ---------------------------------------------------------------------------------------------------- taking in
def classify(media_type: str, name: str = '') -> str:
    media_type = (media_type or '').lower().split(';')[0].strip()
    if media_type.startswith(('image/', 'video/')):
        return KIND_PHOTO
    if media_type in DOCUMENT_TYPES or (not media_type or media_type == 'application/octet-stream') and \
            name.lower().endswith('.pdf'):
        return KIND_DOCUMENT
    return KIND_FILE


def mail_attachments(email: dict) -> list[NewAttachment]:
    """A JMAP Email's attachments (RFC 8621 `attachments`), without the inline images of its layout."""
    found = []
    for part in email.get('attachments') or []:
        if not part.get('blobId'):
            continue
        if (part.get('disposition') or '').lower() == 'inline' and part.get('cid'):
            continue  # a logo or picture shown inside the mail's text
        name = clean_file_name(part.get('name') or '') or 'attachment'
        found.append(NewAttachment(part=str(part.get('partId') or part['blobId']), name=name,
                                   media_type=(part.get('type') or 'application/octet-stream').lower(),
                                   size=int(part.get('size') or 0),
                                   source_ref=json.dumps({'blob': part['blobId']})))
    return found


def mail_text(email: dict) -> str:
    """The mail's text for search: its text body parts (HTML reduced to words)."""
    values = email.get('bodyValues') or {}
    out = []
    for part in email.get('textBody') or []:
        value = (values.get(part.get('partId')) or {}).get('value') or ''
        if (part.get('type') or '').lower() == 'text/html':
            value = unescape(re.sub(r'<(script|style)\b.*?</\1>|<[^>]+>', ' ', value, flags=re.S | re.I))
        out.append(value)
    return ' '.join(out)


def chat_attachment(event_id: str, content: dict) -> NewAttachment | None:
    """A Matrix media message (m.image, m.video, m.audio, m.file), plain (`url`) or encrypted (`file`)."""
    msgtype = content.get('msgtype')
    if msgtype not in MEDIA_MSGTYPES:
        return None
    info = content.get('info') if isinstance(content.get('info'), dict) else {}
    encrypted = content.get('file') if isinstance(content.get('file'), dict) else None
    if encrypted:
        key = (encrypted.get('key') or {}).get('k')
        if not (encrypted.get('url') and key and encrypted.get('iv')):
            return None
        ref = {'mxc': encrypted['url'], 'key': key, 'iv': encrypted['iv'],
               'sha256': (encrypted.get('hashes') or {}).get('sha256', '')}
    elif isinstance(content.get('url'), str) and content['url'].startswith('mxc://'):
        ref = {'mxc': content['url']}
    else:
        return None
    name = clean_file_name(content.get('filename') or content.get('body') or '') or 'attachment'
    media_type = (info.get('mimetype') or '').lower() or (MEDIA_MSGTYPES[msgtype] + '*' if MEDIA_MSGTYPES[msgtype]
                                                           else 'application/octet-stream')
    if media_type.endswith('/*'):
        media_type = media_type[:-1] + guess_subtype(name)
    return NewAttachment(part=event_id, name=name, media_type=media_type, size=int(info.get('size') or 0),
                         source_ref=json.dumps(ref))


def guess_subtype(name: str) -> str:
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    return {'jpg': 'jpeg', 'jpeg': 'jpeg', 'png': 'png', 'gif': 'gif', 'webp': 'webp', 'mp4': 'mp4',
            'ogg': 'ogg', 'mp3': 'mpeg'}.get(ext, 'octet-stream')


def clean_file_name(name: str) -> str:
    name = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]+', ' ', name or '')
    name = re.sub(r'^[\s.]+', '', re.sub(r'\s+', ' ', name)).strip()  # no hidden or '..' names
    if len(name) > 120:
        stem, dot, ext = name.rpartition('.')
        name = (stem[:110] + dot + ext[:9]) if dot and len(ext) <= 9 else name[:120]
    return name


def stored_name(item: UtcItem, att: UtcAttachment) -> str:
    """The file's name in Nextcloud: its own name with a fingerprint of the message and part, the same every time."""
    mark = hashlib.sha256(f'{item.source}:{item.source_id}:{att.part}'.encode()).hexdigest()[:8]
    stem, dot, ext = att.name.rpartition('.')
    return f'{stem} ({mark}).{ext}' if dot and stem else f'{att.name} ({mark})'


# ---------------------------------------------------------------------------------------------------- Matrix media
def unpadded_b64decode(value: str, urlsafe: bool = False) -> bytes:
    value = value + '=' * (-len(value) % 4)
    return base64.urlsafe_b64decode(value) if urlsafe else base64.b64decode(value)


def decrypt_media(data: bytes, key_jwk_k: str, iv: str, sha256: str) -> bytes:
    """Decrypt an encrypted Matrix attachment (AES-256-CTR; the hash is of the ciphertext)."""
    if sha256:
        digest = base64.b64encode(hashlib.sha256(data).digest()).decode().rstrip('=')
        if digest != sha256.rstrip('='):
            raise FilingError('hash_mismatch')
    key = unpadded_b64decode(key_jwk_k, urlsafe=True)
    counter = unpadded_b64decode(iv)
    if len(key) != 32 or len(counter) != 16:
        raise FilingError('bad_key')
    decryptor = Cipher(algorithms.AES(key), modes.CTR(counter)).decryptor()
    return decryptor.update(data) + decryptor.finalize()


async def read_limited(response: httpx.Response, max_bytes: int) -> bytes:
    data = bytearray()
    async for chunk in response.aiter_bytes():
        data += chunk
        if len(data) > max_bytes:
            raise FilingError('too_large')
    return bytes(data)


async def fetch_chat(http: httpx.AsyncClient, synapse_url: str, token: str, ref: dict, max_bytes: int) -> bytes:
    m = re.match(r'^mxc://([^/]+)/([A-Za-z0-9_-]+)$', ref.get('mxc', ''))
    if not m:
        raise FilingError('bad_media_address')
    url = f'{synapse_url}/_matrix/client/v1/media/download/{quote(m[1], safe="")}/{quote(m[2], safe="")}'
    async with http.stream('GET', url, headers={'Authorization': 'Bearer ' + token}) as r:
        if r.status_code == 404:
            raise FilingError('media_not_found')
        if r.status_code >= 400:
            raise FilingError(f'media_http_{r.status_code}')
        data = await read_limited(r, max_bytes)
    if ref.get('key'):
        data = decrypt_media(data, ref['key'], ref['iv'], ref.get('sha256', ''))
    return data


# ---------------------------------------------------------------------------------------------------- Nextcloud
def public_host(public_url: str) -> dict:
    """The app is called on the internal network but answers only to its public name (Nextcloud's trusted domains,
    Django's allowed hosts), so each call names it."""
    host = urlparse(public_url).netloc
    return {'Host': host} if host else {}


class Nextcloud:
    """WebDAV as the space's Nextcloud account (an app password issued for the UTC)."""

    def __init__(self, http: httpx.AsyncClient, url: str, public_url: str, login: tuple[str, str]):
        self.http, self.url, self.public_url = http, url, public_url
        self.user = login[0]
        self.auth = httpx.BasicAuth(*login)
        self.host = public_host(public_url) if public_url != url else {}
        self.made: set[str] = set()
        self.shared: set[tuple[str, str]] = set()

    def dav(self, path: str) -> str:
        return f'{self.url}/remote.php/dav/files/{quote(self.user, safe="")}/' + quote(path, safe='/')

    async def ensure_folder(self, path: str) -> None:
        parts = path.strip('/').split('/')
        for i in range(1, len(parts) + 1):
            sub = '/'.join(parts[:i])
            if sub in self.made:
                continue
            r = await self.http.request('MKCOL', self.dav(sub), auth=self.auth, headers=self.host)
            if r.status_code not in (201, 405):  # made, or there already
                raise FilingError(f'nextcloud_http_{r.status_code}')
            self.made.add(sub)

    async def file_id(self, path: str) -> str | None:
        body = ('<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">'
                '<d:prop><oc:fileid/></d:prop></d:propfind>')
        r = await self.http.request('PROPFIND', self.dav(path), auth=self.auth, content=body,
                                    headers={'Depth': '0', 'Content-Type': 'application/xml', **self.host})
        if r.status_code == 404:
            return None
        if r.status_code != 207:
            raise FilingError(f'nextcloud_http_{r.status_code}')
        m = re.search(r'<[a-z]+:fileid>(\d+)</[a-z]+:fileid>', r.text)
        return m[1] if m else None

    async def put(self, folder: str, name: str, data: bytes, media_type: str) -> str:
        """Store a file (once: an existing file of that name is kept) and return a link the owner opens."""
        await self.ensure_folder(folder)
        path = f'{folder}/{name}'
        found = await self.file_id(path)
        if found is None:
            r = await self.http.put(self.dav(path), auth=self.auth, content=data,
                                    headers={'Content-Type': media_type or 'application/octet-stream', **self.host})
            if r.status_code not in (201, 204):
                raise FilingError(f'nextcloud_http_{r.status_code}')
            found = await self.file_id(path)
        if found is None:
            raise FilingError('nextcloud_no_file_id')
        return f'{self.public_url}/f/{found}'

    async def share(self, folder: str, people: tuple[str, ...]) -> None:
        """A family space: its folders are shared with each owner (once; an existing share is kept)."""
        ocs = f'{self.url}/ocs/v2.php/apps/files_sharing/api/v1/shares'
        headers = {'OCS-APIRequest': 'true', 'Accept': 'application/json', **self.host}
        todo = [p for p in people if (folder, p) not in self.shared]
        if not todo:
            return
        r = await self.http.get(ocs, params={'path': '/' + folder, 'reshares': 'false'}, auth=self.auth,
                                headers=headers)
        have = set()
        if r.status_code == 200:
            have = {s.get('share_with') for s in (r.json().get('ocs') or {}).get('data') or []}
        for person in todo:
            if person not in have:
                r = await self.http.post(ocs, data={'path': '/' + folder, 'shareType': '0', 'shareWith': person,
                                                    'permissions': '31'}, auth=self.auth, headers=headers)
                if r.status_code != 200:
                    logs.event('utc_share_failed', logging.WARNING, code=f'nextcloud_http_{r.status_code}')
                    continue
            self.shared.add((folder, person))


# ---------------------------------------------------------------------------------------------------- Paperless
def checksums(data: bytes) -> list[str]:
    """Paperless's duplicate check: SHA-256 of the original (3.x), MD5 in 2.x."""
    return [hashlib.sha256(data).hexdigest(), hashlib.md5(data).hexdigest()]  # noqa: S324 - not a security use


def task_outcome(row: dict) -> tuple[str, str | None, str]:
    """Read a Paperless task in either shape: 2.x (`SUCCESS`, `related_document`, `result`) or 3.x (`success`,
    `related_document_ids`, `result_data.document_id`)."""
    status = str(row.get('status') or 'PENDING').upper()
    result = row.get('result_data') if isinstance(row.get('result_data'), dict) else {}
    ids = row.get('related_document_ids') or []
    doc = row.get('related_document') or (ids[0] if ids else None) or result.get('document_id')
    return status, str(doc) if doc is not None else None, str(row.get('result') or result or '')


class Paperless:
    """The space's Paperless-ngx API (its administrator account)."""

    def __init__(self, http: httpx.AsyncClient, url: str, public_url: str, login: tuple[str, str]):
        self.http, self.url, self.public_url = http, url, public_url
        self.auth = httpx.BasicAuth(*login)
        self.headers = {'Accept': 'application/json', **(public_host(public_url) if public_url != url else {})}

    def link(self, doc_id: int | str) -> str:
        return f'{self.public_url}/documents/{doc_id}/details'

    async def _json(self, method: str, path: str, **kw):
        r = await self.http.request(method, self.url + path, auth=self.auth, headers=self.headers, **kw)
        if r.status_code >= 400:
            raise FilingError(f'paperless_http_{r.status_code}')
        return r.json()

    async def by_checksum(self, sums: list[str]) -> int | None:
        """A document whose original has one of these checksums (Paperless 3.x keeps SHA-256, 2.x MD5)."""
        for checksum in sums:
            found = await self._json('GET', '/api/documents/', params={'checksum__iexact': checksum, 'fields': 'id'})
            results = found.get('results') or []
            if results:
                return results[0]['id']
        return None

    async def upload(self, name: str, data: bytes, media_type: str) -> str:
        """Hand a document to Paperless; returns its task id (Paperless takes it in in the background)."""
        title = name.rsplit('.', 1)[0] if '.' in name else name
        task = await self._json('POST', '/api/documents/post_document/', files={
            'document': (name, data, media_type or 'application/octet-stream')}, data={'title': title[:128]})
        return str(task)

    async def task(self, task_id: str) -> tuple[str, str | None, str]:
        """(status, document id, result text) of a consume task."""
        found = await self._json('GET', '/api/tasks/', params={'task_id': task_id})
        rows = found if isinstance(found, list) else found.get('results') or []
        if not rows:
            return 'PENDING', None, ''
        return task_outcome(rows[0])

    async def unowned(self, doc_id: int | str) -> None:
        """Documents filed by the UTC belong to the space, not to the administrator account that uploaded them:
        every person who may open this space's Paperless sees them."""
        await self._json('PATCH', f'/api/documents/{doc_id}/', json={'owner': None})


# ---------------------------------------------------------------------------------------------------- the filer
class Filer:
    """Files one space's waiting attachments. All HTTP goes through `http` (tests give it a mock transport)."""

    def __init__(self, space, config, http: httpx.AsyncClient, jmap=None):
        self.space, self.config, self.http, self.jmap = space, config, http, jmap
        self.max_bytes = config.utc_attachment_max_mb * 1024 * 1024
        self.files = Nextcloud(http, space.files.url, space.files.public_url, space.files.login()) \
            if space.files else None
        self.docs = Paperless(http, space.docs.url, space.docs.public_url, space.docs.login()) if space.docs else None

    def target_for(self, att: UtcAttachment) -> str:
        if att.kind == KIND_DOCUMENT and self.docs:
            return 'paperless'
        return 'nextcloud' if self.files else ''

    async def fetch(self, item: UtcItem, att: UtcAttachment, ref: dict) -> bytes:
        if item.source == 'jmap':
            if self.jmap is None:
                raise FilingError('no_mail_source')
            from .jmap import JmapError
            try:
                return await self.jmap.download(ref['blob'], att.name, att.media_type, self.max_bytes)
            except JmapError as error:
                raise FilingError(error.kind) from None
        if not self.space.matrix:
            raise FilingError('no_chat_source')
        return await fetch_chat(self.http, self.space.matrix.url, self.space.matrix.token(), ref, self.max_bytes)

    async def file_one(self, item: UtcItem, att: UtcAttachment) -> None:
        if att.size and att.size > self.max_bytes:
            return self.finish(att, ATTACHMENT_SKIPPED, reason='too_large')
        target = self.target_for(att)
        if not target:
            return self.finish(att, ATTACHMENT_SKIPPED, reason='no_target')
        ref = json.loads(att.source_ref or '{}')
        data = await self.fetch(item, att, ref)
        att.size = len(data)
        if target == 'paperless':
            sums = checksums(data)
            found = await self.docs.by_checksum(sums)
            if found is not None:
                att.target = target
                return self.finish(att, ATTACHMENT_FILED, link=self.docs.link(found))
            att.task = await self.docs.upload(att.name, data, att.media_type)
            att.target, att.state = target, ATTACHMENT_PROCESSING
            att.source_ref = json.dumps({**ref, 'checksums': sums})
            return None
        sent = item.sent_at
        folder = f'{PHOTOS_FOLDER if att.kind == KIND_PHOTO else FILES_FOLDER}/{sent:%Y}/{sent:%m}'
        link = await self.files.put(folder, stored_name(item, att), data, att.media_type)
        if self.space.files.share_with:
            await self.files.share(PHOTOS_FOLDER if att.kind == KIND_PHOTO else FILES_FOLDER,
                                   self.space.files.share_with)
        att.target = target
        self.finish(att, ATTACHMENT_FILED, link=link)

    async def check_task(self, att: UtcAttachment) -> None:
        status, doc_id, result = await self.docs.task(att.task)
        if status == 'SUCCESS' and doc_id:
            try:
                await self.docs.unowned(doc_id)
            except FilingError as error:  # filed all the same; the administrator account stays its owner
                logs.event('utc_document_owner_kept', logging.WARNING, space=self.space.name, code=error.kind)
            return self.finish(att, ATTACHMENT_FILED, link=self.docs.link(doc_id))
        if status == 'FAILURE':
            sums = json.loads(att.source_ref or '{}').get('checksums') or []
            found = await self.docs.by_checksum(sums) if sums else None
            if found is not None:  # Paperless already had it ("duplicate")
                return self.finish(att, ATTACHMENT_FILED, link=self.docs.link(found))
            raise FilingError('paperless_refused')
        return None

    @staticmethod
    def finish(att: UtcAttachment, state: str, link: str = '', reason: str = '') -> None:
        att.state, att.link, att.reason = state, link, reason
        att.source_ref = ''  # the way to the original (and a chat file's key) is not kept once done
        att.task = ''
        if state == ATTACHMENT_FILED:
            att.filed_at = now()


async def file_once(factory: async_sessionmaker, config, space, http: httpx.AsyncClient, jmap=None) -> int:
    """One round for one space: file the waiting attachments of items in threads, and finish Paperless's tasks.
    Returns the number filed or given up in this round."""
    filer = Filer(space, config, http, jmap)
    done = 0
    async with factory() as s:
        rows = (await s.execute(
            select(UtcAttachment, UtcItem).join(UtcItem, UtcItem.id == UtcAttachment.item_id)
            .where(UtcAttachment.space == space.name, UtcItem.space == space.name,
                   UtcAttachment.state.in_((ATTACHMENT_WAITING, ATTACHMENT_PROCESSING)),
                   UtcItem.folder == FOLDER_INBOX)
            .order_by(UtcAttachment.created_at).limit(BATCH))).all()
        for att, item in rows:
            try:
                if att.state == ATTACHMENT_PROCESSING:
                    await filer.check_task(att)
                else:
                    await filer.file_one(item, att)
            except (FilingError, httpx.HTTPError, OSError, ValueError, KeyError) as error:
                att.attempts += 1
                att.reason = (getattr(error, 'kind', None) or type(error).__name__)[:64]
                if att.attempts >= MAX_ATTEMPTS or att.reason == 'too_large':
                    Filer.finish(att, ATTACHMENT_SKIPPED if att.reason == 'too_large' else ATTACHMENT_FAILED,
                                 reason=att.reason)
                logs.event('utc_attachment_failed', logging.WARNING, space=space.name, kind=att.kind,
                           code=att.reason, count=att.attempts)
            if att.state in (ATTACHMENT_FILED, ATTACHMENT_SKIPPED, ATTACHMENT_FAILED):
                done += 1
            await s.commit()
    if done:
        logs.event('utc_attachments_filed', space=space.name, count=done)
    return done
