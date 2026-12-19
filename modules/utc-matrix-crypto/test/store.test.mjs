// The crypto store survives a restart: the device keeps its identity keys and room keys.
import 'fake-indexeddb/auto'; // the IndexedDB classes as globals, as in the worker

import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import { IDBDatabase, IDBFactory } from 'fake-indexeddb';
import * as sdk from 'matrix-js-sdk';

import { DiskStore, dump, restore, watch } from '../src/store.mjs';

function request(req) {
  return new Promise((resolve, reject) => { req.onsuccess = () => resolve(req.result); req.onerror = () => reject(req.error); });
}

test('dump and restore keep schema, keys and values', async () => {
  const a = new IDBFactory();
  const open = a.open('p::one', 3);
  open.onupgradeneeded = () => {
    open.result.createObjectStore('inline', { keyPath: 'id' }).createIndex('by_n', 'n', { unique: false });
    open.result.createObjectStore('outofline');
  };
  const db = await request(open);
  const tx = db.transaction(['inline', 'outofline'], 'readwrite');
  tx.objectStore('inline').put({ id: 'k1', n: 1, bytes: new Uint8Array([1, 2, 3]) });
  tx.objectStore('outofline').put({ v: new Map([['a', 1]]) }, ['x', 2]);
  await new Promise((r) => { tx.oncomplete = r; });
  db.close();
  const other = await request(a.open('q::not-mine', 1));
  other.close();
  const buffer = await dump(a, 'p::');
  const b = new IDBFactory();
  await restore(b, buffer);
  assert.deepEqual((await b.databases()).map((d) => [d.name, d.version]), [['p::one', 3]]);
  const db2 = await request(b.open('p::one'));
  const t2 = db2.transaction(['inline', 'outofline']);
  const row = await request(t2.objectStore('inline').index('by_n').get(1));
  assert.deepEqual([...row.bytes], [1, 2, 3]);
  assert.equal((await request(t2.objectStore('outofline').get(['x', 2]))).v.get('a'), 1);
  db2.close();
});

test('the Rust crypto store is written to disk on change and read back after a restart', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'flyp-crypto-'));
  const file = path.join(dir, 'home.store');
  const storageKey = new Uint8Array(32).fill(9);

  async function boot(idb) {
    const disk = new DiskStore({ idb, file, prefix: 'flyp-home', delayMs: 50 });
    const restored = await disk.load();
    watch(IDBDatabase, disk);
    globalThis.indexedDB = idb; // matrix-js-sdk and the Rust store use the global
    const client = sdk.createClient({ baseUrl: 'http://127.0.0.1:9', accessToken: 'x', userId: '@me:chat.test', deviceId: 'FLYPTEST' });
    await client.initRustCrypto({ useIndexedDB: true, cryptoDatabasePrefix: 'flyp-home', storageKey });
    const keys = await client.getCrypto().getOwnDeviceKeys();
    return { client, disk, keys, restored };
  }

  const first = await boot(new IDBFactory());
  await new Promise((r) => setTimeout(r, 200));
  await first.disk.close();
  first.client.stopClient();
  assert.equal(first.restored, false);
  assert.ok(first.disk.writes >= 1);
  if (process.platform !== 'win32') assert.equal(fs.statSync(file).mode & 0o777, 0o600);

  const second = await boot(new IDBFactory());
  assert.equal(second.restored, true);
  assert.equal(second.keys.ed25519, first.keys.ed25519); // the same device identity
  assert.equal(second.keys.curve25519, first.keys.curve25519);
  await second.disk.close();
  second.client.stopClient();

  // The store key is required: with another key the store does not open.
  const third = new DiskStore({ idb: new IDBFactory(), file, prefix: 'flyp-home', delayMs: 50 });
  await third.load();
  globalThis.indexedDB = third.idb;
  const client = sdk.createClient({ baseUrl: 'http://127.0.0.1:9', accessToken: 'x', userId: '@me:chat.test', deviceId: 'FLYPTEST' });
  await assert.rejects(client.initRustCrypto({ useIndexedDB: true, cryptoDatabasePrefix: 'flyp-home', storageKey: new Uint8Array(32).fill(1) }));
  fs.rmSync(dir, { recursive: true, force: true });
});
