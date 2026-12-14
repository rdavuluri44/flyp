// The UTC's end-to-end encryption worker: one Matrix device per space whose `matrix.worker_url` is set in
// spaces.json. See README.md.
//
//   node src/main.mjs

import 'fake-indexeddb/auto';

import fs from 'node:fs';

import { logger as sdkLogger } from 'matrix-js-sdk/lib/logger.js';

import { SpaceDevice } from './device.mjs';
import { errorKind, event } from './log.mjs';
import { createServer } from './server.mjs';
import { SettingError, deployment, fromEnvironment } from './settings.mjs';

const RETRY_SECONDS = [5, 15, 60, 300];

// matrix-js-sdk's own logging stays at warnings: its debug lines name rooms and events.
sdkLogger.setLevel?.('warn');

let settings;
try {
  settings = fromEnvironment();
} catch (error) {
  if (error instanceof SettingError) {
    process.stderr.write(`utc-matrix-crypto: ${error.message}\n`);
    process.exit(2);
  }
  throw error;
}
const dep = deployment();
const secret = fs.existsSync(dep.secretFile) ? fs.readFileSync(dep.secretFile, 'utf8').trim() : '';
const spaces = fs.existsSync(dep.spacesFile) ? JSON.parse(fs.readFileSync(dep.spacesFile, 'utf8')).spaces || [] : [];
const devices = new Map();

async function run(space, failures = 0) {
  const device = new SpaceDevice({ space, settings, dep, secret, idb: globalThis.indexedDB, IDBDatabase: globalThis.IDBDatabase });
  devices.set(space.name, device);
  try {
    await device.start();
  } catch (error) {
    event('utc_source_failed', { space: space.name, source: 'matrix', code: errorKind(error) }, 'warn');
    await device.stop().catch(() => {});
    device.state = 'failed';
    const wait = RETRY_SECONDS[Math.min(failures, RETRY_SECONDS.length - 1)];
    setTimeout(() => run(space, failures + 1), wait * 1000);
  }
}

for (const space of spaces) {
  if (space.matrix?.worker_url) run(space);
}
event('utc_crypto_started', { count: [...spaces].filter((s) => s.matrix?.worker_url).length });
if (!secret) event('utc_crypto_no_secret', {}, 'warn');

const server = createServer({ devices, secret });
server.listen(dep.port, '0.0.0.0');

async function shutdown() {
  server.close();
  await Promise.all([...devices.values()].map((d) => d.stop().catch(() => {})));
  event('utc_crypto_stopped');
  process.exit(0);
}
process.on('SIGTERM', shutdown);
process.on('SIGINT', shutdown);
