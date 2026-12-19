import assert from 'node:assert/strict';
import test from 'node:test';

import { createServer } from '../src/server.mjs';

function fakeDevice(ready = true) {
  return {
    name: 'home', state: ready ? 'syncing' : 'starting', sent: [], joined: [],
    ready: () => ready,
    async send(roomId, text, replyTo) { this.sent.push([roomId, text, replyTo]); return '$new'; },
    async join(roomId) { this.joined.push(roomId); },
  };
}

async function withServer(devices, fn) {
  const server = createServer({ devices, secret: 's3cret' });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = (path, body, headers = { authorization: 'Bearer s3cret' }) =>
    fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json', ...headers }, body: JSON.stringify(body) })
      .then(async (r) => [r.status, await r.json()]);
  try {
    await fn(call, base);
  } finally {
    server.close();
  }
}

test('send and join for the API, with the internal secret only', async () => {
  const home = fakeDevice();
  await withServer(new Map([['home', home]]), async (call, base) => {
    assert.deepEqual(await call('/v1/spaces/home/send', { room_id: '!a:x', text: 'hi', reply_to: '$1' }), [200, { event_id: '$new' }]);
    assert.deepEqual(home.sent, [['!a:x', 'hi', '$1']]);
    assert.deepEqual(await call('/v1/spaces/home/join', { room_id: '!b:x' }), [200, {}]);
    assert.deepEqual(await call('/v1/spaces/home/join', { room_id: '!oIMk6YMrbiWOvqHNAlE1xQZk1paGHD4F4O8yFUGElUc' }), [200, {}]); // room version 12
    assert.deepEqual(home.joined, ['!b:x', '!oIMk6YMrbiWOvqHNAlE1xQZk1paGHD4F4O8yFUGElUc']);
    assert.deepEqual(await call('/v1/spaces/home/send', { room_id: '!a:x', text: 'hi' }, {}), [401, { error: 'utc_crypto_refused' }]);
    assert.deepEqual(await call('/v1/spaces/home/send', { room_id: '!a:x', text: 'hi' }, { authorization: 'Bearer nope' }),
      [401, { error: 'utc_crypto_refused' }]);
    assert.deepEqual(await call('/v1/spaces/home/send', { room_id: '!a:x', text: 'hi' },
      { authorization: 'Bearer s3cret', 'x-forwarded-for': '203.0.113.1' }), [401, { error: 'utc_crypto_refused' }]);
    assert.deepEqual(await call('/v1/spaces/other/send', { room_id: '!a:x', text: 'hi' }), [404, { error: 'utc_crypto_unknown_space' }]);
    assert.deepEqual(await call('/v1/spaces/home/send', { room_id: 'not-a-room', text: 'hi' }), [400, { error: 'utc_crypto_bad_request' }]);
    assert.deepEqual(await call('/v1/spaces/home/send', { room_id: '!a:x', text: '  ' }), [400, { error: 'utc_crypto_bad_request' }]);
    assert.deepEqual(await call('/v1/spaces/home/send', { room_id: '!a:x', text: 'x'.repeat(100001) }), [400, { error: 'utc_crypto_bad_request' }]);
    const health = await (await fetch(base + '/health')).json();
    assert.deepEqual(health, { spaces: { home: 'syncing' } });
  });
});

test('a device that is not syncing yet refuses with not ready', async () => {
  await withServer(new Map([['home', fakeDevice(false)]]), async (call) => {
    assert.deepEqual(await call('/v1/spaces/home/send', { room_id: '!a:x', text: 'hi' }), [503, { error: 'utc_crypto_not_ready' }]);
  });
});
