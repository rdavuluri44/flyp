import assert from 'node:assert/strict';
import test from 'node:test';

import { IntakeError, hand } from '../src/intake.mjs';

const body = { rooms: { join: { '!a:x': { timeline: { events: [{ content: { body: 'Secret plans' } }] } } } } };

test('the batch goes to the space intake with the internal secret', async () => {
  let seen;
  const fetchImpl = async (url, init) => {
    seen = { url, init };
    return new Response(JSON.stringify({ count: 1, join: ['!b:x'] }), { status: 200 });
  };
  const out = await hand({ url: 'http://api:8000', secret: 's3', space: 'home', body, fetchImpl });
  assert.deepEqual(out, { count: 1, join: ['!b:x'] });
  assert.equal(seen.url, 'http://api:8000/internal/utc/home/chat');
  assert.equal(seen.init.headers.authorization, 'Bearer s3');
  assert.deepEqual(JSON.parse(seen.init.body), body);
});

test('a refusal or an unreachable API is an error with a code and no content', async () => {
  const refused = async () => new Response(JSON.stringify({ error: 'utc_intake_refused' }), { status: 401 });
  await assert.rejects(hand({ url: 'http://api', secret: 'x', space: 'home', body, fetchImpl: refused }), (error) => {
    assert.ok(error instanceof IntakeError);
    assert.equal(error.code, 'utc_intake_refused');
    assert.equal(error.status, 401);
    assert.ok(!error.message.includes('Secret plans'));
    return true;
  });
  const down = async () => { throw new TypeError('fetch failed: Secret plans'); };
  await assert.rejects(hand({ url: 'http://api', secret: 'x', space: 'home', body, fetchImpl: down }),
    (error) => error.code === 'intake_unreachable' && !error.message.includes('Secret'));
});
