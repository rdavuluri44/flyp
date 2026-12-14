"""Small security helpers: the PRF rule, token and PIN hashing, base64url."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from typing import Any

DURESS_MESSAGE = ('The key on this device has been deleted. Your data can no longer be opened. '
                  'If you nominated key-trustees, you can ask them to help you recover it.')


class Refusal(Exception):
    """A request the API refuses, with a stable code (listed in the guide) and an HTTP status."""

    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code = code
        self.status = status


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def from_b64url(text: str) -> bytes:
    if not isinstance(text, str):
        raise Refusal('bad_encoding')
    try:
        return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))
    except (ValueError, TypeError):
        raise Refusal('bad_encoding') from None


def contains_prf(value: Any) -> bool:
    """True if any object inside `value` has a key named `prf` (any case)."""
    if isinstance(value, dict):
        return any((isinstance(k, str) and k.lower() == 'prf') or contains_prf(v) for k, v in value.items())
    if isinstance(value, list):
        return any(contains_prf(v) for v in value)
    return False


def refuse_prf_output(credential: Any) -> None:
    """The browser must delete `prf` from `clientExtensionResults` before posting a passkey response, because the
    PRF output is the secret that unwraps the space key. A response that still carries anything named `prf` is
    refused, whatever it holds, and is not verified or stored. The error never echoes the value."""
    if not isinstance(credential, dict):
        raise Refusal('bad_credential')
    if contains_prf(credential):
        raise Refusal('prf_output_posted')


def new_token() -> str:
    return b64url(secrets.token_bytes(32))


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode('ascii', 'replace')).digest()


# Duress PIN: scrypt with a random salt. Stored as salt (16 bytes) + hash (32 bytes).
_SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)


def hash_pin(pin: str) -> bytes:
    salt = secrets.token_bytes(16)
    return salt + hashlib.scrypt(pin.encode(), salt=salt, **_SCRYPT)


def pin_matches(pin: str, stored: bytes | None) -> bool:
    if not stored or not pin:
        return False
    salt, expected = stored[:16], stored[16:]
    return hmac.compare_digest(hashlib.scrypt(pin.encode(), salt=salt, **_SCRYPT), expected)
