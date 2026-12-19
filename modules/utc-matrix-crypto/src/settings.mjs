// Operational settings of the encryption worker: each has a default and an allowed range, checked at start. A value
// outside its range stops the worker with a message naming the setting (as the Flyp API does). Listed with their
// meaning in README.md and docs/guides/unified-threaded-communication.md.

export const SETTINGS = {
  // Shared with the Python worker: how long one Matrix sync waits for new events.
  utc_chat_wait_seconds: { default: 30, min: 5, max: 120, unit: 'seconds' },
  // How many recent events of each room the first sync after a start reads (older ones are already in the index).
  utc_crypto_initial_sync_limit: { default: 20, min: 1, max: 100, unit: 'events per room' },
  // How long the worker waits for a message to decrypt before handing it on as "its key has not reached this space
  // yet"; when the key arrives later, the message is handed on again, readable.
  utc_crypto_decrypt_wait_seconds: { default: 10, min: 1, max: 60, unit: 'seconds' },
  // How soon after a change in the crypto store the store is written to disk.
  utc_crypto_store_write_ms: { default: 500, min: 100, max: 5000, unit: 'milliseconds' },
};

export class SettingError extends Error {}

export function fromEnvironment(env = process.env) {
  const values = {};
  for (const [name, s] of Object.entries(SETTINGS)) {
    const raw = env['FLYP_' + name.toUpperCase()];
    if (raw === undefined || raw === '') {
      values[name] = s.default;
      continue;
    }
    if (!/^-?\d+$/.test(raw)) throw new SettingError(`${name}: must be a whole number`);
    const value = Number(raw);
    if (value < s.min || value > s.max) {
      throw new SettingError(`${name}: ${value} is outside ${s.min} to ${s.max} ${s.unit}`);
    }
    values[name] = value;
  }
  return values;
}

// Deployment values (not settings): where things are on the machine.
export function deployment(env = process.env) {
  return {
    spacesFile: env.FLYP_UTC_SPACES_FILE || '/run/flyp/utc/spaces.json',
    secretFile: env.FLYP_UTC_INTERNAL_SECRET_FILE || '/run/flyp/utc-internal',
    intakeUrl: (env.FLYP_UTC_INTAKE_URL || 'http://flyp-api:8000').replace(/\/$/, ''),
    storeDir: env.FLYP_UTC_CRYPTO_STORE_DIR || '/var/lib/flyp-utc-crypto',
    port: Number(env.FLYP_UTC_CRYPTO_PORT || 8010),
  };
}
