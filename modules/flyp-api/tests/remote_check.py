"""Check a deployed Flyp API end to end with software passkeys (no browser):

    python tests/remote_check.py https://app.<domain> --ca <ca.crt>

Registers a throw-away user, sets up a space with two passkeys, signs in with each and unwraps the space key, checks
that a PRF output is refused, that a second sign-in ends the first session, and the duress path. Prints one line
per step; exits 1 on the first failure. The user it creates stays in the database (its name starts with `check-`).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from conftest import unwrap, wrap  # noqa: E402
from softauthn import SoftPasskey  # noqa: E402

from flyp_api.security import DURESS_MESSAGE, b64url  # noqa: E402


class Browser:
    def __init__(self, origin: str, ca: str | bool):
        self.origin = origin
        self.c = httpx.Client(base_url=origin, verify=ca, timeout=20)

    def post(self, path, body=None):
        return self.c.post(path, json=body or {}, headers={'Origin': self.origin})

    def put(self, path, body):
        return self.c.put(path, json=body, headers={'Origin': self.origin})

    def prove(self, pk):
        o = self.post('/api/prove/options', {'credential_id': b64url(pk.credential_id)}).json()
        a, prf = pk.get(o['options'])
        r = self.post('/api/prove/verify', {'challenge_id': o['challenge_id'], 'credential': a})
        assert r.status_code == 200, r.text
        return prf

    def signin(self, user, pk, pin=''):
        o = self.post('/api/signin/options', {'username': user}).json()
        a, prf = pk.get(o['options'])
        return self.post('/api/signin/verify', {'challenge_id': o['challenge_id'], 'credential': a, 'pin': pin}), prf


def step(text, ok):
    print(('ok    ' if ok else 'FAIL  ') + text)
    if not ok:
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('origin')
    ap.add_argument('--ca', default=True)
    args = ap.parse_args()
    origin = args.origin.rstrip('/')
    rp_id = urlparse(origin).hostname
    pk1, pk2 = SoftPasskey(rp_id, origin), SoftPasskey(rp_id, origin)
    user = 'check-' + os.urandom(4).hex()
    a, b = Browser(origin, args.ca), Browser(origin, args.ca)

    r = a.c.get('/api/health')
    step(f'health {r.json()}', r.status_code == 200)
    page = a.c.get('/')
    step('web client served with a script policy', page.status_code == 200 and 'script-src' in
         page.headers.get('content-security-policy', ''))

    o = a.post('/api/register/options', {'username': user}).json()
    r = a.post('/api/register/verify', {'challenge_id': o['challenge_id'], 'credential': pk1.create(o['options'], with_prf=True)})
    step('registration carrying a PRF output refused', r.json() == {'error': 'prf_output_posted'})
    o = a.post('/api/register/options', {'username': user}).json()
    r = a.post('/api/register/verify', {'challenge_id': o['challenge_id'], 'credential': pk1.create(o['options'])})
    step('registered with passkey 1', r.status_code == 200)
    step('session cookie is __Host-, Secure, HttpOnly, SameSite=Strict',
         all(x in r.headers['set-cookie'] for x in ('__Host-flyp=', 'Secure', 'HttpOnly', 'SameSite=strict')))

    key = os.urandom(32)
    prf1 = a.prove(pk1)
    r = a.put('/api/space/wrapped-keys/' + b64url(pk1.credential_id), wrap(key, prf1, pk1.credential_id))
    step(f'wrapped copy 1 stored, state {r.json().get("state")}', r.json().get('state') == 'setting_up')
    o = a.post('/api/passkeys/options').json()
    r = a.post('/api/passkeys/verify', {'challenge_id': o['challenge_id'], 'credential': pk2.create(o['options'])})
    step('passkey 2 added', r.status_code == 200)
    prf2 = a.prove(pk2)
    r = a.put('/api/space/wrapped-keys/' + b64url(pk2.credential_id), wrap(key, prf2, pk2.credential_id))
    step(f'wrapped copy 2 stored, state {r.json().get("state")}', r.json().get('state') == 'ready')

    for n, pk in ((1, pk1), (2, pk2)):
        r, prf = b.signin(user, pk)
        step(f'signed in with passkey {n} and unwrapped the same space key',
             unwrap(r.json()['wrapped_key'], prf, pk.credential_id) == key)
    step('the first browser was signed out (one session at a time)', a.c.get('/api/session').status_code == 401)

    r = b.put('/api/duress-pin', {'pin': '482913'})
    step('duress PIN set', r.status_code == 200)
    r, _ = a.signin(user, pk1, pin='482913')
    step('duress sign-in returns the agreed message', r.json() == {'status': 'key_deleted', 'message': DURESS_MESSAGE})
    step('other session ended', b.c.get('/api/session').status_code == 401)
    r, _ = a.signin(user, pk2)
    step('later sign-in: no wrapped key, space closed',
         r.json()['wrapped_key'] is None and r.json()['space']['state'] == 'closed_by_duress')
    print(f'all steps passed (user {user})')


if __name__ == '__main__':
    main()
