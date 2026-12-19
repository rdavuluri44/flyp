"""The PRF output unwraps the space key, so it must never reach the server."""
import os

from flyp_api.security import b64url, contains_prf


def test_options_carry_prf_salt(browser):
    o = browser.post('/api/register/options', {'username': 'asha'}).json()
    assert len(o['options']['extensions']['prf']['eval']['first']) == 43  # 32 bytes, base64url


def test_registration_with_prf_results_is_refused_and_stores_nothing(browser, passkey):
    o = browser.post('/api/register/options', {'username': 'asha'}).json()
    r = browser.post('/api/register/verify', {'challenge_id': o['challenge_id'],
                                               'credential': passkey.create(o['options'], with_prf=True)})
    assert r.status_code == 400 and r.json() == {'error': 'prf_output_posted'}
    assert browser.get('/api/session').status_code == 401
    browser.register('asha', passkey)  # nothing was created: the name is still free


def test_signin_with_prf_results_is_refused(browser, passkey):
    browser.register('asha', passkey)
    browser.post('/api/signout')
    o = browser.post('/api/signin/options', {'username': 'asha'}).json()
    assertion, prf = passkey.get(o['options'], with_prf=True)
    r = browser.post('/api/signin/verify', {'challenge_id': o['challenge_id'], 'credential': assertion})
    assert r.status_code == 400 and r.json() == {'error': 'prf_output_posted'}
    assert b64url(prf) not in r.text
    assert browser.get('/api/session').status_code == 401


def test_any_prf_key_anywhere_is_refused(browser, passkey):
    browser.register('asha', passkey)
    browser.post('/api/signout')
    o = browser.post('/api/signin/options', {'username': 'asha'}).json()
    assertion, _ = passkey.get(o['options'])
    assertion['clientExtensionResults'] = {'PRF': {'enabled': True}}
    r = browser.post('/api/signin/verify', {'challenge_id': o['challenge_id'], 'credential': assertion})
    assert r.json() == {'error': 'prf_output_posted'}


def test_prove_with_prf_results_is_refused(browser, passkey):
    browser.register('asha', passkey)
    o = browser.post('/api/prove/options', {'credential_id': b64url(passkey.credential_id)}).json()
    assertion, _ = passkey.get(o['options'], with_prf=True)
    r = browser.post('/api/prove/verify', {'challenge_id': o['challenge_id'], 'credential': assertion})
    assert r.json() == {'error': 'prf_output_posted'}


def test_contains_prf():
    assert contains_prf({'a': [{'b': {'prf': 1}}]})
    assert not contains_prf({'credProps': {'rk': True}, 'x': ['prf']})
    assert not contains_prf({'value': b64url(os.urandom(8))})
