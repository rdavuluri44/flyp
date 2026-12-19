# Flyp API

## Purpose

The server side of Flyp's web client: passkey registration and sign-in (WebAuthn) with the PRF extension, the
wrapped copies of each user's space key, sessions, and the duress PIN at sign-in. It also serves the built web
client (`modules/web`) from the same address, so the browser and the API share one origin.

The workflow and its rules are in [the sign-in and locked spaces guide](../../docs/guides/sign-in-and-locked-spaces.md);
the key-wrapping design is in `docs/decisions.md`.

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

Secrets (database password, server secret) are files generated on the server, never settings and never in the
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

Test system: `deployment/web/deploy.sh` (see `deployment/web/README.md`).

## Logs

One JSON object per line on standard output: time, level, event and a fixed list of fields (user id, session id,
reason, code, status, the route pattern (never the path itself, which can carry a passkey id), method, count, kind,
duration). Request bodies, names, tokens, PINs, salts and keys are
never logged; `flyp_api/logs.py` refuses any other field. A duress lock is logged as `space_closed` without a
reason, the same as any other closing.

## Tests

```sh
cd modules/flyp-api && python -m pytest -q
```

Software passkeys (`tests/softauthn.py`) make real WebAuthn responses (P-256, "none" attestation) and compute PRF
outputs the way a browser does. The tests cover the PRF rule, key-wrapping storage, session limits, the duress path,
settings, logs and that the migrations match the models.

## Licence

AGPL-3.0-or-later, as the repository. Libraries: see `docs/open-source.md`.

## AI-assisted development

Prepared with AI assistance (Claude Code).
