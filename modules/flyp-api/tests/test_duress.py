"""The duress PIN at sign-in deletes the wrapped keys, ends every session and shows the agreed message."""
import asyncio
import os

from conftest import Api, unwrap, wrap
from fastapi.testclient import TestClient
from sqlalchemy import text

from softauthn import SoftPasskey

# Word for word from docs/guides/flyp-design.md, "Duress lock".
DURESS = ('The key on this device has been deleted. Your data can no longer be opened. '
          'If you nominated key-trustees, you can ask them to help you recover it.')


def ready_space(browser, passkey, passkey2):
    browser.register('asha', passkey)
    key = os.urandom(32)
    _, prf = browser.prove(passkey)
    browser.store_wrapped(passkey, wrap(key, prf, passkey.credential_id))
    browser.add_passkey(passkey2)
    _, prf2 = browser.prove(passkey2)
    assert browser.store_wrapped(passkey2, wrap(key, prf2, passkey2.credential_id)).json()['state'] == 'ready'
    assert browser.put('/api/duress-pin', {'pin': '493817'}).status_code == 200
    return key


def test_duress_pin_deletes_keys_and_ends_sessions(app, passkey, passkey2):
    with TestClient(app) as c1, TestClient(app) as c2:
        other, b = Api(c1), Api(c2)
        ready_space(other, passkey, passkey2)
        r, _ = b.signin('asha', passkey, pin='493817')
        assert r.status_code == 200
        assert r.json() == {'status': 'key_deleted', 'message': DURESS}
        assert other.get('/api/session').status_code == 401
        assert b.get('/api/session').status_code == 401
        # a later sign-in finds no wrapped key and a closed space; a new space cannot be set up over it
        r, _ = b.signin('asha', passkey2)
        assert r.json()['wrapped_key'] is None
        assert r.json()['space']['state'] == 'closed_by_duress' and r.json()['space']['wrapped_count'] == 0
        b.prove(passkey2)
        r = b.store_wrapped(passkey2, wrap(os.urandom(32), os.urandom(32), passkey2.credential_id))
        assert r.json() == {'error': 'space_closed_by_duress'}


def test_wrong_pin_signs_in_normally(browser, passkey, passkey2):
    key = ready_space(browser, passkey, passkey2)
    browser.post('/api/signout')
    r, prf = browser.signin('asha', passkey, pin='111111')
    assert r.json()['status'] == 'signed_in'
    assert unwrap(r.json()['wrapped_key'], prf, passkey.credential_id) == key


def test_pin_without_a_valid_passkey_does_nothing(browser, passkey, passkey2):
    ready_space(browser, passkey, passkey2)
    browser.post('/api/signout')
    stranger = SoftPasskey(passkey.rp_id, passkey.origin)
    stranger.credential_id = passkey.credential_id  # claims to be the passkey, but signs with another key
    r, _ = browser.signin('asha', stranger, pin='493817')
    assert r.json() == {'error': 'passkey_not_verified'}
    r, _ = browser.signin('asha', passkey)
    assert r.json()['space']['state'] == 'ready'


def test_pin_rules(browser, passkey):
    browser.register('asha', passkey)
    assert browser.put('/api/duress-pin', {'pin': '12345'}).json() == {'error': 'pin_invalid'}
    assert browser.put('/api/duress-pin', {'pin': '12345a'}).json() == {'error': 'pin_invalid'}
    assert browser.put('/api/duress-pin', {'pin': '123456'}).json() == {'duress_pin': True}
    assert browser.delete('/api/duress-pin').json() == {'duress_pin': False}


def test_pin_is_not_stored_in_clear(browser, passkey, app):
    browser.register('asha', passkey)
    browser.put('/api/duress-pin', {'pin': '493817'})

    async def read():
        async with app.state.engine.connect() as conn:
            return (await conn.execute(text('SELECT duress_pin_hash FROM users'))).scalar_one()
    stored = asyncio.run(read())
    assert b'493817' not in stored and len(stored) == 48
