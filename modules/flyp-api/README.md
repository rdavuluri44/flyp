# Flyp API

## Purpose

The server side of Flyp's web client: passkey registration and sign-in (WebAuthn) with the PRF extension, the
wrapped copies of each user's space key, sessions, and the duress PIN at sign-in. It also serves the built web
client (`modules/web`) from the same address, so the browser and the API share one origin.

The workflow and its rules are in [the sign-in and locked spaces guide](../../docs/guides/sign-in-and-locked-spaces.md);
the key-wrapping design is in `docs/decisions.md`.

It also holds each space's **Unified Threaded Communication (UTC)** index and runs, in a second container from the
same image, the worker that takes in each space's mail (JMAP) and Matrix chats and files their attachments into the
space's own Nextcloud and Paperless-ngx (the index keeps links only). Search across one space's threads is a call
here too (PostgreSQL full-text search), and so is turning a message into a task in the space's own Vikunja (the
index keeps the link and the task's last known state). The worker also reads each space's Paperless: scanned paper
mail and other documents become items in the threads (by their correspondent), and the space's owners get access to
what the UTC files there. The workflow, rules, calls and
refusal codes are in [the UTC guide](../../docs/guides/unified-threaded-communication.md).

What the server holds: public keys of passkeys, one wrapped (encrypted) copy of the space key per passkey, a random
PRF salt per user, hashes of session tokens and of the duress PIN. What it never holds: the space key, any PRF
output, a password.

## Requirements

- Python 3.14 (3.13 works for tests), PostgreSQL 18 in deployment (SQLite for tests).
- Pinned libraries: `requirements.txt` (runtime) and `requirements-dev.txt` (tests).
- HTTPS in deployment: passkeys only work on a secure origin (`localhost` counts as secure in development).

## Calls

All under `/api`. Changing calls (POST, PUT, DELETE) must come from the configured origin (`Origin` header), or they
are refused with `origin_refused`. Errors are JSON `{"error": "<code>"}`; the codes are listed in the guide.

| Call | Signed in | What it does |
|:--|:--|:--|
| `GET /api/health` | no | `{"status": "ok", "database": "ok"}`, or 503 |
| `GET /api/settings` | no | Current operational settings with their ranges |
| `POST /api/register/options` | no | Passkey creation options for a new name, with the PRF input |
| `POST /api/register/verify` | no | Creates the user and the first passkey, starts a session |
| `POST /api/signin/options` | no | Sign-in options with the user's passkeys and the PRF input |
| `POST /api/signin/verify` | no | Signs in; with the duress PIN, closes the space instead |
| `POST /api/signout` | yes | Ends the session |
| `GET /api/session` | yes | User, session end time, space state |
| `POST /api/passkeys/options`, `/verify` | yes | Adds another passkey |
| `POST /api/prove/options`, `/verify` | yes | Touch a passkey again: proves it to the session and returns its wrapped key |
| `GET /api/space` | yes | Space state and passkeys |
| `PUT /api/space/wrapped-keys/{credential_id}` | yes | Stores a wrapped copy for a passkey this session has proved |
| `PUT /api/duress-pin`, `DELETE /api/duress-pin` | yes | Sets or switches off the duress PIN |
| `/api/utc/...` | yes | UTC: threads by contact and subject, Requests, Junk, contact cards, subjects and tags, replies, search within a space, attachments as links (listed in the UTC guide) |

## Configuration

### Operational settings

Each has a default and an allowed range, kept in `flyp_api/settings.py`. A value outside its range stops the API at
start-up with a message naming the setting. Until the admin screen exists (a later work item), they are set in the
deployment's environment; an empty value means the default.

| Variable | Default | Range | Meaning |
|:--|:--|:--|:--|
| `FLYP_MIN_PASSKEYS` | 2 | 1 to 5 passkeys | Passkeys, each holding its own wrapped copy of the space key, before a space counts as set up |
| `FLYP_DESKTOP_SESSIONS_MAX` | 1 | 1 to 5 sessions | Web sessions a user may have at once; a new sign-in ends the oldest |
| `FLYP_SESSION_IDLE_MINUTES` | 30 | 5 to 240 minutes | A session ends after this long without use |
| `FLYP_SESSION_ABSOLUTE_HOURS` | 12 | 1 to 24 hours | A session ends this long after sign-in, used or not |
| `FLYP_CHALLENGE_SECONDS` | 300 | 60 to 600 seconds | How long a passkey challenge stays valid |
| `FLYP_DURESS_PIN_MIN_LENGTH` | 6 | 6 to 12 digits | Shortest duress PIN accepted (digits only) |
| `FLYP_UTC_MAIL_POLL_SECONDS` | 30 | 5 to 600 seconds | How often the worker asks each space's mail server for changes |
| `FLYP_UTC_CHAT_WAIT_SECONDS` | 30 | 5 to 120 seconds | How long one Matrix sync waits for new events |
| `FLYP_UTC_FIRST_IMPORT_DAYS` | 30 | 1 to 365 days | How far back mail is taken in the first time |
| `FLYP_UTC_PREVIEW_CHARS` | 200 | 80 to 500 characters | Length of the preview kept of each message |
| `FLYP_UTC_JUNK_DAYS` | 30 | 7 to 365 days | Junk items leave the index this long after they arrived |
| `FLYP_UTC_REPLY_MAX_CHARS` | 10000 | 500 to 100000 characters | Longest reply sent |
| `FLYP_UTC_SEARCH_TEXT_CHARS` | 20000 | 0 to 100000 characters | Message text kept per item for search only; 0 keeps none (search then covers subjects, people and previews) |
| `FLYP_UTC_SEARCH_MAX_RESULTS` | 50 | 10 to 200 results | Most messages (and people, and subjects) one search returns |
| `FLYP_UTC_ATTACHMENT_MAX_MB` | 25 | 1 to 200 MB | Largest attachment filed into the space's Nextcloud or Paperless; larger ones stay in their mail or chat |
| `FLYP_UTC_ATTACHMENT_POLL_SECONDS` | 30 | 5 to 600 seconds | How often waiting attachments are filed and Paperless's tasks checked |
| `FLYP_UTC_DOCUMENTS_POLL_SECONDS` | 120 | 30 to 3600 seconds | How often each space's Paperless is read for documents (paper mail and other documents into threads) and the owners' Paperless accounts given access |
| `FLYP_UTC_TASK_EXCERPT_CHARS` | 300 | 0 to 2000 characters | Message text copied into a task made from it (0: only who sent it, when, and the link back) |
| `FLYP_UTC_TASK_CACHE_SECONDS` | 60 | 0 to 3600 seconds | How long a task's title, due date and done state, as read from Vikunja, are shown before an opened thread asks again |
| `FLYP_UTC_SUGGEST_TASKS` | 1 | 0 to 1 (1 on, 0 off) | Task suggestions on incoming messages for the whole server; each space can also switch them off (`suggest_tasks` in `spaces.json`) |
| `FLYP_UTC_SUGGEST_DAYS_AHEAD` | 365 | 7 to 1095 days | Furthest a date found in a message may lie ahead to become a suggested due date |

### Deployment values (not settings)

| Variable | Meaning |
|:--|:--|
| `FLYP_RP_ID` | The passkey "relying party" id: the web client's host name, e.g. `app.<domain>` |
| `FLYP_RP_NAME` | Name shown by the passkey prompt (default `Flyp`) |
| `FLYP_ORIGIN` | The web client's origin, e.g. `https://app.<domain>`; passkey responses and changing calls must come from it |
| `FLYP_DATABASE_URL` | SQLAlchemy URL, e.g. `postgresql+asyncpg://flyp_api:{password}@flyp-postgres:5432/flyp_api` |
| `FLYP_DATABASE_PASSWORD_FILE` | File holding the database password; replaces `{password}` in the URL |
| `FLYP_SERVER_SECRET_FILE` | File holding a random secret used to make up sign-in options for unknown names |
| `FLYP_COOKIE_SECURE` | `1` (default): the session cookie is `__Host-flyp`, Secure. `0` only for plain-HTTP tests |
| `FLYP_STATIC_DIR` | Folder of the built web client; set in the image |
| `FLYP_UTC_SPACES_FILE` | `spaces.json` naming each space, its owners, its mail server and Matrix device, the encryption worker serving it, its Nextcloud and Paperless for attachments, its Vikunja for tasks, and the files holding their secrets (written by `deployment/web/utc_access.py`) |
| `FLYP_UTC_INTERNAL_SECRET_FILE` | File holding the internal secret shared with the encryption worker (`modules/utc-matrix-crypto`): the worker's intake (`/internal/utc/...`) and the API's calls to the worker. Without it the intake refuses everything |

Secrets (database password, server secret, each space's mail and Matrix access) are files generated on the server, never settings and never in the
repository.

## Running it

Development, on one computer:

```sh
cd modules/flyp-api
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
FLYP_COOKIE_SECURE=0 FLYP_DATABASE_URL=sqlite+aiosqlite:///./dev.sqlite .venv/bin/python -m alembic upgrade head
FLYP_COOKIE_SECURE=0 FLYP_DATABASE_URL=sqlite+aiosqlite:///./dev.sqlite .venv/bin/python -m uvicorn flyp_api.main:app --port 8000
# in modules/web: npm ci && npm run dev, then open http://localhost:5173
```

The UTC worker: `python -m flyp_api.utc.worker` (same settings and database; it needs `FLYP_UTC_SPACES_FILE`).

Test system: `deployment/web/deploy.sh` (see `deployment/web/README.md`).

## Logs

One JSON object per line on standard output: time, level, event and a fixed list of fields (user id, session id,
reason, code, status, the route pattern (never the path itself, which can carry a passkey id), method, count, kind,
duration, and for UTC the space's name and the source). Senders, subjects and message text are never logged. Request bodies, names, tokens, PINs, salts and keys are
never logged; `flyp_api/logs.py` refuses any other field. A duress lock is logged as `space_closed` without a
reason, the same as any other closing.

## Tests

```sh
cd modules/flyp-api && python -m pytest -q
```

Software passkeys (`tests/softauthn.py`) make real WebAuthn responses (P-256, "none" attestation) and compute PRF
outputs the way a browser does. The tests cover the PRF rule, key-wrapping storage, session limits, the duress path,
settings, logs and that the migrations match the models. `tests/test_utc.py` runs the real JMAP and Matrix clients
against in-memory servers (`tests/utc_fakes.py`): taking in, the screener, contact cards, subjects and reply routing;
`tests/test_utc_search.py` the search (one space only, every word, Junk left out); `tests/test_utc_attachments.py`
filing into fake Nextcloud and Paperless servers (only known senders, the right app per type, no duplicates when taken
in or filed again, encrypted chat files decrypted, too large left in place); `tests/test_utc_tasks.py` tasks from
messages against a fake Vikunja (one task per item unless another is asked for, the excerpt cap and link back, the
share with owners once they have an account, done state read again after the cache time, every refusal);
`tests/test_utc_suggest.py` task suggestions (the rules on many English examples, including bank, bill, one-time code
and newsletter messages; dates resolved in the space's time zone; dismissed stays dismissed; taking in again changes
nothing); `tests/test_utc_documents.py` documents from a fake Paperless (by correspondent, Unsorted and a person set by
hand, subjects from tags, search and suggestions on their text, the UTC's own filings not shown twice, deletions, a
family space's private documents left out, the owners' group and its members).
`tests/e2e_utc.py` is the end-to-end check on the test system (`deployment/web/e2e-utc.sh`).

## Licence

AGPL-3.0-or-later, as the repository. Libraries: see `docs/open-source.md`.

## AI-assisted development

Prepared with AI assistance (Claude Code).
