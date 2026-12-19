// The crypto store on disk.
//
// matrix-js-sdk keeps the Rust crypto's store (the device's identity keys, Olm sessions, room keys) in IndexedDB.
// Node.js has none, so the worker runs on fake-indexeddb (in memory) and writes each space's databases to one file
// after every change, and reads it back before the crypto starts. The values in the databases are already encrypted
// by the Rust store with the space's store key (`storageKey`), which is kept in a separate secret file. The file is
// written atomically (a temporary file, then a rename) with mode 600 in a directory with mode 700.

import fs from 'node:fs';
import path from 'node:path';
import v8 from 'node:v8';

function request(req) {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function done(tx) {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error || new Error('transaction aborted'));
  });
}

/** Every database whose name starts with `prefix`, with its schema and records, as one structured-clone buffer. */
export async function dump(idb, prefix) {
  const out = [];
  for (const { name, version } of await idb.databases()) {
    if (!name.startsWith(prefix)) continue;
    const db = await request(idb.open(name));
    try {
      const names = [...db.objectStoreNames];
      const stores = [];
      if (names.length) {
        const tx = db.transaction(names, 'readonly');
        for (const storeName of names) {
          const store = tx.objectStore(storeName);
          stores.push({
            name: storeName,
            keyPath: store.keyPath,
            autoIncrement: store.autoIncrement,
            indexes: [...store.indexNames].map((n) => {
              const i = store.index(n);
              return { name: n, keyPath: i.keyPath, unique: i.unique, multiEntry: i.multiEntry };
            }),
            keys: await request(store.getAllKeys()),
            values: await request(store.getAll()),
          });
        }
        await done(tx);
      }
      out.push({ name, version: version || db.version, stores });
    } finally {
      db.close();
    }
  }
  return v8.serialize({ format: 1, databases: out });
}

/** Recreate the databases of a dump (before anything opens them). */
export async function restore(idb, buffer) {
  const data = v8.deserialize(buffer);
  if (data.format !== 1) throw new Error('unknown crypto store format');
  for (const dbData of data.databases) {
    const open = idb.open(dbData.name, dbData.version);
    open.onupgradeneeded = () => {
      const db = open.result;
      for (const s of dbData.stores) {
        const store = db.createObjectStore(s.name, { keyPath: s.keyPath ?? undefined, autoIncrement: s.autoIncrement });
        for (const i of s.indexes) store.createIndex(i.name, i.keyPath, { unique: i.unique, multiEntry: i.multiEntry });
      }
    };
    const db = await request(open);
    try {
      const names = dbData.stores.map((s) => s.name);
      if (names.length) {
        const tx = db.transaction(names, 'readwrite');
        for (const s of dbData.stores) {
          const store = tx.objectStore(s.name);
          s.values.forEach((value, n) => (s.keyPath == null ? store.put(value, s.keys[n]) : store.put(value)));
        }
        await done(tx);
      }
    } finally {
      db.close();
    }
  }
}

export function writeAtomic(file, buffer) {
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
  const tmp = `${file}.tmp`;
  const fd = fs.openSync(tmp, 'w', 0o600);
  try {
    fs.writeSync(fd, buffer);
    fs.fsyncSync(fd);
  } finally {
    fs.closeSync(fd);
  }
  fs.chmodSync(tmp, 0o600);
  fs.renameSync(tmp, file);
}

/**
 * Keeps one space's databases on disk: `load()` before the crypto starts, then every read-write transaction on one
 * of its databases schedules a write `delayMs` later (several changes in a row make one write).
 */
export class DiskStore {
  constructor({ idb, file, prefix, delayMs, onError = () => {} }) {
    Object.assign(this, { idb, file, prefix, delayMs, onError });
    this.timer = null;
    this.writing = Promise.resolve();
    this.writes = 0;
  }

  async load() {
    if (!fs.existsSync(this.file)) return false;
    await restore(this.idb, fs.readFileSync(this.file));
    return true;
  }

  changed(dbName) {
    if (!dbName.startsWith(this.prefix) || this.timer) return;
    this.timer = setTimeout(() => {
      this.timer = null;
      this.flush().catch(this.onError);
    }, this.delayMs);
  }

  flush() {
    this.writing = this.writing.then(async () => {
      writeAtomic(this.file, await dump(this.idb, this.prefix));
      this.writes += 1;
    });
    return this.writing;
  }

  async close() {
    if (this.timer) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    await this.flush();
  }
}

const watchers = new Set();
let patched = false;

/** Tell every DiskStore when a read-write transaction on a database completes. Patches IDBDatabase once. */
export function watch(IDBDatabase, diskStore) {
  watchers.add(diskStore);
  if (patched) return;
  patched = true;
  const original = IDBDatabase.prototype.transaction;
  IDBDatabase.prototype.transaction = function transaction(names, mode, ...rest) {
    const tx = original.call(this, names, mode, ...rest);
    if (mode === 'readwrite' || mode === 'versionchange') {
      const name = this.name;
      tx.addEventListener('complete', () => {
        for (const w of watchers) w.changed(name);
      });
    }
    return tx;
  };
}

export function unwatch(diskStore) {
  watchers.delete(diskStore);
}
