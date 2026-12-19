# UTC encryption worker (`utc-matrix-crypto`)

Each space's own Matrix device on the server, with end-to-end encryption, for Unified Threaded Communication (UTC).
It syncs Matrix as the space's device, decrypts messages in encrypted rooms, hands the clear text and its metadata to
the Flyp API's UTC intake over the internal network, and sends the API's replies (encrypted where the room is). The
workflow, rules, calls and refusal codes are in
[the UTC guide](../../docs/guides/unified-threaded-communication.md).

Built on [matrix-js-sdk](https://github.com/matrix-org/matrix-js-sdk) 45.2.0 with its Rust crypto,
[@matrix-org/matrix-sdk-crypto-wasm](https://github.com/matrix-org/matrix-sdk-crypto-wasm) 19.2.0 (matrix-js-sdk
45.2.0 asks for 18.9.2; `overrides` in `package.json` raises it, and the tests and the end-to-end check run on
19.2.0), and [fake-indexeddb](https://github.com/dumbmatter/fakeIndexedDB) 6.2.9 for the crypto store (below).
All Apache-2.0; loglevel (MIT) comes with matrix-js-sdk and is only used to switch its debug logging off.

## What it does

| Part | File |
|:--|:--|
| One space's device: start, sync, queue events, hand them on, join, send | `src/device.mjs` |
| What is handed on: events in the shape of a Matrix sync's `rooms`, clear text only, never ciphertext | `src/handoff.mjs` |
| The intake client (`POST /internal/utc/<space>/chat`, internal secret) | `src/intake.mjs` |
| The crypto store on disk | `src/store.mjs` |
| Calls for the API: `POST /v1/spaces/<space>/send`, `/join`; `GET /health` | `src/server.mjs` |
| Settings with defaults and ranges | `src/settings.mjs` |
| Logging (JSON lines, counts and codes only) and switching matrix-js-sdk's debug lines off | `src/log.mjs`, `src/quiet.mjs` |
| Start: one device per space whose `matrix.worker_url` is set in `spaces.json` | `src/main.mjs` |
| demo2's encrypting client for the end-to-end check | `e2e/person.mjs` |

**Trust.** The device uploads its own keys so others can share room keys with it. It verifies nobody and
cross-signs nothing (the server has no cross-signing keys). It encrypts to every device of the room's members,
verified or not (matrix-js-sdk's default, like Element). It asks the owner's other devices for missing room keys;
they answer only once the owner has verified this device.

**The crypto store.** matrix-js-sdk keeps the Rust crypto's store in IndexedDB only; Node.js has none. The worker runs
on fake-indexeddb (in memory) and writes each space's databases to `<store dir>/<space>.store` (mode 600, folder mode
700) within `utc_crypto_store_write_ms` of every change, and reads the file back before the crypto starts. The
values in it are encrypted by the Rust store with the space's store key (`matrix.store_key_file`, 64 hexadecimal
characters, made once by `deployment/web/utc_access.py`). Lose the file or change the key and the device has to be
replaced (the guide's "Exceptions").

## Settings

Each has a default and an allowed range (`src/settings.mjs`); a value outside it stops the worker at start with a
message naming the setting. Set in the deployment's environment until the admin screen exists.

| Variable | Default | Range | Meaning |
|:--|:--|:--|:--|
| `FLYP_UTC_CHAT_WAIT_SECONDS` | 30 | 5 to 120 seconds | How long one Matrix sync waits for new events (shared with the Flyp API's worker) |
| `FLYP_UTC_CRYPTO_INITIAL_SYNC_LIMIT` | 20 | 1 to 100 events per room | Events of each room read by the first sync after a start |
| `FLYP_UTC_CRYPTO_DECRYPT_WAIT_SECONDS` | 10 | 1 to 60 seconds | How long a message may wait for its room key before it is handed on as not readable yet (it is handed on again once the key arrives) |
| `FLYP_UTC_CRYPTO_STORE_WRITE_MS` | 500 | 100 to 5000 milliseconds | How soon after a change the crypto store is written to disk |

### Deployment values (not settings)

| Variable | Default | Meaning |
|:--|:--|:--|
| `FLYP_UTC_SPACES_FILE` | `/run/flyp/utc/spaces.json` | The spaces (written by `utc_access.py`); each served space names its token file and store key file |
| `FLYP_UTC_INTERNAL_SECRET_FILE` | `/run/flyp/utc-internal` | The internal secret shared with the Flyp API |
| `FLYP_UTC_INTAKE_URL` | `http://flyp-api:8000` | The Flyp API on the internal network |
| `FLYP_UTC_CRYPTO_STORE_DIR` | `/var/lib/flyp-utc-crypto` | Where the crypto store files are written |
| `FLYP_UTC_CRYPTO_PORT` | 8010 | The internal port for the API's calls and the health check |

## Running and testing

```sh
npm ci
npm test            # node --test: hand-off, intake client, calls, settings, the device's queue, the crypto store
                    # (a real Rust crypto store written to disk and read back: the same device identity)
```

In the test system it runs as `flyp-utc-crypto` (`deployment/web/compose.yml`), read-only, as the unprivileged user
10001, memory limit 256 MB (Node.js heap 160 MB). The end-to-end check (`deployment/web/e2e-utc.sh`) creates an
encrypted room from demo2's own encrypting client, checks the message lands readable in demo1's index, replies from
the Flyp API and checks demo2's client decrypts the reply.

## AI-assisted development

Prepared with AI assistance (Claude Code).
