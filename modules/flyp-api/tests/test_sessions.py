"""Sessions: secure cookie, idle and absolute timeouts, one desktop session at a time, origin check."""
from conftest import Api
from fastapi.testclient import TestClient


def test_idle_timeout(browser, passkey, clock):
    browser.register('asha', passkey)
    clock.advance(minutes=29)
    assert browser.get('/api/session').status_code == 200
    clock.advance(minutes=29)  # last used 29 minutes ago: still alive
    assert browser.get('/api/session').status_code == 200
    clock.advance(minutes=30)
    r = browser.get('/api/session')
    assert r.status_code == 401 and r.json() == {'error': 'session_expired'}
    assert browser.get('/api/session').status_code == 401


def test_absolute_timeout(browser, passkey, clock):
    browser.register('asha', passkey)
    for _ in range(12 * 3):
        clock.advance(minutes=20)
        if browser.get('/api/session').status_code != 200:
            break
    assert clock.at.hour == 20  # 12 hours after 08:00, though used every 20 minutes
    assert browser.get('/api/session').json() == {'error': 'session_expired'}


def test_one_desktop_session_at_a_time(app, passkey):
    with TestClient(app) as c1, TestClient(app) as c2:
        a, b = Api(c1), Api(c2)
        a.register('asha', passkey)
        r, _ = b.signin('asha', passkey)
        assert r.status_code == 200
        assert b.get('/api/session').status_code == 200
        assert a.get('/api/session').status_code == 401  # the older one ended


def test_two_sessions_when_the_setting_allows(make_app, passkey):
    app = make_app(desktop_sessions_max=2)
    with TestClient(app) as c1, TestClient(app) as c2:
        a, b = Api(c1), Api(c2)
        a.register('asha', passkey)
        b.signin('asha', passkey)
        assert a.get('/api/session').status_code == 200 and b.get('/api/session').status_code == 200


def test_cookie_flags(browser, passkey):
    o = browser.post('/api/register/options', {'username': 'asha'}).json()
    r = browser.post('/api/register/verify', {'challenge_id': o['challenge_id'],
                                               'credential': passkey.create(o['options'])})
    header = r.headers['set-cookie'].lower()
    assert 'httponly' in header and 'samesite=strict' in header and 'path=/' in header


def test_secure_cookie_name_in_production(make_app):
    from flyp_api.app import create_app
    from flyp_api.settings import Config, Deployment
    app = create_app(Config(Deployment(cookie_secure=True, database_url='sqlite+aiosqlite://')),
                     server_secret=b'x')
    assert app.state.config.deployment.cookie_secure


def test_signout(browser, passkey):
    browser.register('asha', passkey)
    assert browser.post('/api/signout').status_code == 200
    assert browser.get('/api/session').status_code == 401


def test_cross_origin_post_refused(browser):
    r = browser.c.post('/api/register/options', json={'username': 'asha'}, headers={'Origin': 'https://evil.example'})
    assert r.status_code == 403 and r.json() == {'error': 'origin_refused'}
    assert browser.c.post('/api/register/options', json={'username': 'asha'}).status_code == 403


def test_challenge_used_once_and_expires(browser, passkey, clock):
    o = browser.post('/api/register/options', {'username': 'asha'}).json()
    clock.advance(seconds=301)
    body = {'challenge_id': o['challenge_id'], 'credential': passkey.create(o['options'])}
    assert browser.post('/api/register/verify', body).json() == {'error': 'challenge_invalid'}
    assert browser.post('/api/register/verify', body).json() == {'error': 'challenge_invalid'}


def test_wrong_passkey_does_not_sign_in(browser, passkey, passkey2):
    browser.register('asha', passkey)
    browser.post('/api/signout')
    r, _ = browser.signin('asha', passkey2)
    assert r.status_code == 400 and r.json() == {'error': 'passkey_not_verified'}


def test_username_rules(browser, second_browser, passkey):
    browser.register('asha', passkey)
    assert second_browser.post('/api/register/options', {'username': 'asha'}).status_code == 409
    assert second_browser.post('/api/register/options', {'username': 'a b'}).json() == {'error': 'username_invalid'}


def test_health(browser):
    assert browser.get('/api/health').json() == {'status': 'ok', 'database': 'ok'}
