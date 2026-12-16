"""Database tables. The server stores only public keys, wrapped (encrypted) copies of each space key, hashes of
session tokens and of the duress PIN. It never stores a space key, a PRF output or a session token in the clear."""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import (Boolean, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint,
                        Uuid)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def aware(value: dt.datetime | None) -> dt.datetime | None:
    """SQLite returns naive datetimes; every stored time is UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=dt.timezone.utc)
    return value


class Base(DeclarativeBase):
    pass


SPACE_NEW = 'new'                    # no wrapped key yet
SPACE_SETTING_UP = 'setting_up'      # fewer wrapped keys than min_passkeys
SPACE_READY = 'ready'
SPACE_CLOSED_BY_DURESS = 'closed_by_duress'


class User(Base):
    __tablename__ = 'users'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(128))
    webauthn_user_id: Mapped[bytes] = mapped_column(LargeBinary(64), unique=True)
    prf_salt: Mapped[bytes] = mapped_column(LargeBinary(32))
    space_state: Mapped[str] = mapped_column(String(32), default=SPACE_NEW)
    duress_pin_hash: Mapped[bytes | None] = mapped_column(LargeBinary(128), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class Credential(Base):
    __tablename__ = 'credentials'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    credential_id: Mapped[bytes] = mapped_column(LargeBinary(1023), unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary(2048))
    sign_count: Mapped[int] = mapped_column(Integer, default=0)
    transports: Mapped[str] = mapped_column(String(128), default='')
    label: Mapped[str] = mapped_column(String(64), default='')
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_used_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WrappedKey(Base):
    """One wrapped copy of the user's space key per passkey: AES-GCM under a key derived (HKDF) in the browser from
    that passkey's PRF output. Opaque to the server."""
    __tablename__ = 'wrapped_keys'
    __table_args__ = (UniqueConstraint('credential_ref', name='uq_wrapped_keys_credential'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    credential_ref: Mapped[uuid.UUID] = mapped_column(ForeignKey('credentials.id', ondelete='CASCADE'))
    version: Mapped[int] = mapped_column(Integer, default=1)
    iv: Mapped[bytes] = mapped_column(LargeBinary(12))
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary(64))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class Session(Base):
    __tablename__ = 'sessions'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    kind: Mapped[str] = mapped_column(String(16), default='desktop')
    # Passkeys this session has proved possession of (sign-in or a later check); comma-separated credential row ids.
    proven: Mapped[str] = mapped_column(String(1024), default='')
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_seen_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Challenge(Base):
    __tablename__ = 'challenges'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    purpose: Mapped[str] = mapped_column(String(16))  # register, add_passkey, signin, prove
    challenge: Mapped[bytes] = mapped_column(LargeBinary(64))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), nullable=True)
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    webauthn_user_id: Mapped[bytes | None] = mapped_column(LargeBinary(64), nullable=True)
    prf_salt: Mapped[bytes | None] = mapped_column(LargeBinary(32), nullable=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------------------------------------------------------
# Unified Threaded Communication (UTC): the index of one space. Each item points to its original in its own tool
# (the space's Stalwart for mail, Matrix for chat); the index holds who, which channel, when and a short preview.
# Guide: docs/guides/unified-threaded-communication.md.
# ---------------------------------------------------------------------------------------------------------------
PERSON_KNOWN = 'known'        # items go straight into their threads
PERSON_REQUEST = 'request'    # unknown sender: items wait in Requests
PERSON_BLOCKED = 'blocked'    # every identity of the person is blocked

FOLDER_INBOX = 'inbox'
FOLDER_REQUESTS = 'requests'
FOLDER_JUNK = 'junk'
FOLDER_BLOCKED = 'blocked'
FOLDER_UNSORTED = 'unsorted'  # a document from Paperless not yet tied to a person (no correspondent)


class UtcPerson(Base):
    """A contact card: one person with all their identities (mail addresses, numbers, chat accounts)."""
    __tablename__ = 'utc_people'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    space: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(200), default='')
    state: Mapped[str] = mapped_column(String(16), default=PERSON_REQUEST)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class UtcIdentity(Base):
    """One way to reach a person: kind is email, phone, matrix, whatsapp or telegram."""
    __tablename__ = 'utc_identities'
    __table_args__ = (UniqueConstraint('space', 'kind', 'value', name='uq_utc_identities_value'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    space: Mapped[str] = mapped_column(String(32))
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('utc_people.id', ondelete='CASCADE'), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    value: Mapped[str] = mapped_column(String(320))
    display_name: Mapped[str] = mapped_column(String(200), default='')
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class UtcSubject(Base):
    __tablename__ = 'utc_subjects'
    __table_args__ = (UniqueConstraint('space', 'name', name='uq_utc_subjects_name'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    space: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class UtcRoom(Base):
    """A Matrix room the space's device is in, with the channel it carries (matrix, or a bridge's)."""
    __tablename__ = 'utc_rooms'
    __table_args__ = (UniqueConstraint('space', 'room_id', name='uq_utc_rooms_room'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    space: Mapped[str] = mapped_column(String(32))
    room_id: Mapped[str] = mapped_column(String(255))
    channel: Mapped[str] = mapped_column(String(16), default='matrix')
    name: Mapped[str] = mapped_column(String(200), default='')
    encrypted: Mapped[bool] = mapped_column(Boolean, default=False)
    joined: Mapped[bool] = mapped_column(Boolean, default=False)
    # The other side of a one-to-one room; outgoing messages there belong to this identity's thread.
    partner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('utc_identities.id', ondelete='SET NULL'),
                                                         nullable=True)
    members: Mapped[int] = mapped_column(Integer, default=0)


class UtcItem(Base):
    """One message (or chat invitation), as a link to its original."""
    __tablename__ = 'utc_items'
    __table_args__ = (UniqueConstraint('space', 'source', 'source_id', name='uq_utc_items_source'),
                      Index('ix_utc_items_space_folder_time', 'space', 'folder', 'sent_at'))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    space: Mapped[str] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(16))           # jmap or matrix
    source_id: Mapped[str] = mapped_column(String(255))       # JMAP email id, or Matrix event id
    source_thread: Mapped[str] = mapped_column(String(255), default='')  # JMAP thread id, or Matrix room id
    message_id: Mapped[str] = mapped_column(String(998), default='')     # mail Message-ID, for replies
    channel: Mapped[str] = mapped_column(String(16))          # mail, matrix, whatsapp, telegram
    kind: Mapped[str] = mapped_column(String(16), default='message')  # message, invite, encrypted
    direction: Mapped[str] = mapped_column(String(4))         # in or out
    identity_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('utc_identities.id', ondelete='SET NULL'),
                                                          nullable=True, index=True)
    sender_name: Mapped[str] = mapped_column(String(200), default='')
    title: Mapped[str] = mapped_column(String(300), default='')       # mail subject line
    preview: Mapped[str] = mapped_column(Text, default='')
    # The message text kept for search only (setting utc_search_text_chars; never shown). On PostgreSQL a generated
    # column `search_vector` (tsvector over title, sender, preview and this text) with a GIN index serves the search;
    # it is made by migration 0003 and is not mapped here.
    body: Mapped[str] = mapped_column(Text, default='')
    spam: Mapped[bool] = mapped_column(Boolean, default=False)
    folder: Mapped[str] = mapped_column(String(16), default=FOLDER_REQUESTS)
    sent_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class UtcItemSubject(Base):
    __tablename__ = 'utc_item_subjects'
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('utc_items.id', ondelete='CASCADE'), primary_key=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('utc_subjects.id', ondelete='CASCADE'),
                                                  primary_key=True, index=True)


class UtcItemTag(Base):
    __tablename__ = 'utc_item_tags'
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('utc_items.id', ondelete='CASCADE'), primary_key=True)
    tag: Mapped[str] = mapped_column(String(64), primary_key=True)


class UtcCursor(Base):
    """Where taking-in stopped, per space and source: the JMAP state string or the Matrix sync token."""
    __tablename__ = 'utc_cursors'
    space: Mapped[str] = mapped_column(String(32), primary_key=True)
    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default='')
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


ATTACHMENT_WAITING = 'waiting'        # taken in; filed once its sender is known
ATTACHMENT_PROCESSING = 'processing'  # handed to Paperless; its task is still running
ATTACHMENT_FILED = 'filed'            # stored in the space's Nextcloud or Paperless; `link` points to it
ATTACHMENT_SKIPPED = 'skipped'        # not filed on purpose (`reason`: too_large, no_target)
ATTACHMENT_FAILED = 'failed'          # gave up after repeated errors (`reason` holds the last error kind)


class UtcAttachment(Base):
    """An attachment of an item. The app keeps no file: once filed, the file lives in the space's own Nextcloud
    (photos and other files) or Paperless-ngx (documents) and this row keeps only a link and basic metadata.
    `source_ref` says how to fetch it once (a JMAP blob id, or a Matrix media address with its encryption keys);
    it is cleared once the attachment is filed or given up."""
    __tablename__ = 'utc_attachments'
    __table_args__ = (UniqueConstraint('space', 'item_id', 'part', name='uq_utc_attachments_part'),
                      Index('ix_utc_attachments_space_state', 'space', 'state'))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    space: Mapped[str] = mapped_column(String(32))
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('utc_items.id', ondelete='CASCADE'), index=True)
    part: Mapped[str] = mapped_column(String(255))            # JMAP part id, or the Matrix event id
    name: Mapped[str] = mapped_column(String(255), default='')
    media_type: Mapped[str] = mapped_column(String(128), default='')
    size: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(16), default='file')     # photo, document or file
    state: Mapped[str] = mapped_column(String(16), default=ATTACHMENT_WAITING)
    target: Mapped[str] = mapped_column(String(16), default='')       # nextcloud or paperless
    link: Mapped[str] = mapped_column(Text, default='')
    reason: Mapped[str] = mapped_column(String(64), default='')
    task: Mapped[str] = mapped_column(String(64), default='')         # Paperless's task id while it consumes
    source_ref: Mapped[str] = mapped_column(Text, default='')
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    filed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UtcItemTask(Base):
    """A task made from an item, in the space's own Vikunja ("From messages"). The task lives in Vikunja; this row
    keeps the link and the task's title, due date and done state as last read (`checked_at`), so lists show them
    without asking Vikunja and a thread asks again only after `utc_task_cache_seconds`."""
    __tablename__ = 'utc_item_tasks'
    __table_args__ = (UniqueConstraint('space', 'task_id', name='uq_utc_item_tasks_task'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    space: Mapped[str] = mapped_column(String(32))
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('utc_items.id', ondelete='CASCADE'), index=True)
    task_id: Mapped[int] = mapped_column(Integer)                     # Vikunja's task id
    project_id: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(String(250), default='')
    due_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    # Vikunja no longer shows the task to the UTC (deleted, or moved into a project the UTC cannot see).
    gone: Mapped[bool] = mapped_column(Boolean, default=False)
    link: Mapped[str] = mapped_column(Text, default='')               # the task in Vikunja's web app
    created_by: Mapped[str] = mapped_column(String(64), default='')  # the Flyp user who made it
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    checked_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


SUGGESTION_SUGGESTED = 'suggested'  # shown on the item: "This looks like a task: make it?"
SUGGESTION_MADE = 'made'            # a task was made from the item (from the suggestion or not)
SUGGESTION_DISMISSED = 'dismissed'  # the person said no; it stays so


class UtcItemSuggestion(Base):
    """A task suggestion on an incoming item, found by the rules in `utc/suggest.py` when the item was taken in. One
    per item, decided once. `reason` is a JSON list of [kind, words] (the request, bill or appointment phrase and the
    date found); `title` and `due` pre-fill the task form."""
    __tablename__ = 'utc_item_suggestions'
    __table_args__ = (Index('ix_utc_item_suggestions_space_state', 'space', 'state'),)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('utc_items.id', ondelete='CASCADE'), primary_key=True)
    space: Mapped[str] = mapped_column(String(32))
    state: Mapped[str] = mapped_column(String(16), default=SUGGESTION_SUGGESTED)
    kind: Mapped[str] = mapped_column(String(16), default='request')   # request, bill or appointment
    reason: Mapped[str] = mapped_column(Text, default='[]')
    title: Mapped[str] = mapped_column(String(250), default='')
    due: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    # The task made from the item, once made.
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('utc_item_tasks.id', ondelete='SET NULL'),
                                                      nullable=True)
    decided_by: Mapped[str] = mapped_column(String(64), default='')
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    decided_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UtcDocument(Base):
    """A document in the space's Paperless-ngx shown as an item (`utc_items.source` = 'paperless', `source_id` = the
    document's id): scanned paper mail, uploads, anything the space keeps there except what the UTC filed itself from
    a message (that stays an attachment of its message). The document lives in Paperless; this row keeps its link and
    the Paperless facts the item is sorted by, as last read (`modified`)."""
    __tablename__ = 'utc_documents'
    __table_args__ = (UniqueConstraint('space', 'document_id', name='uq_utc_documents_document'),)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('utc_items.id', ondelete='CASCADE'), primary_key=True)
    space: Mapped[str] = mapped_column(String(32))
    document_id: Mapped[int] = mapped_column(Integer)                  # Paperless's document id
    link: Mapped[str] = mapped_column(Text, default='')               # the document in Paperless's web app
    file_name: Mapped[str] = mapped_column(String(255), default='')
    media_type: Mapped[str] = mapped_column(String(128), default='')
    document_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)  # Paperless's "created" (the letter's date)
    correspondent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    correspondent: Mapped[str] = mapped_column(String(128), default='')
    document_type: Mapped[str] = mapped_column(String(128), default='')
    paperless_tags: Mapped[str] = mapped_column(Text, default='[]')   # JSON list of tag names
    modified: Mapped[str] = mapped_column(String(64), default='')     # Paperless's "modified", as it wrote it
    # The person was chosen by hand (a "document" identity): a correspondent set later does not move it.
    by_hand: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
