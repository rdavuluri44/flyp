import assert from 'node:assert/strict';
import test from 'node:test';

import { batch, eventJson, isEmpty } from '../src/handoff.mjs';
import { ev, member, room } from './fakes.mjs';

test('a decrypted message is handed on with its clear text, marked as encrypted', () => {
  const out = eventJson(ev({ content: { msgtype: 'm.text', body: 'Secret plans', 'm.relates_to': { x: 1 } }, encrypted: true }));
  assert.deepEqual(out, { type: 'm.room.message', sender: '@bob:chat.test', event_id: '$1', origin_server_ts: 1765700000000,
    content: { msgtype: 'm.text', body: 'Secret plans' }, flyp_encrypted: true });
});

test('a message still waiting for its key is handed on without any ciphertext', () => {
  const waiting = eventJson(ev({ type: 'm.room.encrypted', content: { ciphertext: 'AAAA', algorithm: 'm.megolm.v1.aes-sha2' }, encrypted: true }));
  assert.deepEqual(waiting.content, {});
  assert.equal(waiting.type, 'm.room.encrypted');
  assert.equal(waiting.flyp_encrypted, true);
  const failed = eventJson(ev({ type: 'm.room.message', content: { body: 'x' }, encrypted: true, failed: true }));
  assert.equal(failed.type, 'm.room.encrypted');
  assert.deepEqual(failed.content, {});
});

test('unencrypted messages, edits, local echoes and other events', () => {
  assert.equal(eventJson(ev({ content: { body: 'hi' } })).flyp_encrypted, undefined);
  assert.equal(eventJson(ev({ content: { body: '* hi', 'm.new_content': { body: 'hi' } } })).content['m.new_content'], true);
  assert.equal(eventJson(ev({ id: '~local', content: { body: 'hi' } })).event_id, undefined);
  assert.equal(eventJson(ev({ type: 'm.reaction' })), null);
});

test('a batch is shaped like a sync response: joined rooms with state, invitations, rooms left', () => {
  const me = '@me:chat.test';
  const encryption = ev({ id: '$e', type: 'm.room.encryption', stateKey: '', content: { algorithm: 'm.megolm.v1.aes-sha2' } });
  const joinedRoom = room('!a:chat.test', [member(me, 'Me'), member('@bob:chat.test', 'Bob'), encryption]);
  const invited = room('!b:chat.test', [member(me, 'Me', 'invite', '@bob:chat.test')], 'invite');
  const body = batch({
    joined: new Map([['!a:chat.test', { room: joinedRoom, events: [ev({ content: { body: 'hi' }, encrypted: true })] }]]),
    invites: new Map([['!b:chat.test', invited]]),
    leaves: ['!c:chat.test'],
  });
  const a = body.rooms.join['!a:chat.test'];
  assert.equal(a.timeline.events.length, 1);
  assert.deepEqual(a.state.events.map((e) => e.type), ['m.room.member', 'm.room.member', 'm.room.encryption']);
  const inv = body.rooms.invite['!b:chat.test'].invite_state.events[0];
  assert.deepEqual([inv.state_key, inv.sender, inv.content.membership], [me, '@bob:chat.test', 'invite']);
  assert.deepEqual(body.rooms.leave, { '!c:chat.test': {} });
  assert.equal(isEmpty(body), false);
  assert.equal(isEmpty(batch({})), true);
});

test('a photo or file is handed on with its media address, type, size and (encrypted) key, nothing else', () => {
  const file = { url: 'mxc://chat.test/abc', key: { k: 'KEY', alg: 'A256CTR', kty: 'oct', ext: true, key_ops: ['decrypt'] },
    iv: 'IV', hashes: { sha256: 'HASH' }, v: 'v2' };
  const out = eventJson(ev({ content: { msgtype: 'm.image', body: 'photo.jpg', file,
    info: { mimetype: 'image/jpeg', size: 1234, w: 10, thumbnail_file: { url: 'mxc://chat.test/t' } } }, encrypted: true }));
  assert.deepEqual(out.content, { msgtype: 'm.image', body: 'photo.jpg', info: { mimetype: 'image/jpeg', size: 1234 },
    file: { url: 'mxc://chat.test/abc', key: { k: 'KEY' }, iv: 'IV', hashes: { sha256: 'HASH' } } });
  const plain = eventJson(ev({ content: { msgtype: 'm.file', body: 'a.pdf', filename: 'a.pdf', url: 'mxc://chat.test/p' } }));
  assert.deepEqual(plain.content, { msgtype: 'm.file', body: 'a.pdf', url: 'mxc://chat.test/p', filename: 'a.pdf' });
  assert.equal(eventJson(ev({ content: { msgtype: 'm.text', body: 'hi', url: 'mxc://x/y' } })).content.url, undefined);
});
