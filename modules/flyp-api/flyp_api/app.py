"""The Flyp API: passkey registration and sign-in with the PRF extension, wrapped space keys, sessions and the
duress PIN. The workflow and rules are in docs/guides/sign-in-and-locked-spaces.md."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import os
import re
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Callable

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from webauthn import (generate_authentication_options, generate_registration_options,
                      verify_authentication_response, verify_registration_response)
from webauthn.helpers.exceptions import InvalidAuthenticationResponse, InvalidRegistrationResponse
from webauthn.helpers.options_to_json_dict import options_to_json_dict
from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, AuthenticatorTransport,
                                      PublicKeyCredentialDescriptor, ResidentKeyRequirement,
                                      UserVerificationRequirement)

from . import logs
from .models import (SPACE_CLOSED_BY_DURESS, SPACE_NEW, SPACE_READY, SPACE_SETTING_UP, Base, Challenge, Credential,
                     Session, User, WrappedKey, aware, now)
from .security import (DURESS_MESSAGE, Refusal, b64url, from_b64url, hash_pin, new_token, pin_matches,
                       refuse_prf_output, token_hash)
from .settings import SETTINGS, Config, from_environment
from .utc import intake as utc_intake
from .utc import routes as utc_routes
from .utc import spaces as utc_space_config

USERNAME = re.compile(r'^[a-z0-9][a-z0-9._-]{1,31}$')
WRAPPED_KEY_BYTES = 32 + 16  # a 256-bit space key plus the AES-GCM tag


# ---------------------------------------------------------------------------------------------------- request bodies
class RegisterOptionsIn(BaseModel):
    username: str = Field(max_length=64)
    display_name: str = Field(default='', max_length=128)


class CredentialIn(BaseModel):
    challenge_id: uuid.UUID
    credential: dict[str, Any]
    label: str = Field(default='', max_length=64)


class SigninOptionsIn(BaseModel):
    username: str = Field(max_length=64)


class SigninVerifyIn(BaseModel):
    challenge_id: uuid.UUID
    credential: dict[str, Any]
    pin: str = Field(default='', max_length=32)


class ProveOptionsIn(BaseModel):
    credential_id: str = Field(default='', max_length=1400)  # empty: any of the user's passkeys


class WrappedKeyIn(BaseModel):
    iv: str = Field(max_length=32)
    ciphertext: str = Field(max_length=128)
    version: int = 1


class PinIn(BaseModel):
    pin: str = Field(max_length=32)


# ---------------------------------------------------------------------------------------------------- the app
def create_app(config: Config | None = None, clock: Callable[[], dt.datetime] = now,
               server_secret: bytes | None = None, utc_sources: dict | None = None) -> FastAPI:
    config = config or from_environment()
    logs.setup()
    engine = create_async_engine(config.deployment.database_url, pool_pre_ping=True)
    sessions_factory = async_sessionmaker(engine, expire_on_commit=False)
    secret = server_secret or _server_secret()
    static_dir = Path(config.deployment.static_dir) if config.deployment.static_dir else None
    csp = _content_security_policy(static_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logs.event('api_started')
        yield
        await engine.dispose()

    app = FastAPI(title='Flyp API', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.config = config
    app.state.engine = engine
    app.state.clock = clock

    cookie_name = '__Host-flyp' if config.deployment.cookie_secure else 'flyp_session'

    async def db() -> AsyncIterator[AsyncSession]:
        async with sessions_factory() as s:
            yield s

    @app.exception_handler(Refusal)
    async def refused(request: Request, exc: Refusal) -> JSONResponse:
        route = request.scope.get('route')
        logs.event('refused', code=exc.code, path=getattr(route, 'path', 'unmatched'), status=exc.status)
        return JSONResponse({'error': exc.code}, status_code=exc.status)

    @app.middleware('http')
    async def guard(request: Request, call_next):
        started = time.monotonic()
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and request.url.path.startswith('/api/'):
            # Cross-site requests are refused: the cookie is SameSite=Strict, and every changing call must come
            # from our own origin.
            if request.headers.get('origin') != config.deployment.origin:
                logs.event('refused', code='origin_refused', path=request.url.path, status=403)
                return JSONResponse({'error': 'origin_refused'}, status_code=403)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Content-Security-Policy'] = csp
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
            if request.url.path != '/api/health':
                # The route's pattern, not the path: paths can carry passkey ids.
                route = request.scope.get('route')
                logs.event('request', method=request.method, path=getattr(route, 'path', 'unmatched'),
                           status=response.status_code,
                           ms=int((time.monotonic() - started) * 1000))
        return response

    # ------------------------------------------------------------------------------------------------ helpers
    def cookie(response: Response, token: str | None) -> None:
        if token is None:
            response.delete_cookie(cookie_name, path='/', secure=config.deployment.cookie_secure, httponly=True,
                                   samesite='strict')
            return
        response.set_cookie(cookie_name, token, path='/', secure=config.deployment.cookie_secure, httponly=True,
                            samesite='strict', max_age=config.session_absolute_hours * 3600)

    def session_alive(s: Session, at: dt.datetime) -> str | None:
        """None if alive, otherwise why it has ended."""
        if s.ended_at is not None:
            return s.end_reason or 'ended'
        if at - aware(s.last_seen_at) >= dt.timedelta(minutes=config.session_idle_minutes):
            return 'idle'
        if at - aware(s.created_at) >= dt.timedelta(hours=config.session_absolute_hours):
            return 'absolute'
        return None

    async def current(request: Request, s: AsyncSession = Depends(db)) -> tuple[Session, User]:
        token = request.cookies.get(cookie_name)
        if not token:
            raise Refusal('not_signed_in', 401)
        row = (await s.execute(select(Session).where(Session.token_hash == token_hash(token)))).scalar_one_or_none()
        if row is None:
            raise Refusal('not_signed_in', 401)
        at = clock()
        reason = session_alive(row, at)
        if reason:
            if row.ended_at is None:
                row.ended_at, row.end_reason = at, reason
                await s.commit()
                logs.event('session_ended', user=row.user_id, session=row.id, reason=reason)
            raise Refusal('session_expired', 401)
        row.last_seen_at = at
        user = await s.get(User, row.user_id)
        await s.commit()
        return row, user

    async def start_session(s: AsyncSession, user: User, credential: Credential) -> str:
        at = clock()
        active = (await s.execute(select(Session).where(
            Session.user_id == user.id, Session.kind == 'desktop', Session.ended_at.is_(None)
        ).order_by(Session.created_at.desc()))).scalars().all()
        alive = [x for x in active if session_alive(x, at) is None]
        # One desktop session at a time (setting): the new sign-in wins, the oldest ones end.
        for old in alive[config.desktop_sessions_max - 1:]:
            old.ended_at, old.end_reason = at, 'replaced'
            logs.event('session_ended', user=user.id, session=old.id, reason='replaced')
        for old in active:
            if old not in alive and old.ended_at is None:
                old.ended_at, old.end_reason = at, session_alive(old, at)
        token = new_token()
        row = Session(token_hash=token_hash(token), user_id=user.id, kind='desktop', proven=str(credential.id),
                      created_at=at, last_seen_at=at)
        s.add(row)
        await s.flush()
        logs.event('session_started', user=user.id, session=row.id)
        return token

    async def new_challenge(s: AsyncSession, purpose: str, **fields) -> Challenge:
        row = Challenge(purpose=purpose, challenge=secrets.token_bytes(32),
                        expires_at=clock() + dt.timedelta(seconds=config.challenge_seconds), **fields)
        s.add(row)
        await s.flush()
        return row

    async def take_challenge(s: AsyncSession, challenge_id: uuid.UUID, purpose: str) -> Challenge:
        """A challenge is used once: it is deleted whether or not the answer verifies."""
        row = await s.get(Challenge, challenge_id)
        if row is None or row.purpose != purpose:
            raise Refusal('challenge_invalid')
        await s.delete(row)
        await s.commit()
        if aware(row.expires_at) <= clock():
            raise Refusal('challenge_invalid')
        return row

    def prf_extension(salt: bytes) -> dict:
        # py_webauthn 3.0.1 has no extensions parameter; the PRF input is added to its JSON here. The salt is
        # per user; each passkey still yields its own PRF output from it.
        return {'prf': {'eval': {'first': b64url(salt)}}}

    def descriptors(creds: list[Credential]) -> list[PublicKeyCredentialDescriptor]:
        out = []
        for c in creds:
            transports = []
            for t in filter(None, c.transports.split(',')):
                try:
                    transports.append(AuthenticatorTransport(t))
                except ValueError:
                    pass
            out.append(PublicKeyCredentialDescriptor(id=c.credential_id, transports=transports or None))
        return out

    async def space_state(s: AsyncSession, user: User) -> dict:
        wrapped = (await s.execute(select(WrappedKey, Credential).join(
            Credential, WrappedKey.credential_ref == Credential.id).where(WrappedKey.user_id == user.id))).all()
        passkeys = (await s.execute(select(Credential).where(Credential.user_id == user.id)
                                    .order_by(Credential.created_at))).scalars().all()
        return {
            'state': user.space_state,
            'min_passkeys': config.min_passkeys,
            'wrapped_count': len(wrapped),
            'duress_pin': user.duress_pin_hash is not None,
            'passkeys': [{'credential_id': b64url(c.credential_id), 'label': c.label,
                          'has_wrapped_key': any(w.credential_ref == c.id for w, _ in wrapped)} for c in passkeys],
        }

    def wrapped_out(w: WrappedKey | None) -> dict | None:
        if w is None:
            return None
        return {'iv': b64url(w.iv), 'ciphertext': b64url(w.ciphertext), 'version': w.version}

    def user_out(user: User) -> dict:
        return {'username': user.username, 'display_name': user.display_name}

    def check_username(name: str) -> str:
        name = name.strip().lower()
        if not USERNAME.match(name):
            raise Refusal('username_invalid')
        return name

    # ------------------------------------------------------------------------------------------------ health
    @app.get('/api/health')
    async def health(s: AsyncSession = Depends(db)) -> JSONResponse:
        try:
            await s.execute(text('SELECT 1'))
        except Exception:  # noqa: BLE001 - any database failure is reported, not raised
            logs.event('health_database_failed', status=503)
            return JSONResponse({'status': 'error', 'database': 'unreachable'}, status_code=503)
        return JSONResponse({'status': 'ok', 'database': 'ok'})

    @app.get('/api/settings')
    async def public_settings() -> dict:
        return {name: {'value': config.values[name], 'min': st.minimum, 'max': st.maximum, 'unit': st.unit}
                for name, st in SETTINGS.items()}

    # ------------------------------------------------------------------------------------------------ registration
    @app.post('/api/register/options')
    async def register_options(body: RegisterOptionsIn, s: AsyncSession = Depends(db)) -> dict:
        username = check_username(body.username)
        if (await s.execute(select(User.id).where(User.username == username))).first():
            raise Refusal('username_taken', 409)
        user_handle, salt = secrets.token_bytes(32), secrets.token_bytes(32)
        ch = await new_challenge(s, 'register', username=username, display_name=body.display_name or username,
                                 webauthn_user_id=user_handle, prf_salt=salt)
        options = generate_registration_options(
            rp_id=config.deployment.rp_id, rp_name=config.deployment.rp_name, user_name=username,
            user_id=user_handle, user_display_name=body.display_name or username, challenge=ch.challenge,
            timeout=config.challenge_seconds * 1000,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.REQUIRED))
        await s.commit()
        out = options_to_json_dict(options)
        out['extensions'] = prf_extension(salt)
        return {'challenge_id': str(ch.id), 'options': out}

    def verify_new_passkey(credential: dict, ch: Challenge):
        try:
            return verify_registration_response(
                credential=credential, expected_challenge=ch.challenge, expected_rp_id=config.deployment.rp_id,
                expected_origin=config.deployment.origin, require_user_verification=True)
        except (InvalidRegistrationResponse, ValueError, KeyError, TypeError):
            raise Refusal('passkey_not_verified') from None

    def transports_of(credential: dict) -> str:
        found = credential.get('response', {}).get('transports') or []
        return ','.join(t for t in found if isinstance(t, str) and len(t) < 16)[:120]

    @app.post('/api/register/verify')
    async def register_verify(body: CredentialIn, response: Response, s: AsyncSession = Depends(db)) -> dict:
        refuse_prf_output(body.credential)  # before anything is verified or stored
        ch = await take_challenge(s, body.challenge_id, 'register')
        verified = verify_new_passkey(body.credential, ch)
        if (await s.execute(select(User.id).where(User.username == ch.username))).first():
            raise Refusal('username_taken', 409)
        user = User(username=ch.username, display_name=ch.display_name, webauthn_user_id=ch.webauthn_user_id,
                    prf_salt=ch.prf_salt, space_state=SPACE_NEW)
        s.add(user)
        await s.flush()
        cred = Credential(user_id=user.id, credential_id=verified.credential_id,
                          public_key=verified.credential_public_key, sign_count=verified.sign_count,
                          transports=transports_of(body.credential), label=body.label or 'Passkey 1',
                          last_used_at=clock())
        s.add(cred)
        await s.flush()
        token = await start_session(s, user, cred)
        await s.commit()
        cookie(response, token)
        logs.event('user_registered', user=user.id)
        return {'user': user_out(user), 'credential_id': b64url(cred.credential_id), 'prf_salt': b64url(user.prf_salt),
                'space': await space_state(s, user)}

    # ------------------------------------------------------------------------------------------------ sign-in
    @app.post('/api/signin/options')
    async def signin_options(body: SigninOptionsIn, s: AsyncSession = Depends(db)) -> dict:
        username = check_username(body.username)
        user = (await s.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if user is None:
            # An unknown name gets options that look like a real user's (a stable made-up passkey id and salt), so
            # sign-in does not reveal who has an account. The answer can never verify.
            fake = hmac.new(secret, b'unknown-user:' + username.encode(), hashlib.sha256).digest()
            ch = await new_challenge(s, 'signin', username=username)
            creds, salt = [PublicKeyCredentialDescriptor(id=fake)], hmac.new(secret, fake, hashlib.sha256).digest()
        else:
            creds = (await s.execute(select(Credential).where(Credential.user_id == user.id))).scalars().all()
            ch = await new_challenge(s, 'signin', user_id=user.id)
            creds, salt = descriptors(list(creds)), user.prf_salt
        options = generate_authentication_options(
            rp_id=config.deployment.rp_id, challenge=ch.challenge, timeout=config.challenge_seconds * 1000,
            allow_credentials=creds, user_verification=UserVerificationRequirement.REQUIRED)
        await s.commit()
        out = options_to_json_dict(options)
        out['extensions'] = prf_extension(salt)
        return {'challenge_id': str(ch.id), 'options': out}

    async def verify_assertion(s: AsyncSession, credential: dict, ch: Challenge) -> tuple[User, Credential]:
        if ch.user_id is None:
            raise Refusal('passkey_not_verified')
        raw = from_b64url(credential.get('rawId') or credential.get('id') or '')
        cred = (await s.execute(select(Credential).where(
            Credential.credential_id == raw, Credential.user_id == ch.user_id))).scalar_one_or_none()
        if cred is None:
            raise Refusal('passkey_not_verified')
        try:
            verified = verify_authentication_response(
                credential=credential, expected_challenge=ch.challenge, expected_rp_id=config.deployment.rp_id,
                expected_origin=config.deployment.origin, credential_public_key=cred.public_key,
                credential_current_sign_count=cred.sign_count, require_user_verification=True)
        except (InvalidAuthenticationResponse, ValueError, KeyError, TypeError):
            raise Refusal('passkey_not_verified') from None
        cred.sign_count, cred.last_used_at = verified.new_sign_count, clock()
        return await s.get(User, ch.user_id), cred

    async def duress(s: AsyncSession, user: User) -> None:
        """Delete every wrapped copy of the space key, end every session, close the space. The log names no reason,
        so whoever reads the server's logs cannot tell a duress lock from another closing."""
        at = clock()
        removed = (await s.execute(delete(WrappedKey).where(WrappedKey.user_id == user.id))).rowcount
        await s.execute(update(Session).where(Session.user_id == user.id, Session.ended_at.is_(None))
                        .values(ended_at=at, end_reason='closed'))
        user.space_state = SPACE_CLOSED_BY_DURESS
        await s.commit()
        logs.event('space_closed', user=user.id, count=removed)

    @app.post('/api/signin/verify')
    async def signin_verify(body: SigninVerifyIn, response: Response, s: AsyncSession = Depends(db)) -> dict:
        refuse_prf_output(body.credential)
        ch = await take_challenge(s, body.challenge_id, 'signin')
        user, cred = await verify_assertion(s, body.credential, ch)
        # The duress PIN counts only together with a verified passkey, so nobody can close a space by guessing.
        if body.pin and pin_matches(body.pin, user.duress_pin_hash):
            await duress(s, user)
            cookie(response, None)
            return {'status': 'key_deleted', 'message': DURESS_MESSAGE}
        token = await start_session(s, user, cred)
        wrapped = (await s.execute(select(WrappedKey).where(WrappedKey.credential_ref == cred.id))).scalar_one_or_none()
        await s.commit()
        cookie(response, token)
        logs.event('signed_in', user=user.id)
        return {'status': 'signed_in', 'user': user_out(user), 'credential_id': b64url(cred.credential_id),
                'prf_salt': b64url(user.prf_salt), 'wrapped_key': wrapped_out(wrapped),
                'space': await space_state(s, user)}

    @app.post('/api/signout')
    async def signout(response: Response, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        sess, user = who
        await s.execute(update(Session).where(Session.id == sess.id).values(ended_at=clock(), end_reason='signed_out'))
        await s.commit()
        cookie(response, None)
        logs.event('session_ended', user=user.id, session=sess.id, reason='signed_out')
        return {'status': 'signed_out'}

    @app.get('/api/session')
    async def session_info(who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        sess, user = who
        return {'user': user_out(user), 'prf_salt': b64url(user.prf_salt),
                'idle_minutes': config.session_idle_minutes,
                'ends_at': (aware(sess.created_at) + dt.timedelta(hours=config.session_absolute_hours)).isoformat(),
                'space': await space_state(s, user)}

    # ------------------------------------------------------------------------------------------------ more passkeys
    @app.post('/api/passkeys/options')
    async def passkey_options(who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        _, user = who
        if user.space_state == SPACE_CLOSED_BY_DURESS:
            raise Refusal('space_closed_by_duress', 409)
        existing = (await s.execute(select(Credential).where(Credential.user_id == user.id))).scalars().all()
        if len(existing) >= SETTINGS['min_passkeys'].maximum * 2:
            raise Refusal('too_many_passkeys', 409)
        ch = await new_challenge(s, 'add_passkey', user_id=user.id)
        options = generate_registration_options(
            rp_id=config.deployment.rp_id, rp_name=config.deployment.rp_name, user_name=user.username,
            user_id=user.webauthn_user_id, user_display_name=user.display_name, challenge=ch.challenge,
            timeout=config.challenge_seconds * 1000, exclude_credentials=descriptors(list(existing)),
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.REQUIRED))
        await s.commit()
        out = options_to_json_dict(options)
        out['extensions'] = prf_extension(user.prf_salt)
        return {'challenge_id': str(ch.id), 'options': out}

    @app.post('/api/passkeys/verify')
    async def passkey_verify(body: CredentialIn, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        refuse_prf_output(body.credential)
        _, user = who
        ch = await take_challenge(s, body.challenge_id, 'add_passkey')
        if ch.user_id != user.id:
            raise Refusal('challenge_invalid')
        verified = verify_new_passkey(body.credential, ch)
        if (await s.execute(select(Credential.id).where(Credential.credential_id == verified.credential_id))).first():
            raise Refusal('passkey_exists', 409)
        count = (await s.execute(select(func.count()).select_from(Credential)
                                 .where(Credential.user_id == user.id))).scalar_one()
        cred = Credential(user_id=user.id, credential_id=verified.credential_id,
                          public_key=verified.credential_public_key, sign_count=verified.sign_count,
                          transports=transports_of(body.credential), label=body.label or f'Passkey {count + 1}')
        s.add(cred)
        await s.commit()
        logs.event('passkey_added', user=user.id)
        return {'credential_id': b64url(cred.credential_id), 'space': await space_state(s, user)}

    # A signed-in session proves it holds a given passkey (for example a just-added one) before it may store that
    # passkey's wrapped copy of the space key; the browser gets that passkey's PRF output from the same touch. The
    # same call unlocks the space again after a page reload (any of the user's passkeys).
    @app.post('/api/prove/options')
    async def prove_options(body: ProveOptionsIn, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        _, user = who
        query = select(Credential).where(Credential.user_id == user.id)
        if body.credential_id:
            query = query.where(Credential.credential_id == from_b64url(body.credential_id))
        creds = list((await s.execute(query)).scalars().all())
        if not creds:
            raise Refusal('unknown_passkey', 404)
        ch = await new_challenge(s, 'prove', user_id=user.id)
        options = generate_authentication_options(
            rp_id=config.deployment.rp_id, challenge=ch.challenge, timeout=config.challenge_seconds * 1000,
            allow_credentials=descriptors(creds), user_verification=UserVerificationRequirement.REQUIRED)
        await s.commit()
        out = options_to_json_dict(options)
        out['extensions'] = prf_extension(user.prf_salt)
        return {'challenge_id': str(ch.id), 'options': out}

    @app.post('/api/prove/verify')
    async def prove_verify(body: CredentialIn, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        refuse_prf_output(body.credential)
        sess, user = who
        ch = await take_challenge(s, body.challenge_id, 'prove')
        if ch.user_id != user.id:
            raise Refusal('challenge_invalid')
        _, cred = await verify_assertion(s, body.credential, ch)
        proven = set(filter(None, sess.proven.split(','))) | {str(cred.id)}
        await s.execute(update(Session).where(Session.id == sess.id).values(proven=','.join(sorted(proven))))
        wrapped = (await s.execute(select(WrappedKey).where(WrappedKey.credential_ref == cred.id))).scalar_one_or_none()
        await s.commit()
        return {'credential_id': b64url(cred.credential_id), 'wrapped_key': wrapped_out(wrapped)}

    # ------------------------------------------------------------------------------------------------ space keys
    @app.get('/api/space')
    async def space(who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        _, user = who
        return await space_state(s, user)

    @app.put('/api/space/wrapped-keys/{credential_id}')
    async def put_wrapped_key(credential_id: str, body: WrappedKeyIn, who=Depends(current),
                              s: AsyncSession = Depends(db)) -> dict:
        sess, user = who
        if user.space_state == SPACE_CLOSED_BY_DURESS:
            raise Refusal('space_closed_by_duress', 409)
        raw = from_b64url(credential_id)
        cred = (await s.execute(select(Credential).where(
            Credential.user_id == user.id, Credential.credential_id == raw))).scalar_one_or_none()
        if cred is None:
            raise Refusal('unknown_passkey', 404)
        if str(cred.id) not in sess.proven.split(','):
            raise Refusal('passkey_not_proven', 403)
        iv, ciphertext = from_b64url(body.iv), from_b64url(body.ciphertext)
        if len(iv) != 12 or len(ciphertext) != WRAPPED_KEY_BYTES or body.version != 1:
            raise Refusal('bad_wrapped_key')
        if (await s.execute(select(WrappedKey.id).where(WrappedKey.credential_ref == cred.id))).first():
            # A wrapped copy is never replaced: a mistaken or hostile overwrite would lock the user out.
            raise Refusal('wrapped_key_exists', 409)
        s.add(WrappedKey(user_id=user.id, credential_ref=cred.id, iv=iv, ciphertext=ciphertext, version=1))
        await s.flush()
        count = (await s.execute(select(func.count()).select_from(WrappedKey)
                                 .where(WrappedKey.user_id == user.id))).scalar_one()
        user.space_state = SPACE_READY if count >= config.min_passkeys else SPACE_SETTING_UP
        await s.commit()
        logs.event('wrapped_key_stored', user=user.id, count=count)
        return await space_state(s, user)

    # ------------------------------------------------------------------------------------------------ duress PIN
    @app.put('/api/duress-pin')
    async def set_duress_pin(body: PinIn, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        _, user = who
        if not body.pin.isdigit() or not body.pin.isascii() or len(body.pin) < config.duress_pin_min_length:
            raise Refusal('pin_invalid')
        user.duress_pin_hash = hash_pin(body.pin)
        await s.commit()
        logs.event('duress_pin_set', user=user.id)
        return {'duress_pin': True}

    @app.delete('/api/duress-pin')
    async def clear_duress_pin(who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        _, user = who
        user.duress_pin_hash = None
        await s.commit()
        logs.event('duress_pin_cleared', user=user.id)
        return {'duress_pin': False}

    # ------------------------------------------------------------------------------------------------ UTC
    utc_spaces = utc_space_config.load(config.deployment.utc_spaces_file)
    app.include_router(utc_routes.build_router(config, db, current, lambda: utc_spaces, **(utc_sources or {})))
    app.state.utc_spaces = utc_spaces
    # The encryption worker's intake, on the internal network only (see utc/intake.py).
    app.include_router(utc_intake.build_intake_router(config, db, lambda: utc_spaces))

    # ------------------------------------------------------------------------------------------------ the web client
    if static_dir and static_dir.is_dir():
        root = static_dir.resolve()
        index = root / 'index.html'

        @app.get('/{path:path}', include_in_schema=False)
        async def client(path: str):
            if path.startswith('api/'):
                return JSONResponse({'error': 'not_found'}, status_code=404)
            target = (root / path).resolve()
            if path and target.is_file() and root in target.parents:
                cache = 'public, max-age=31536000, immutable' if '/immutable/' in f'/{path}' else 'no-cache'
                return FileResponse(target, headers={'Cache-Control': cache})
            return FileResponse(index, headers={'Cache-Control': 'no-cache'})

    return app


def _server_secret() -> bytes:
    """A secret used only to make up stable fake sign-in options for unknown names. From a file in production; a
    random one per process otherwise (then fake options change at restart, which reveals little)."""
    path = os.environ.get('FLYP_SERVER_SECRET_FILE')
    if path:
        return Path(path).read_bytes().strip()
    return secrets.token_bytes(32)


def _content_security_policy(static_dir: Path | None) -> str:
    """Scripts only from our own origin, plus the hashes of the client's inline start-up scripts."""
    hashes = []
    index = static_dir / 'index.html' if static_dir else None
    if index and index.is_file():
        import base64
        for body in re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>', index.read_text(encoding='utf-8'), re.S):
            if body.strip():
                digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
                hashes.append(f"'sha256-{digest}'")
    script = ' '.join(["'self'", *hashes])
    return (f"default-src 'self'; script-src {script}; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")


__all__ = ['create_app', 'Base']
