import assert from 'node:assert/strict';
import test from 'node:test';

import { SpaceDevice } from '../src/device.mjs';
import { ev, member, room } from './fakes.mjs';

function device(handImpl) {
  const d = new SpaceDevice({
    space: { name: 'home', matrix: {} },
    settings: { utc_crypto_decrypt_wait_seconds: 1 },
    dep: { intakeUrl: 'http://api:8000' },
    secret: 'x',
    handImpl,
  });
  d.joinedByClient = [];
  d.rooms = [];
  d.client = { getRooms: () => d.rooms, joinRoom: async (id) => d.joinedByClient.push(id) };
  return d;
}

test('events are handed on once, invitations once, and the rooms the API names are joined', async () => {
  const calls = [];
  const d = device(async (args) => { calls.push(args); return { count: 2, join: ['!inv:x'] }; });
  const joined = room('!a:x', [member('@me:x', 'Me')]);
  d.rooms = [joined, room('!inv:x', [member('@me:x', 'Me', 'invite', '@bob:x')], 'invite')];
  d.queue(joined, ev({ id: '$1', content: { body: 'one' }, encrypted: true }));
  d.queue(joined, ev({ id: '$1', content: { body: 'one' }, encrypted: true })); // the same event twice: once
  await d.flush();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].space, 'home');
  assert.equal(calls[0].body.rooms.join['!a:x'].timeline.events.length, 1);
  assert.ok(calls[0].body.rooms.invite['!inv:x']);
  assert.deepEqual(d.joinedByClient, ['!inv:x']);
  await d.flush(); // nothing new: nothing handed on
  assert.equal(calls.length, 1);
});

test('when the intake fails, the events are kept for the next try and nothing of them is logged', async (t) => {
  const lines = [];
  t.mock.method(process.stderr, 'write', (line) => { lines.push(String(line)); return true; });
  let fail = true;
  const calls = [];
  const d = device(async (args) => {
    calls.push(args);
    if (fail) throw Object.assign(new Error('refused'), { code: 'utc_intake_refused', status: 401 });
    return { count: 1, join: [] };
  });
  const r = room('!a:x');
  d.queue(r, ev({ id: '$9', content: { body: 'Secret plans' }, encrypted: true }));
  await d.flush();
  clearTimeout(d.retry);
  d.retry = null;
  assert.equal(d.pending.get('!a:x').events.size, 1);
  assert.ok(lines.some((l) => l.includes('utc_intake_failed')));
  assert.ok(!lines.join('').includes('Secret plans'));
  fail = false;
  await d.flush();
  assert.equal(calls.length, 2);
  assert.equal(d.pending.size, 0);
});
