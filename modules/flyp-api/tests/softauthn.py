"""A software passkey for tests: makes WebAuthn registration and sign-in responses (P-256, "none" attestation) the
way a browser would post them, and computes the PRF output the browser would get (the hmac-secret construction:
HMAC-SHA256 of the salt, prefixed "WebAuthn PRF" and a zero byte, under a per-passkey secret)."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import struct

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from flyp_api.security import b64url, from_b64url


class SoftPasskey:
    def __init__(self, rp_id: str, origin: str):
        self.rp_id, self.origin = rp_id, origin
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = os.urandom(32)
        self.prf_secret = os.urandom(32)
        self.sign_count = 0

    def _cose(self) -> bytes:
        numbers = self.key.public_key().public_numbers()
        return cbor2.dumps({1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, 'big'), -3: numbers.y.to_bytes(32, 'big')})

    def _client_data(self, kind: str, challenge: str) -> bytes:
        return json.dumps({'type': kind, 'challenge': challenge, 'origin': self.origin,
                           'crossOrigin': False}).encode()

    def prf(self, salt_b64url: str) -> bytes:
        salt = hashlib.sha256(b'WebAuthn PRF\x00' + from_b64url(salt_b64url)).digest()
        return hmac.new(self.prf_secret, salt, hashlib.sha256).digest()

    def create(self, options: dict, with_prf: bool = False) -> dict:
        rp_hash = hashlib.sha256(self.rp_id.encode()).digest()
        auth_data = (rp_hash + bytes([0x45]) + struct.pack('>I', self.sign_count) + bytes(16)
                     + struct.pack('>H', len(self.credential_id)) + self.credential_id + self._cose())
        attestation = cbor2.dumps({'fmt': 'none', 'attStmt': {}, 'authData': auth_data})
        ext = {}
        if with_prf:  # what a careless client would post
            ext = {'prf': {'enabled': True, 'results': {'first': b64url(self.prf(options['extensions']['prf']['eval']['first']))}}}
        return {
            'id': b64url(self.credential_id), 'rawId': b64url(self.credential_id), 'type': 'public-key',
            'response': {'clientDataJSON': b64url(self._client_data('webauthn.create', options['challenge'])),
                         'attestationObject': b64url(attestation), 'transports': ['internal']},
            'clientExtensionResults': ext, 'authenticatorAttachment': 'platform',
        }

    def get(self, options: dict, with_prf: bool = False) -> tuple[dict, bytes]:
        """The posted assertion (with `prf` removed unless `with_prf`) and the PRF output kept in the browser."""
        self.sign_count += 1
        rp_hash = hashlib.sha256(self.rp_id.encode()).digest()
        auth_data = rp_hash + bytes([0x05]) + struct.pack('>I', self.sign_count)
        client_data = self._client_data('webauthn.get', options['challenge'])
        signature = self.key.sign(auth_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256()))
        prf_output = self.prf(options['extensions']['prf']['eval']['first'])
        ext = {'prf': {'results': {'first': b64url(prf_output)}}} if with_prf else {}
        return {
            'id': b64url(self.credential_id), 'rawId': b64url(self.credential_id), 'type': 'public-key',
            'response': {'clientDataJSON': b64url(client_data), 'authenticatorData': b64url(auth_data),
                         'signature': b64url(signature), 'userHandle': None},
            'clientExtensionResults': ext, 'authenticatorAttachment': 'platform',
        }, prf_output
