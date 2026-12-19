// matrix-js-sdk logs through loglevel at debug level, naming rooms, events and requests. The worker keeps only its
// warnings and errors (still no message content) and writes its own JSON lines (log.mjs).

import loglevel from 'loglevel';

import 'matrix-js-sdk/lib/logger.js'; // installs matrix-js-sdk's methodFactory first

const QUIET = new Set(['trace', 'debug', 'info', 'log']);

export function quiet() {
  const original = loglevel.methodFactory;
  const factory = (methodName, level, name) => (QUIET.has(methodName) ? () => {} : original(methodName, level, name));
  loglevel.methodFactory = factory;
  loglevel.rebuild?.();
  for (const log of Object.values(loglevel.getLoggers())) {
    log.methodFactory = factory;
    log.rebuild?.();
  }
}
