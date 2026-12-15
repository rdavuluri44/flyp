"""The UTC index and its screener: people and identities, items from mail and chat, Requests and Junk.

Rules (docs/guides/unified-threaded-communication.md, "The rules"):

* Every sender is an identity (a mail address, a Matrix account, a WhatsApp or Telegram account through a bridge)
  belonging to one person. A new identity starts as its own person, waiting in Requests.
* The screener files each incoming item: a blocked person's items go to `blocked` (never shown); spam to Junk;
  a known person's items to their thread (`inbox`); everyone else's to Requests.
* A person becomes known when the user accepts them, files them into a subject, writes to them first, or has
  their mail address in the space's address book.
* Blocking a person blocks every identity linked to them, on every channel.
"""
from __future__ import annotations

import datetime as dt
import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import (FOLDER_BLOCKED, FOLDER_INBOX, FOLDER_JUNK, FOLDER_REQUESTS, PERSON_BLOCKED, PERSON_KNOWN,
                      PERSON_REQUEST, UtcAttachment, UtcIdentity, UtcItem, UtcPerson, UtcRoom, aware, now)
from . import suggest
from .attachments import NewAttachment, chat_attachment, classify, mail_attachments, mail_text

IDENTITY_KINDS = ('email', 'phone', 'matrix', 'whatsapp', 'telegram')
CHANNELS = ('mail', 'matrix', 'whatsapp', 'telegram')
# Bridged accounts appear as Matrix "puppets" named by the space's bridges: @wa_<space>_<id>, @tg_<space>_<id>.
BRIDGE_PUPPET = re.compile(r'^@(wa|tg)_([a-z0-9]+)_(.+):(.+)$')
BRIDGE_CHANNEL = {'wa': 'whatsapp', 'tg': 'telegram'}


def normalize(kind: str, value: str) -> str:
    value = value.strip()
    if kind == 'email':
        return value.lower()
    if kind in ('phone', 'whatsapp', 'telegram'):
        digits = re.sub(r'[^0-9a-z+]', '', value.lower())
        return digits
    return value


def matrix_sender(user_id: str) -> tuple[str, str, str] | None:
    """(channel, identity kind, identity value) of a Matrix sender, or None for a bridge's own bot."""
    m = BRIDGE_PUPPET.match(user_id)
    if m:
        prefix, _space, rest, _server = m.groups()
        if rest == 'bot':
            return None
        channel = BRIDGE_CHANNEL[prefix]
        return channel, channel, normalize(channel, rest)
    if re.match(r'^@(wa|tg)_[a-z0-9]+_bot:', user_id):
        return None
    return 'matrix', 'matrix', user_id


def clean_name(name: str) -> str:
    return re.sub(r'\s+', ' ', (name or '').strip())[:200]


def name_key(name: str) -> str:
    """Names compared for suggestions: letters and digits only, lower case, order of words kept."""
    return ' '.join(re.findall(r'[0-9a-z]+', (name or '').lower()))


def short(text: str, limit: int) -> str:
    text = re.sub(r'\s+', ' ', text or '').strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def folder_for(state: str, spam: bool) -> str:
    if state == PERSON_BLOCKED:
        return FOLDER_BLOCKED
    if spam:
        return FOLDER_JUNK
    if state == PERSON_KNOWN:
        return FOLDER_INBOX
    return FOLDER_REQUESTS


# ---------------------------------------------------------------------------------------------------- identities
async def identity(s: AsyncSession, space: str, kind: str, value: str, display_name: str = '',
                   known: bool = False) -> UtcIdentity:
    value = normalize(kind, value)
    row = (await s.execute(select(UtcIdentity).where(
        UtcIdentity.space == space, UtcIdentity.kind == kind, UtcIdentity.value == value))).scalar_one_or_none()
    display_name = clean_name(display_name)
    if row is None:
        person = UtcPerson(id=uuid.uuid4(), space=space, name=display_name or value,
                           state=PERSON_KNOWN if known else PERSON_REQUEST)
        s.add(person)
        await s.flush()  # the person first: the identity refers to it
        row = UtcIdentity(id=uuid.uuid4(), space=space, person_id=person.id, kind=kind, value=value,
                          display_name=display_name)
        s.add(row)
        await s.flush()
        return row
    person = await s.get(UtcPerson, row.person_id)
    if display_name and not row.display_name:
        row.display_name = display_name
        if person.name in ('', row.value):
            person.name = display_name  # a card named after a bare address takes the first real name seen
    if known:
        if person.state == PERSON_REQUEST:
            person.state = PERSON_KNOWN
            await refile(s, person)
    return row


async def person_of(s: AsyncSession, ident: UtcIdentity | None) -> UtcPerson | None:
    return await s.get(UtcPerson, ident.person_id) if ident else None


# ---------------------------------------------------------------------------------------------------- items
UNREADABLE = 'Encrypted message: not readable in this version'
UNREADABLE_WAITING = 'Encrypted message: its key has not reached this space yet'

@dataclass
class NewItem:
    source: str
    source_id: str
    channel: str
    direction: str
    sent_at: dt.datetime
    preview: str
    source_thread: str = ''
    message_id: str = ''
    kind: str = 'message'
    title: str = ''
    sender_name: str = ''
    spam: bool = False
    body: str = ''                       # text kept for search only (already cut to utc_search_text_chars)
    attachments: list[NewAttachment] = field(default_factory=list)


def search_text(text: str, names: list[str], limit: int) -> str:
    """The text kept for search: the message text and the attachments' names, cut to `limit` characters (0: none)."""
    if limit <= 0:
        return ''
    text = re.sub(r'\s+', ' ', ' '.join([text or ''] + [n for n in names if n])).strip()
    return text[:limit]


async def add_attachments(s: AsyncSession, space: str, item: UtcItem, found: list[NewAttachment]) -> int:
    """Record an item's attachments once each (by part); taking the same item in again adds nothing."""
    if not found:
        return 0
    have = set((await s.execute(select(UtcAttachment.part).where(
        UtcAttachment.space == space, UtcAttachment.item_id == item.id))).scalars())
    added = 0
    for a in found:
        if a.part in have:
            continue
        have.add(a.part)
        s.add(UtcAttachment(id=uuid.uuid4(), space=space, item_id=item.id, part=a.part[:255], name=a.name[:255],
                            media_type=a.media_type[:128], size=a.size, kind=classify(a.media_type, a.name),
                            source_ref=a.source_ref, state='waiting', target='', link='', reason='', task='',
                            attempts=0))
        added += 1
    await s.flush()
    return added


async def put_item(s: AsyncSession, space: str, ident: UtcIdentity | None, new: NewItem) -> tuple[UtcItem, bool]:
    """Add an item, or update the spam verdict of one already indexed. The screener decides its folder."""
    person = await person_of(s, ident)
    if new.direction == 'out':
        folder = FOLDER_INBOX
        if person and person.state == PERSON_REQUEST:
            # Writing to someone first makes them known (their answer goes straight to the thread).
            person.state = PERSON_KNOWN
            await refile(s, person)
        if person and person.state == PERSON_BLOCKED:
            folder = FOLDER_BLOCKED
    else:
        folder = folder_for(person.state if person else PERSON_REQUEST, new.spam)
    row = (await s.execute(select(UtcItem).where(
        UtcItem.space == space, UtcItem.source == new.source, UtcItem.source_id == new.source_id))
    ).scalar_one_or_none()
    if row is not None:
        changed = False
        if row.kind == 'encrypted' and new.kind == 'message':
            # The room key arrived after the message: the placeholder becomes the readable message.
            row.kind, row.preview = new.kind, new.preview
            changed = True
        if new.body and not row.body:
            row.body = new.body
        if new.attachments and await add_attachments(s, space, row, new.attachments):
            changed = True
        if new.direction == 'in' and row.spam != new.spam:
            row.spam = new.spam
            row.folder = folder
        return row, changed
    row = UtcItem(id=uuid.uuid4(), space=space, source=new.source, source_id=new.source_id,
                  source_thread=new.source_thread, message_id=new.message_id[:998], channel=new.channel,
                  kind=new.kind, direction=new.direction, identity_id=ident.id if ident else None,
                  sender_name=clean_name(new.sender_name), title=new.title[:300], preview=new.preview,
                  spam=new.spam, folder=folder, sent_at=new.sent_at, body=new.body)
    s.add(row)
    await s.flush()
    await add_attachments(s, space, row, new.attachments)
    return row, True


async def refile(s: AsyncSession, person: UtcPerson) -> None:
    """Put every incoming item of a person where the screener now says it belongs."""
    ids = select(UtcIdentity.id).where(UtcIdentity.person_id == person.id)
    items = (await s.execute(select(UtcItem).where(UtcItem.identity_id.in_(ids)))).scalars().all()
    for item in items:
        if item.direction == 'in':
            item.folder = folder_for(person.state, item.spam)
        else:
            item.folder = FOLDER_BLOCKED if person.state == PERSON_BLOCKED else FOLDER_INBOX


def parse_time(value: str | None) -> dt.datetime:
    if not value:
        return now()
    try:
        return aware(dt.datetime.fromisoformat(value.replace('Z', '+00:00')))
    except ValueError:
        return now()


# ---------------------------------------------------------------------------------------------------- mail
async def take_mail(s: AsyncSession, space: str, own: tuple[str, ...], email: dict, boxes: dict[str, str],
                    preview_chars: int, address_book: set[str] = frozenset(), search_chars: int = 0,
                    suggestions: suggest.Options | None = None) -> UtcItem | None:
    roles = {boxes.get(m, '') for m, on in (email.get('mailboxIds') or {}).items() if on}
    keywords = {k.lower() for k, on in (email.get('keywords') or {}).items() if on}
    if 'drafts' in roles or '$draft' in keywords:
        return None
    senders = email.get('from') or []
    sender = (senders[0] if senders else {}) or {}
    address = (sender.get('email') or '').lower()
    outgoing = address in own
    spam = 'junk' in roles or '$junk' in keywords
    if outgoing:
        recipients = [r for r in (email.get('to') or []) + (email.get('cc') or [])
                      if (r.get('email') or '').lower() not in own]
        if not recipients:
            return None  # a note to oneself
        other = recipients[0]
        ident = await identity(s, space, 'email', other.get('email') or '', other.get('name') or '')
        name = ''
    else:
        if not address:
            return None
        ident = await identity(s, space, 'email', address, sender.get('name') or '', known=address in address_book)
        name = sender.get('name') or address
    message_ids = email.get('messageId') or []
    found = mail_attachments(email)
    item, _ = await put_item(s, space, ident, NewItem(
        source='jmap', source_id=email['id'], source_thread=email.get('threadId') or '',
        message_id=message_ids[0] if message_ids else '', channel='mail',
        direction='out' if outgoing else 'in', sent_at=parse_time(email.get('receivedAt') or email.get('sentAt')),
        preview=short(email.get('preview') or '', preview_chars), title=email.get('subject') or '',
        sender_name=name, spam=spam and not outgoing,
        body=search_text(mail_text(email), [a.name for a in found], search_chars), attachments=found))
    if not outgoing:
        # Task suggestions read the mail's own words (quotes and signature cut); without its text, the preview.
        text = suggest.own_text(suggest.mail_plain(email)).strip() or suggest.own_text(email.get('preview') or '')
        await suggest.consider(s, item, text, suggestions, sender=address)
    return item


async def forget_mail(s: AsyncSession, space: str, email_ids: list[str]) -> int:
    if not email_ids:
        return 0
    result = await s.execute(delete(UtcItem).where(UtcItem.space == space, UtcItem.source == 'jmap',
                                                   UtcItem.source_id.in_(email_ids)))
    return result.rowcount or 0


# ---------------------------------------------------------------------------------------------------- chat
async def room(s: AsyncSession, space: str, room_id: str) -> UtcRoom:
    row = (await s.execute(select(UtcRoom).where(UtcRoom.space == space, UtcRoom.room_id == room_id))
           ).scalar_one_or_none()
    if row is None:
        row = UtcRoom(id=uuid.uuid4(), space=space, room_id=room_id, channel='matrix', name='', encrypted=False,
                      joined=False, members=0)
        s.add(row)
        await s.flush()
    return row


async def update_room(s: AsyncSession, space: str, me: str, row: UtcRoom, state_events: list[dict]) -> None:
    """Learn the room's name, encryption, members and channel from its state events."""
    members: dict[str, str] = {}
    for ev in state_events:
        kind = ev.get('type')
        content = ev.get('content') or {}
        if kind == 'm.room.name' and content.get('name'):
            row.name = clean_name(content['name'])
        elif kind == 'm.room.encryption':
            row.encrypted = True
        elif kind == 'm.room.member' and ev.get('state_key'):
            members[ev['state_key']] = content.get('membership', '')
    if not members:
        return
    joined = [u for u, m in members.items() if m in ('join', 'invite')]
    others = [u for u in joined if u != me]
    people = [u for u in others if matrix_sender(u) is not None]
    row.members = len(joined)
    channels = {matrix_sender(u)[0] for u in people}
    bridged = channels - {'matrix'}
    if bridged:
        row.channel = sorted(bridged)[0]
    if len(people) == 1:
        channel, kind, value = matrix_sender(people[0])
        ident = await identity(s, space, kind, value)
        row.partner_id = ident.id


async def take_chat(s: AsyncSession, space: str, me: str, row: UtcRoom, event: dict, preview_chars: int,
                    names: dict[str, str], search_chars: int = 0, suggestions: suggest.Options | None = None
                    ) -> UtcItem | None:
    kind = event.get('type')
    if kind not in ('m.room.message', 'm.room.encrypted') or not event.get('event_id'):
        return None
    sender = event.get('sender', '')
    sent_at = dt.datetime.fromtimestamp(event.get('origin_server_ts', 0) / 1000, dt.timezone.utc) \
        if event.get('origin_server_ts') else now()
    if event.get('flyp_encrypted'):
        row.encrypted = True  # decrypted by the space's encryption worker (or still waiting for its key)
    found: list[NewAttachment] = []
    text = ''
    notice = False
    if kind == 'm.room.encrypted':
        preview = (UNREADABLE_WAITING if event.get('flyp_encrypted') else UNREADABLE)
        item_kind = 'encrypted'
        row.encrypted = True
    else:
        content = event.get('content') or {}
        if 'm.new_content' in content:
            return None  # an edit; the original stays
        preview = text = content.get('body') or ''
        media = chat_attachment(event['event_id'], content)
        if media:
            found.append(media)
            text = ''  # a file's body is its name, kept with the attachment
        if content.get('msgtype') not in (None, 'm.text', 'm.notice', 'm.emote'):
            preview = '[%s] %s' % ((content.get('msgtype') or 'message').removeprefix('m.'), preview)
        item_kind = 'message'
        notice = content.get('msgtype') == 'm.notice'  # bots write notices
    if sender == me:
        ident = await s.get(UtcIdentity, row.partner_id) if row.partner_id else None
        direction, name = 'out', ''
    else:
        who = matrix_sender(sender)
        if who is None:
            return None  # a bridge's own bot (status messages)
        channel, ikind, value = who
        ident = await identity(s, space, ikind, value, names.get(sender, ''))
        direction, name = 'in', names.get(sender, '') or value
    item, _ = await put_item(s, space, ident, NewItem(
        source='matrix', source_id=event['event_id'], source_thread=row.room_id, channel=row.channel,
        direction=direction, sent_at=sent_at, preview=short(preview, preview_chars), kind=item_kind,
        title=row.name, sender_name=name, body=search_text(text, [a.name for a in found], search_chars),
        attachments=found))
    if direction == 'in' and text:
        await suggest.consider(s, item, suggest.own_text(text), suggestions, notice=notice)
    return item


async def take_invite(s: AsyncSession, space: str, me: str, room_id: str, invite_state: list[dict],
                      names: dict[str, str]) -> tuple[UtcItem | None, bool]:
    """A chat invitation: from a known person it is accepted at once (returns True to join); from anyone else it
    waits in Requests."""
    inviter = next((ev.get('sender') for ev in invite_state
                    if ev.get('type') == 'm.room.member' and ev.get('state_key') == me
                    and (ev.get('content') or {}).get('membership') == 'invite'), None)
    if not inviter:
        return None, False
    who = matrix_sender(inviter)
    if who is None:
        # The space's own bridge bot inviting the owner (a new WhatsApp or Telegram chat): join.
        return None, True
    channel, kind, value = who
    row = await room(s, space, room_id)
    await update_room(s, space, me, row, invite_state)
    ident = await identity(s, space, kind, value, names.get(inviter, ''))
    person = await person_of(s, ident)
    item, _ = await put_item(s, space, ident, NewItem(
        source='matrix', source_id='invite:' + room_id, source_thread=room_id, channel=row.channel,
        direction='in', sent_at=now(), preview='Invited you to a chat' + (f': {row.name}' if row.name else ''),
        kind='invite', title=row.name, sender_name=names.get(inviter, '') or value))
    return item, person.state == PERSON_KNOWN


# ---------------------------------------------------------------------------------------------------- the user's choices
async def accept(s: AsyncSession, person: UtcPerson) -> None:
    if person.state != PERSON_BLOCKED:
        person.state = PERSON_KNOWN
        await refile(s, person)


async def block(s: AsyncSession, person: UtcPerson) -> None:
    person.state = PERSON_BLOCKED
    await refile(s, person)


async def unblock(s: AsyncSession, person: UtcPerson) -> None:
    if person.state == PERSON_BLOCKED:
        person.state = PERSON_REQUEST
        await refile(s, person)


async def not_junk(s: AsyncSession, item: UtcItem) -> None:
    item.spam = False
    ident = await s.get(UtcIdentity, item.identity_id) if item.identity_id else None
    person = await person_of(s, ident)
    if person:
        await accept(s, person)
    else:
        item.folder = FOLDER_REQUESTS


async def link(s: AsyncSession, person: UtcPerson, ident: UtcIdentity) -> None:
    """Move an identity onto a person's card. Blocked wins over known, known over waiting. A card left without
    identities is removed."""
    old = await s.get(UtcPerson, ident.person_id)
    if old.id == person.id:
        return
    ident.person_id = person.id
    states = {person.state, old.state}
    person.state = PERSON_BLOCKED if PERSON_BLOCKED in states else (
        PERSON_KNOWN if PERSON_KNOWN in states else PERSON_REQUEST)
    await s.flush()
    left = (await s.execute(select(func.count()).select_from(UtcIdentity).where(
        UtcIdentity.person_id == old.id))).scalar_one()
    if not left:
        await s.delete(old)
    await refile(s, person)


async def unlink(s: AsyncSession, ident: UtcIdentity) -> UtcPerson:
    old = await s.get(UtcPerson, ident.person_id)
    count = (await s.execute(select(func.count()).select_from(UtcIdentity).where(
        UtcIdentity.person_id == old.id))).scalar_one()
    if count <= 1:
        return old
    person = UtcPerson(id=uuid.uuid4(), space=old.space, name=ident.display_name or ident.value, state=old.state)
    s.add(person)
    await s.flush()
    ident.person_id = person.id
    await s.flush()
    return person


async def suggestions(s: AsyncSession, person: UtcPerson) -> list[UtcPerson]:
    """Other cards that may be the same person: the same name on another card, on any channel."""
    mine = await s.execute(select(UtcIdentity).where(UtcIdentity.person_id == person.id))
    keys = {name_key(person.name)} | {name_key(i.display_name) for i in mine.scalars()}
    keys.discard('')
    if not keys:
        return []
    others = (await s.execute(select(UtcPerson).where(UtcPerson.space == person.space, UtcPerson.id != person.id))
              ).scalars().all()
    found = []
    for other in others:
        theirs = {name_key(other.name)} | {name_key(i.display_name) for i in (await s.execute(
            select(UtcIdentity).where(UtcIdentity.person_id == other.id))).scalars()}
        if keys & theirs:
            found.append(other)
    return found


async def empty_junk(s: AsyncSession, space: str, days: int, at: dt.datetime) -> int:
    result = await s.execute(delete(UtcItem).where(UtcItem.space == space, UtcItem.folder == FOLDER_JUNK,
                                                   UtcItem.created_at < at - dt.timedelta(days=days)))
    return result.rowcount or 0

