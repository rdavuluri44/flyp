// A test person's Matrix client with encryption, for the end-to-end check only (deployment/web/e2e-utc.sh runs it
// next to the Python check, which drives it over HTTP on the internal network). It plays the other side of an
// encrypted room: creates it, writes in it and reads (decrypts) what the space answered.
//
//   FLYP_E2E_TOKEN_FILE=... FLYP_E2E_KEY_FILE=... FLYP_E2E_STORE=... FLYP_E2E_SYNAPSE=http://flyp-synapse:8008 \
//     node e2e/person.mjs
//
//   GET  /ready                          -> {user_id, device_id}
//   POST /room  {invite, name}           -> {room_id}     (an encrypted direct chat)
//   POST /say   {room_id, text}          -> {event_id}
//   GET  /messages?room_id=...           -> {messages: [{event_id, sender, encrypted, body, reply_to}]}
// Prints step names only, never message text.

import 'fake-indexeddb/auto';

import fs from 'node:fs';
import http from 'node:http';

import * as sdk from 'matrix-js-sdk';
import { logger as sdkLogger } from 'matrix-js-sdk/lib/logger.js';

import { openClient, readKey } from '../src/device.mjs';

sdkLogger.setLevel?.('warn');
const env = process.env;
const { client, disk, userId, deviceId } = await openClient({
  baseUrl: env.FLYP_E2E_SYNAPSE || 'http://flyp-synapse:8008',
  token: fs.readFileSync(env.FLYP_E2E_TOKEN_FILE, 'utf8').trim(),
  prefix: 'flyp-e2e-person',
  storageKey: readKey(env.FLYP_E2E_KEY_FILE),
  file: env.FLYP_E2E_STORE,
  delayMs: 200,
  idb: globalThis.indexedDB,
  IDBDatabase: globalThis.IDBDatabase,
  onStoreError: () => console.error('store write failed'),
});
let syncing = false;
client.on(sdk.ClientEvent.Sync, (state) => { if (state === 'PREPARED' || state === 'SYNCING') syncing = true; });
await client.startClient({ initialSyncLimit: 30, pollTimeout: 10000, lazyLoadMembers: false });

async function waitFor(test, ms = 60000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const found = test();
    if (found) return found;
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error('timed out');
}

async function readBody(req) {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  return chunks.length ? JSON.parse(Buffer.concat(chunks).toString('utf8')) : {};
}

const server = http.createServer(async (req, res) => {
  const send = (status, body) => { res.writeHead(status, { 'content-type': 'application/json' }); res.end(JSON.stringify(body)); };
  try {
    const url = new URL(req.url, 'http://x');
    if (url.pathname === '/ready') return syncing ? send(200, { user_id: userId, device_id: deviceId }) : send(503, {});
    if (url.pathname === '/room' && req.method === 'POST') {
      const { invite, name } = await readBody(req);
      const { room_id: roomId } = await client.createRoom({
        preset: 'private_chat', is_direct: true, invite: [invite], name,
        initial_state: [{ type: 'm.room.encryption', state_key: '', content: { algorithm: 'm.megolm.v1.aes-sha2' } }],
      });
      await waitFor(() => client.getRoom(roomId)?.hasEncryptionStateEvent());
      console.log('room created (encrypted)');
      return send(200, { room_id: roomId });
    }
    if (url.pathname === '/say' && req.method === 'POST') {
      const { room_id: roomId, text } = await readBody(req);
      await waitFor(() => client.getRoom(roomId));
      const { event_id: eventId } = await client.sendEvent(roomId, 'm.room.message', { msgtype: 'm.text', body: text });
      console.log('message sent');
      return send(200, { event_id: eventId });
    }
    if (url.pathname === '/messages') {
      const room = client.getRoom(url.searchParams.get('room_id'));
      if (!room) return send(200, { messages: [] });
      const events = room.getLiveTimeline().getEvents().filter((e) => e.getType() === 'm.room.message' || e.isEncrypted());
      await Promise.all(events.map((e) => client.decryptEventIfNeeded(e).catch(() => {})));
      return send(200, { messages: events.map((e) => ({
        event_id: e.getId(), sender: e.getSender(), encrypted: e.isEncrypted(), type: e.getType(),
        failed: e.isDecryptionFailure(), body: e.getContent()?.body ?? null,
        reply_to: e.getContent()?.['m.relates_to']?.['m.in_reply_to']?.event_id ?? null,
      })) });
    }
    return send(404, {});
  } catch (error) {
    console.error('request failed:', error?.errcode || error?.name || 'Error');
    return send(500, { error: error?.errcode || 'failed' });
  }
});
server.listen(Number(env.FLYP_E2E_PORT || 8011), '0.0.0.0');
console.log(`test person ready on the internal network (${userId}, device ${deviceId})`);
process.on('SIGTERM', async () => { client.stopClient(); await disk.close().catch(() => {}); process.exit(0); });
