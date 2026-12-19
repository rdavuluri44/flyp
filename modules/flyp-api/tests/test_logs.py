"""Logs are JSON lines with whitelisted fields only; no secrets or names reach them."""
import json
import logging
import os

import pytest
from conftest import wrap

from flyp_api import logs
from flyp_api.security import b64url


def test_unknown_fields_are_refused():
    with pytest.raises(ValueError):
        logs.event('x', pin='123456')


def test_a_full_flow_logs_no_secrets(browser, passkey):
    records = []

    class Keep(logging.Handler):
        def emit(self, record):
            records.append(logs.JsonFormatter().format(record))
    handler = Keep()
    logging.getLogger('flyp_api').addHandler(handler)
    try:
        browser.register('asha', passkey)
        _, prf = browser.prove(passkey)
        browser.store_wrapped(passkey, wrap(os.urandom(32), prf, passkey.credential_id))
        browser.put('/api/duress-pin', {'pin': '493817'})
    finally:
        logging.getLogger('flyp_api').removeHandler(handler)
    lines = [json.loads(x) for x in records]
    assert any(x['event'] == 'user_registered' for x in lines)
    text = '\n'.join(records)
    assert 'asha' not in text and '493817' not in text and prf.hex() not in text
    assert b64url(passkey.credential_id) not in text and '/api/space/wrapped-keys/{credential_id}' in text
