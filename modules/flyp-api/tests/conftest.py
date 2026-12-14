"""Test set-up: the API on a fresh SQLite database per test, a fake clock and software passkeys."""
from __future__ import annotations

import asyncio
import datetime as dt
import os
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from flyp_api.app import create_app  # noqa: E402
from flyp_api.models import Base  # noqa: E402
from flyp_api.security import b64url, from_b64url  # noqa: E402
from flyp_api.settings import Config, Deployment  # noqa: E402
from softauthn import SoftPasskey  # noqa: E402

RP_ID, ORIGIN = 'localhost', 'http://localhost:5173'
WRAP_INFO = b'flyp/space-key-wrap/v1'
WRAP_AAD = b'flyp/space-key/v1'


def wrapping_key(prf_output: bytes, credential_id: bytes) -> bytes:
    """The same derivation as the browser (modules/web/src/lib/crypto.ts)."""
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=credential_id, info=WRAP_INFO).derive(prf_output)


def wrap(space_key: bytes, prf_output: bytes, credential_id: bytes) -> dict:
    iv = os.urandom(12)
    ct = AESGCM(wrapping_key(prf_output, credential_id)).encrypt(iv, space_key, WRAP_AAD)
    return {'iv': b64url(iv), 'ciphertext': b64url(ct), 'version': 1}


def unwrap(wrapped: dict, prf_output: bytes, credential_id: bytes) -> bytes:
    return AESGCM(wrapping_key(prf_output, credential_id)).decrypt(
        from_b64url(wrapped['iv']), from_b64url(wrapped['ciphertext']), WRAP_AAD)


class Clock:
    def __init__(self):
        self.at = dt.datetime(2026, 12, 14, 8, 0, tzinfo=dt.timezone.utc)

    def __call__(self):
        return self.at

    def advance(self, **kw):
        self.at += dt.timedelta(**kw)


class Api:
    """A browser: one cookie jar, our origin on every changing request."""

    def __init__(self, client: TestClient):
        self.c = client

    def post(self, path, body=None):
        return self.c.post(path, json=body or {}, headers={'Origin': ORIGIN})

    def put(self, path, body=None):
        return self.c.put(path, json=body or {}, headers={'Origin': ORIGIN})

    def delete(self, path):
        return self.c.delete(path, headers={'Origin': ORIGIN})

    def get(self, path):
        return self.c.get(path)

    # --- flows a browser runs
    def register(self, username, passkey: SoftPasskey):
        r = self.post('/api/register/options', {'username': username, 'display_name': username.title()})
        assert r.status_code == 200, r.text
        o = r.json()
        r = self.post('/api/register/verify',
                      {'challenge_id': o['challenge_id'], 'credential': passkey.create(o['options'])})
        assert r.status_code == 200, r.text
        return r.json()

    def signin(self, username, passkey: SoftPasskey, pin=''):
        o = self.post('/api/signin/options', {'username': username}).json()
        assertion, prf = passkey.get(o['options'])
        r = self.post('/api/signin/verify', {'challenge_id': o['challenge_id'], 'credential': assertion, 'pin': pin})
        return r, prf

    def prove(self, passkey: SoftPasskey):
        o = self.post('/api/prove/options', {'credential_id': b64url(passkey.credential_id)}).json()
        assertion, prf = passkey.get(o['options'])
        r = self.post('/api/prove/verify', {'challenge_id': o['challenge_id'], 'credential': assertion})
        assert r.status_code == 200, r.text
        return r.json(), prf

    def add_passkey(self, passkey: SoftPasskey):
        o = self.post('/api/passkeys/options').json()
        r = self.post('/api/passkeys/verify',
                      {'challenge_id': o['challenge_id'], 'credential': passkey.create(o['options'])})
        assert r.status_code == 200, r.text
        return r.json()

    def store_wrapped(self, passkey: SoftPasskey, wrapped: dict):
        return self.put('/api/space/wrapped-keys/' + b64url(passkey.credential_id), wrapped)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def make_app(tmp_path, clock):
    def build(**values):
        config = Config(Deployment(rp_id=RP_ID, origin=ORIGIN, cookie_secure=False,
                                   database_url=f'sqlite+aiosqlite:///{tmp_path / "t.sqlite"}')).with_values(**values)
        app = create_app(config, clock=clock, server_secret=b'test-secret')

        async def init():
            async with app.state.engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        asyncio.run(init())
        return app
    return build


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def browser(app):
    with TestClient(app) as client:
        yield Api(client)


@pytest.fixture
def second_browser(app):
    with TestClient(app) as client:
        yield Api(client)


@pytest.fixture
def passkey():
    return SoftPasskey(RP_ID, ORIGIN)


@pytest.fixture
def passkey2():
    return SoftPasskey(RP_ID, ORIGIN)
