import assert from 'node:assert/strict';
import test from 'node:test';

import { SETTINGS, SettingError, fromEnvironment } from '../src/settings.mjs';

test('every setting has its default when unset, and its range is checked', () => {
  const values = fromEnvironment({});
  for (const [name, s] of Object.entries(SETTINGS)) {
    assert.equal(values[name], s.default);
    assert.ok(s.min <= s.default && s.default <= s.max);
  }
  assert.equal(fromEnvironment({ FLYP_UTC_CRYPTO_DECRYPT_WAIT_SECONDS: '60' }).utc_crypto_decrypt_wait_seconds, 60);
  assert.throws(() => fromEnvironment({ FLYP_UTC_CRYPTO_DECRYPT_WAIT_SECONDS: '61' }), SettingError);
  assert.throws(() => fromEnvironment({ FLYP_UTC_CHAT_WAIT_SECONDS: 'soon' }), /whole number/);
});
