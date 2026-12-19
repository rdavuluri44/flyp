"""Wrapped space keys: one per passkey, opaque to the server, at least `min_passkeys` before a space is set up."""
import asyncio
import os

from conftest import Api, unwrap, wrap
from fastapi.testclient import TestClient
from sqlalchemy import text

from flyp_api.security import b64url


def setup_two(browser, passkey, passkey2):
    browser.register('asha', passkey)
    space_key = os.urandom(32)
    _, prf1 = browser.prove(passkey)
    r = browser.store_wrapped(passkey, wrap(space_key, prf1, passkey.credential_id))
    assert r.status_code == 200 and r.json()['state'] == 'setting_up'
    browser.add_passkey(passkey2)
    _, prf2 = browser.prove(passkey2)
    r = browser.store_wrapped(passkey2, wrap(space_key, prf2, passkey2.credential_id))
    assert r.status_code == 200, r.text
    return space_key, r.json()


def test_two_passkeys_set_up_the_space_and_each_unwraps_it(browser, passkey, passkey2):
    space_key, state = setup_two(browser, passkey, passkey2)
    assert state['state'] == 'ready' and state['wrapped_count'] == 2
    for pk in (passkey, passkey2):
        browser.post('/api/signout')
        r, prf = browser.signin('asha', pk)
        assert r.status_code == 200
        assert unwrap(r.json()['wrapped_key'], prf, pk.credential_id) == space_key


def test_server_never_holds_space_key_or_prf_output(browser, passkey, passkey2, app):
    space_key, _ = setup_two(browser, passkey, passkey2)
    prf1 = passkey.prf(browser.get('/api/session').json()['prf_salt'])

    async def dump():
        blob = b''
        async with app.state.engine.connect() as conn:
            for table in ('users', 'credentials', 'wrapped_keys', 'sessions', 'challenges'):
                for row in (await conn.execute(text(f'SELECT * FROM {table}'))).all():
                    blob += repr(tuple(row)).encode()
        return blob
    blob = asyncio.run(dump())
    for secret in (space_key, prf1):
        assert secret not in blob and secret.hex().encode() not in blob and b64url(secret).encode() not in blob


def test_one_passkey_is_not_enough_by_default(browser, passkey):
    browser.register('asha', passkey)
    _, prf = browser.prove(passkey)
    r = browser.store_wrapped(passkey, wrap(os.urandom(32), prf, passkey.credential_id))
    assert r.json()['state'] == 'setting_up'


def test_min_passkeys_setting(make_app, passkey):
    with TestClient(make_app(min_passkeys=1)) as c:
        b = Api(c)
        b.register('asha', passkey)
        _, prf = b.prove(passkey)
        assert b.store_wrapped(passkey, wrap(os.urandom(32), prf, passkey.credential_id)).json()['state'] == 'ready'


def test_wrapped_key_needs_a_proven_passkey(browser, passkey, passkey2):
    browser.register('asha', passkey)
    browser.add_passkey(passkey2)  # registered, but this session has not signed with it yet
    r = browser.store_wrapped(passkey2, wrap(os.urandom(32), os.urandom(32), passkey2.credential_id))
    assert r.status_code == 403 and r.json() == {'error': 'passkey_not_proven'}


def test_wrapped_key_is_never_replaced(browser, passkey):
    browser.register('asha', passkey)
    _, prf = browser.prove(passkey)
    assert browser.store_wrapped(passkey, wrap(os.urandom(32), prf, passkey.credential_id)).status_code == 200
    r = browser.store_wrapped(passkey, wrap(os.urandom(32), prf, passkey.credential_id))
    assert r.status_code == 409 and r.json() == {'error': 'wrapped_key_exists'}


def test_wrapped_key_shape_is_checked(browser, passkey):
    browser.register('asha', passkey)
    r = browser.store_wrapped(passkey, {'iv': b64url(os.urandom(12)), 'ciphertext': b64url(os.urandom(20)),
                                        'version': 1})
    assert r.json() == {'error': 'bad_wrapped_key'}


def test_other_users_passkey_cannot_be_used(browser, second_browser, passkey, passkey2):
    browser.register('asha', passkey)
    second_browser.register('ravi', passkey2)
    r = browser.store_wrapped(passkey2, wrap(os.urandom(32), os.urandom(32), passkey2.credential_id))
    assert r.status_code == 404 and r.json() == {'error': 'unknown_passkey'}


def test_unknown_user_gets_plausible_options(browser):
    a = browser.post('/api/signin/options', {'username': 'nobody'}).json()['options']
    b = browser.post('/api/signin/options', {'username': 'nobody'}).json()['options']
    assert len(a['allowCredentials']) == 1
    assert a['allowCredentials'] == b['allowCredentials'] and a['extensions'] == b['extensions']
