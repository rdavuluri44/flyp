// One space's Matrix device: matrix-js-sdk with the Rust crypto, its store kept on disk (store.mjs), its events
// handed to the Flyp API's intake (handoff.mjs, intake.mjs), replies and joins on request (server.mjs).
//
// What the device does with trust, and what it does not do:
// - it uploads its own device keys and one-time keys (as every Matrix device does), so others can share room keys
//   with it;
// - it verifies nobody and cross-signs nothing: it has no access to the owner's cross-signing keys, and the design
//   leaves verification to the owner (in their own Matrix app, which can verify this device);
// - it encrypts to every device of the room's members, verified or not (matrix-js-sdk's default), like Element;
// - it asks the owner's other devices for missing room keys (room key requests); those answer only once the owner
//   has verified this device.

import fs from 'node:fs';

import * as sdk from 'matrix-js-sdk';

import { batch, isEmpty } from './handoff.mjs';
import { hand } from './intake.mjs';
import { errorKind, event } from './log.mjs';
import { DiskStore, unwatch, watch } from './store.mjs';

const RETRY_MS = 5000;

export function readKey(file) {
  const hex = fs.readFileSync(file, 'utf8').trim();
  if (!/^[0-9a-f]{64}$/i.test(hex)) throw new Error('store key must be 64 hexadecimal characters');
  return Uint8Array.from(Buffer.from(hex, 'hex'));
}

/** A Matrix client with the Rust crypto whose store is read from and written to `file`. */
export async function openClient({ baseUrl, token, prefix, storageKey, file, delayMs, idb, IDBDatabase, onStoreError }) {
  const probe = sdk.createClient({ baseUrl, accessToken: token });
  const who = await probe.whoami();
  const disk = new DiskStore({ idb, file, prefix, delayMs, onError: onStoreError });
  const restored = await disk.load();
  watch(IDBDatabase, disk);
  const client = sdk.createClient({
    baseUrl, accessToken: token, userId: who.user_id, deviceId: who.device_id,
    pendingEventOrdering: sdk.PendingEventOrdering.Detached, // local echoes stay out of the timeline
  });
  await client.initRustCrypto({ useIndexedDB: true, cryptoDatabasePrefix: prefix, storageKey });
  const machine = client.getCrypto()?.olmMachine;
  if (machine && 'roomKeyRequestsEnabled' in machine) {
    // matrix-js-sdk turns room key requests off for Element; a server device has no other way to a missed key.
    machine.roomKeyRequestsEnabled = true;
  }
  return { client, disk, userId: who.user_id, deviceId: who.device_id, restored };
}

export class SpaceDevice {
  constructor({ space, settings, dep, secret, idb, IDBDatabase, handImpl = hand }) {
    Object.assign(this, { space, settings, dep, secret, idb, IDBDatabase, handImpl });
    this.name = space.name;
    this.state = 'stopped';
    this.pending = new Map(); // room id -> { room, events: Map event id -> MatrixEvent }
    this.invites = new Set(); // invitations already handed on (this run)
    this.joined = new Set();
    this.flushing = false;
    this.again = false;
    this.retry = null;
  }

  async start() {
    this.state = 'starting';
    const m = this.space.matrix;
    const { client, disk, userId, deviceId, restored } = await openClient({
      baseUrl: m.url,
      token: fs.readFileSync(m.token_file, 'utf8').trim(),
      prefix: `flyp-${this.name}`,
      storageKey: readKey(m.store_key_file),
      file: `${this.dep.storeDir}/${this.name}.store`,
      delayMs: this.settings.utc_crypto_store_write_ms,
      idb: this.idb,
      IDBDatabase: this.IDBDatabase,
      onStoreError: (error) => event('utc_crypto_store_failed', { space: this.name, code: errorKind(error) }, 'error'),
    });
    if (userId !== m.user_id) {
      client.stopClient();
      throw new Error('the token belongs to another Matrix account');
    }
    Object.assign(this, { client, disk, deviceId });
    client.on(sdk.RoomEvent.Timeline, (ev, room, toStart, removed) => {
      if (room && !toStart && !removed) this.queue(room, ev);
    });
    client.on(sdk.MatrixEventEvent.Decrypted, (ev, error) => {
      // Also when a room key arrives late: the message is handed on again, now readable.
      const room = !error && ev.getRoomId() ? client.getRoom(ev.getRoomId()) : null;
      if (room && room.getMyMembership() === 'join') {
        this.queue(room, ev);
        this.scheduleFlush();
      }
    });
    client.on(sdk.ClientEvent.Sync, (state, _prev, data) => {
      if (state === 'PREPARED' || state === 'SYNCING') {
        if (this.state !== 'syncing') event('utc_crypto_syncing', { space: this.name, store: restored ? 'restored' : 'new' });
        this.state = 'syncing';
        this.scheduleFlush();
      } else if (state === 'ERROR') {
        this.state = 'error';
        event('utc_source_failed', { space: this.name, source: 'matrix', code: errorKind(data?.error) }, 'warn');
      }
    });
    await client.startClient({
      initialSyncLimit: this.settings.utc_crypto_initial_sync_limit,
      pollTimeout: this.settings.utc_chat_wait_seconds * 1000,
      lazyLoadMembers: false,
      threadSupport: false,
    });
  }

  queue(room, ev) {
    const id = ev.getId();
    if (!id || id.startsWith('~')) return;
    let entry = this.pending.get(room.roomId);
    if (!entry) this.pending.set(room.roomId, (entry = { room, events: new Map() }));
    entry.events.set(id, ev);
  }

  scheduleFlush(delay = 0) {
    setTimeout(() => this.flush().catch((error) => {
      event('utc_crypto_flush_failed', { space: this.name, code: errorKind(error) }, 'error');
    }), delay);
  }

  async waitDecrypted(ev) {
    const promise = ev.getDecryptionPromise?.();
    if (!promise) return;
    const wait = this.settings.utc_crypto_decrypt_wait_seconds * 1000;
    let timer;
    await Promise.race([promise.catch(() => {}), new Promise((r) => (timer = setTimeout(r, wait)))]);
    clearTimeout(timer);
  }

  async flush() {
    if (this.flushing) {
      this.again = true;
      return;
    }
    this.flushing = true;
    try {
      do {
        this.again = false;
        await this.flushOnce();
      } while (this.again);
    } finally {
      this.flushing = false;
    }
  }

  async flushOnce() {
    const pending = this.pending;
    this.pending = new Map();
    await Promise.all([...pending.values()].flatMap(({ events }) => [...events.values()].map((ev) => this.waitDecrypted(ev))));
    const invites = new Map();
    const leaves = [];
    for (const room of this.client.getRooms()) {
      const membership = room.getMyMembership();
      if (membership === 'invite' && !this.invites.has(room.roomId)) invites.set(room.roomId, room);
      if (membership === 'join') this.joined.add(room.roomId);
      if ((membership === 'leave' || membership === 'ban') && this.joined.has(room.roomId)) leaves.push(room.roomId);
    }
    const joined = new Map([...pending].map(([id, { room, events }]) => [id, { room, events: [...events.values()] }]));
    const body = batch({ joined, invites, leaves });
    if (isEmpty(body)) return;
    let result;
    try {
      result = await this.handImpl({ url: this.dep.intakeUrl, secret: this.secret, space: this.name, body });
    } catch (error) {
      // Keep what was not handed on; try again shortly (the API may be restarting).
      for (const [id, { room, events }] of pending) for (const ev of events.values()) this.queue(room, ev);
      event('utc_intake_failed', { space: this.name, code: error.code || errorKind(error), status: error.status || 0 }, 'warn');
      if (!this.retry) {
        this.retry = setTimeout(() => {
          this.retry = null;
          this.scheduleFlush();
        }, RETRY_MS);
      }
      return;
    }
    for (const id of invites.keys()) this.invites.add(id);
    for (const id of leaves) this.joined.delete(id);
    if (result.count) event('utc_handed_on', { space: this.name, count: result.count });
    for (const roomId of result.join) {
      try {
        await this.client.joinRoom(roomId);
      } catch (error) {
        event('utc_join_failed', { space: this.name, source: 'matrix', code: errorKind(error) }, 'warn');
      }
    }
  }

  ready() {
    return this.state === 'syncing' && this.client;
  }

  async send(roomId, text, replyTo) {
    const content = { msgtype: 'm.text', body: text };
    if (replyTo) content['m.relates_to'] = { 'm.in_reply_to': { event_id: replyTo } };
    // matrix-js-sdk encrypts when the room is encrypted (and shares the room key with the members' devices first).
    const result = await this.client.sendEvent(roomId, 'm.room.message', content);
    return result.event_id;
  }

  async join(roomId) {
    await this.client.joinRoom(roomId);
  }

  async stop() {
    this.state = 'stopped';
    if (this.retry) clearTimeout(this.retry);
    this.client?.stopClient();
    if (this.disk) {
      await this.disk.close();
      unwatch(this.disk);
    }
  }
}
