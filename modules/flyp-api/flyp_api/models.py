"""Database tables. The server stores only public keys, wrapped (encrypted) copies of each space key, hashes of
session tokens and of the duress PIN. It never stores a space key, a PRF output or a session token in the clear."""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, UniqueConstraint, Uuid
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
