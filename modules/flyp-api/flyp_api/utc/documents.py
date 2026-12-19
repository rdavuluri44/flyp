"""Documents into threads: what the space keeps in its Paperless-ngx (scanned paper mail, uploads) becomes items, and
the space's owners can open what the UTC files there.

Rules (docs/guides/unified-threaded-communication.md, "Documents and paper mail"):

* Every document in the space's Paperless is an item (channel `document`), except the documents the UTC filed itself
  from a message: those stay attachments of their message, never a second item.
* A document goes to a person by its Paperless correspondent. The first time a correspondent is seen it is tied to
  the one card with the same name (letters and digits compared, as for "may be the same person"), or whose mail
  address is the correspondent's name; with no such card, or more than one, it gets a card of its own (named after
  the correspondent; "may be the same person" then offers the merge). The tie is a `correspondent` identity: moving
  it to another card (link) moves all that correspondent's documents. Without a correspondent the document waits in
  Unsorted until a person is set by hand (a `document` identity: the hand choice wins over a correspondent set later).
* A document joins a subject when one of its Paperless tags (not an inbox tag) or its document type has the same name
  as an existing subject. Subjects are never made from tags.
* In a family space only documents every owner may see in Paperless are taken in (no owner, owned by the
  administrator account, or shared with the owners' group); a document an owner keeps to themselves stays private.
* Text: the title and Paperless's text (OCR) are searched, cut like a message's text (`utc_search_text_chars`). Task
  suggestions read the text once, for documents added in the last `utc_first_import_days` days.
* Polled every `utc_documents_poll_seconds`: documents modified since the last round, then the list of ids, so a
  document deleted in Paperless leaves its thread.
* Owners: the group "Flyp space owners" (Paperless permissions to use documents, nothing about accounts or settings)
  is made in each space's Paperless; each owner's Paperless account joins it once it exists (it appears at the
  owner's first sign-in through authentik, named after their authentik username). The documents the UTC filed are
  shared (view, change) with the group, also those filed before this rule.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import uuid
from dataclasses import dataclass, field

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .. import logs
from ..models import (ATTACHMENT_FILED, FOLDER_UNSORTED, UtcAttachment, UtcCursor, UtcDocument,
                      UtcIdentity, UtcItem, UtcItemSubject, UtcPerson, UtcSubject, aware, now)
from . import index, suggest
from .attachments import FilingError, Paperless, document_id, owners_group

SOURCE = 'paperless'
CHANNEL = 'document'
KIND = 'document'
CORRESPONDENT = 'correspondent'   # identity kind: a Paperless correspondent (value: its id)
BY_HAND = 'document'              # identity kind: one document tied to a person by hand (value: the document id)
DOCUMENT_KINDS = (CORRESPONDENT, BY_HAND)


@dataclass
class Round:
    """What one round knows about the space's Paperless."""
    correspondents: dict[int, dict] = field(default_factory=dict)
    tags: dict[int, dict] = field(default_factory=dict)
    types: dict[int, dict] = field(default_factory=dict)
    filed: set[int] = field(default_factory=set)        # documents the UTC filed from messages
    group: int | None = None                             # the owners' group
    admin: int | None = None                             # the administrator account the UTC uses
    owners: dict[str, int] = field(default_factory=dict)  # owners with a Paperless account


# ---------------------------------------------------------------------------------------------------- owners
_members: dict[str, set[str]] = {}   # Paperless address -> owners already in the group (this process)
_shared: set[str] = set()            # Paperless addresses whose UTC-filed documents were shared (this process)


async def owner_access(docs: Paperless, space, filed: set[int], r: Round) -> None:
    """The owners' group, each owner's account in it once the account exists, and the UTC-filed documents shared with
    it (once per process; later filings are shared as they are filed)."""
    r.group = await owners_group(docs)
    found = await docs.user_id(space.docs.user)
    r.admin = found[0] if found else None
    done = _members.setdefault(docs.url, set())
    waiting = 0
    for owner in space.owners:
        account = await docs.user_id(owner)
        if account is None:
            waiting += 1
            continue
        r.owners[owner] = account[0]
        if owner not in done:
            if r.group not in account[1]:
                await docs.add_to_group(account[0], account[1], r.group)
                logs.event('utc_documents_owner_added', space=space.name)
            done.add(owner)
    if waiting:
        logs.event('utc_documents_owner_waiting', space=space.name, count=waiting)
    if docs.url not in _shared:
        await docs.grant(sorted(filed), r.group)
        _shared.add(docs.url)


def visible_to_all_owners(space, doc: dict, r: Round) -> bool:
    """In a family space a document is taken in only when every owner may see it in Paperless."""
    if space.kind != 'family' and len(space.owners) <= 1:
        return True
    owner = doc.get('owner')
    if owner is None or owner == r.admin:
        return True
    view = (doc.get('permissions') or {}).get('view') or {}
    if r.group is not None and r.group in (view.get('groups') or []):
        return True
    users = set(view.get('users') or []) | {owner}
    return bool(r.owners) and len(r.owners) == len(space.owners) and set(r.owners.values()) <= users


# ---------------------------------------------------------------------------------------------------- people
async def correspondent_identity(s: AsyncSession, space: str, cid: int, name: str) -> UtcIdentity:
    """The identity of a Paperless correspondent: found, or tied to the one card of the same name, or a new card."""
    value = str(cid)
    row = (await s.execute(select(UtcIdentity).where(UtcIdentity.space == space, UtcIdentity.kind == CORRESPONDENT,
                                                     UtcIdentity.value == value))).scalar_one_or_none()
    name = index.clean_name(name)
    if row is not None:
        if name and row.display_name != name:
            row.display_name = name
        return row
    match = await same_name(s, space, name)
    if match is None:
        return await index.identity(s, space, CORRESPONDENT, value, name, known=True)
    row = UtcIdentity(id=uuid.uuid4(), space=space, person_id=match.id, kind=CORRESPONDENT, value=value,
                      display_name=name)
    s.add(row)
    await s.flush()
    return row


async def same_name(s: AsyncSession, space: str, name: str) -> UtcPerson | None:
    """The one card whose name (or a name or mail address it has on a channel) is the correspondent's name."""
    key, address = index.name_key(name), name.strip().lower()
    if not key:
        return None
    found: set[uuid.UUID] = set()
    for person in (await s.execute(select(UtcPerson).where(UtcPerson.space == space))).scalars():
        if index.name_key(person.name) == key:
            found.add(person.id)
    for ident in (await s.execute(select(UtcIdentity).where(UtcIdentity.space == space,
                                                            UtcIdentity.kind.notin_(DOCUMENT_KINDS)))).scalars():
        if index.name_key(ident.display_name) == key or (ident.kind == 'email' and ident.value == address):
            found.add(ident.person_id)
    if len(found) != 1:
        return None
    return await s.get(UtcPerson, found.pop())


async def folder_of(s: AsyncSession, ident: UtcIdentity | None) -> str:
    if ident is None:
        return FOLDER_UNSORTED
    person = await s.get(UtcPerson, ident.person_id)
    return index.folder_for(person.state, False)


async def set_person(s: AsyncSession, item: UtcItem, person: UtcPerson) -> None:
    """Tie one document to a person by hand (from Unsorted, or away from its correspondent's card). Only this
    document moves; the person's own state (known, waiting, blocked) is not changed by it."""
    ident = (await s.execute(select(UtcIdentity).where(UtcIdentity.space == item.space, UtcIdentity.kind == BY_HAND,
                                                       UtcIdentity.value == item.source_id))).scalar_one_or_none()
    if ident is None:
        ident = UtcIdentity(id=uuid.uuid4(), space=item.space, person_id=person.id, kind=BY_HAND,
                            value=item.source_id, display_name='')
        s.add(ident)
    else:
        ident.person_id = person.id
    await s.flush()
    item.identity_id = ident.id
    item.folder = index.folder_for(person.state, False)
    doc = await s.get(UtcDocument, item.id)
    if doc is not None:
        doc.by_hand = True


# ---------------------------------------------------------------------------------------------------- one document
def parse_moment(value) -> dt.datetime | None:
    if not value:
        return None
    try:
        return aware(dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))).astimezone(dt.timezone.utc)
    except ValueError:
        return None


def parse_day(value) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


async def take_document(s: AsyncSession, space, doc: dict, r: Round, config, opts: suggest.Options | None,
                        docs: Paperless, clock=now) -> bool:
    """Add or update the item of one Paperless document. Returns True when something changed."""
    doc_id = int(doc['id'])
    row = (await s.execute(select(UtcDocument).where(UtcDocument.space == space.name,
                                                     UtcDocument.document_id == doc_id))).scalar_one_or_none()
    item = await s.get(UtcItem, row.item_id) if row else None
    if doc_id in r.filed or not visible_to_all_owners(space, doc, r):
        if item is not None:
            await s.delete(item)
            return True
        return False
    cid = doc.get('correspondent')
    correspondent = r.correspondents.get(int(cid), {}).get('name', '') if cid is not None else ''
    type_name = r.types.get(int(doc['document_type']), {}).get('name', '') if doc.get('document_type') else ''
    tag_rows = [r.tags[int(t)] for t in doc.get('tags') or [] if int(t) in r.tags]
    tag_names = sorted(t['name'] for t in tag_rows)
    content = doc.get('content') or ''
    title = (doc.get('title') or doc.get('original_file_name') or f'Document {doc_id}')[:300]
    file_name = (doc.get('original_file_name') or '')[:255]
    added = parse_moment(doc.get('added')) or clock()

    if row is not None and row.by_hand:
        ident = await s.get(UtcIdentity, item.identity_id) if item.identity_id else None
    elif cid is not None:
        ident = await correspondent_identity(s, space.name, int(cid), correspondent)
    else:
        ident = None
    folder = await folder_of(s, ident)
    body = index.search_text(content, [file_name], config.utc_search_text_chars)
    preview = index.short(content, config.utc_preview_chars)
    created = item is None
    changed = created or row.modified != str(doc.get('modified') or '')[:64]
    if item is None:
        item = UtcItem(id=uuid.uuid4(), space=space.name, source=SOURCE, source_id=str(doc_id), source_thread='',
                       message_id='', channel=CHANNEL, kind=KIND, direction='in', sent_at=added, spam=False,
                       identity_id=ident.id if ident else None, title=title, folder=folder)
        s.add(item)
        await s.flush()  # the item first: the document row refers to it
        row = UtcDocument(item_id=item.id, space=space.name, document_id=doc_id, by_hand=False)
        s.add(row)
    item.identity_id = ident.id if ident else None
    item.sender_name = index.clean_name(correspondent)
    item.title, item.preview, item.body, item.folder = title, preview, body, folder
    row.link = docs.link(doc_id)
    row.file_name, row.media_type = file_name, (doc.get('mime_type') or '')[:128]
    row.document_date = parse_day(doc.get('created'))
    row.correspondent_id = int(cid) if cid is not None else None
    row.correspondent, row.document_type = correspondent[:128], type_name[:128]
    row.paperless_tags = json.dumps(tag_names)
    row.modified = str(doc.get('modified') or '')[:64]
    await s.flush()
    await into_subjects(s, space.name, item, [t['name'] for t in tag_rows if not t.get('is_inbox_tag')] +
                        ([type_name] if type_name else []))
    recent = aware(added) >= clock() - dt.timedelta(days=config.utc_first_import_days)
    if recent and folder != 'blocked':
        await suggest.consider(s, item, content, opts)
    return changed


async def into_subjects(s: AsyncSession, space: str, item: UtcItem, names: list[str]) -> None:
    keys = {index.name_key(n) for n in names} - {''}
    if not keys:
        return
    for subj in (await s.execute(select(UtcSubject).where(UtcSubject.space == space))).scalars():
        if index.name_key(subj.name) in keys and await s.get(UtcItemSubject, (item.id, subj.id)) is None:
            s.add(UtcItemSubject(item_id=item.id, subject_id=subj.id))


async def forget_missing(s: AsyncSession, space: str, present: set[int]) -> int:
    """Items of documents no longer in Paperless (deleted there) are removed."""
    rows = (await s.execute(select(UtcDocument).where(UtcDocument.space == space))).scalars().all()
    gone = [r.item_id for r in rows if r.document_id not in present]
    if gone:
        await s.execute(delete(UtcItem).where(UtcItem.id.in_(gone)))
    return len(gone)


async def filed_by_utc(s: AsyncSession, space: str) -> set[int]:
    links = (await s.execute(select(UtcAttachment.link).where(
        UtcAttachment.space == space, UtcAttachment.target == 'paperless', UtcAttachment.state == ATTACHMENT_FILED))
             ).scalars()
    return {d for d in (document_id(link) for link in links) if d is not None}


# ---------------------------------------------------------------------------------------------------- one round
DOCUMENT_FIELDS = ('id,title,content,correspondent,document_type,tags,created,added,modified,original_file_name,'
                   'mime_type,owner,permissions')


async def documents_once(factory: async_sessionmaker, config, space, http: httpx.AsyncClient, clock=now) -> int:
    """One round for one space: owners' access, then the documents modified since the last round, then deletions.
    Returns the number of items added, changed or removed."""
    docs = Paperless(http, space.docs.url, space.docs.public_url, space.docs.login())
    r = Round()
    async with factory() as s:
        r.filed = await filed_by_utc(s, space.name)
    try:
        await owner_access(docs, space, r.filed, r)
    except FilingError as error:  # the documents still come in; access is tried again next round
        logs.event('utc_documents_access_failed', logging.WARNING, space=space.name, code=error.kind)
    r.correspondents = await docs.names('correspondents')
    r.tags = await docs.names('tags')
    r.types = await docs.names('document_types')
    opts = suggest.options(config, space)
    count = 0
    async with factory() as s:
        state = await s.get(UtcCursor, (space.name, SOURCE))
        if state is None:
            state = UtcCursor(space=space.name, source=SOURCE, value='')
            s.add(state)
        params = {'ordering': 'modified', 'fields': DOCUMENT_FIELDS, 'full_perms': 'true'}
        if state.value:
            params['modified__gte'] = state.value
        last = state.value
        async for doc in docs.pages('/api/documents/', params):
            if await take_document(s, space, doc, r, config, opts, docs, clock):
                count += 1
            moment = parse_moment(doc.get('modified'))
            if moment is not None and (not last or moment > parse_moment(last)):
                last = moment.isoformat()
        count += await forget_missing(s, space.name, await docs.document_ids())
        state.value = last
        state.updated_at = clock()
        await s.commit()
    if count:
        logs.event('utc_taken_in', space=space.name, source=SOURCE, count=count)
    return count


def document_out(row: UtcDocument | None) -> dict | None:
    """Neutral facts of a document item for the API (no display texts)."""
    if row is None:
        return None
    return {'id': row.document_id, 'link': row.link, 'file_name': row.file_name, 'media_type': row.media_type,
            'date': row.document_date.isoformat() if row.document_date else None,
            'correspondent': row.correspondent or None, 'document_type': row.document_type or None,
            'tags': json.loads(row.paperless_tags or '[]'), 'by_hand': row.by_hand}



def forget_caches() -> None:
    """For tests: what this process remembers about each Paperless (group, members, shared documents)."""
    from . import attachments
    _members.clear()
    _shared.clear()
    attachments._groups.clear()
