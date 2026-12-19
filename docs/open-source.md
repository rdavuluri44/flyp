# Open-source projects

> Generated from `docs/open-source.json` by `tools/open_source.py render`; edit the JSON. Every project we
> use, borrow code from or evaluate, with its licence, where we use it and how we track it. Licences
> as read from each repository on the date of the entry; "to verify" where the repository states none.

## In use

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [actions/checkout](https://github.com/actions/checkout) | MIT | pull request checks, upstream watch, module tests | daily watch: `actions-checkout` | No advisories shown on 5 December 2026 |
| [actions/setup-python](https://github.com/actions/setup-python) | MIT | pull request checks, upstream watch, module tests | daily watch: `actions-setup-python` | No advisories shown on 5 December 2026 |
| [CPython](https://github.com/python/cpython) | PSF-2.0 | repository tools, test system: the alert relay, on the official python:3.14.10-slim-trixie image (P3) | daily watch: `cpython` | 3.14.10. CVE-2026-124249 (http.cookiejar), checked 5 December 2026 and again 14 December 2026 for the alert relay: not affected, our tools and the relay keep no cookies. 3.15 not taken up yet |
| [FastAPI](https://github.com/fastapi/fastapi) | MIT | modules/flyp-api | daily watch: `fastapi` | 0.168.0. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [py_webauthn](https://github.com/duo-labs/py_webauthn) | BSD-3-Clause | modules/flyp-api | daily watch: `py-webauthn` | 3.0.1. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version. Has no extensions parameter: our code adds the PRF input to its options |
| [Starlette](https://github.com/Kludex/starlette) | BSD-3-Clause | modules/flyp-api | Comes with FastAPI and is pinned with it; FastAPI is watched | 1.10.0. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [Pydantic](https://github.com/pydantic/pydantic) | MIT | modules/flyp-api | Comes with FastAPI and is pinned with it; FastAPI is watched | 2.14.4. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [Uvicorn](https://github.com/Kludex/uvicorn) | BSD-3-Clause | modules/flyp-api | daily watch: `uvicorn` | 0.57.0. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy) | MIT | modules/flyp-api | Its release tags are not in a form tools/upstream_watch.py reads yet; pinned in the lock file and checked with OSV / npm audit when changed (P3) | 2.1.10. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [Alembic](https://github.com/sqlalchemy/alembic) | MIT | modules/flyp-api | Its release tags are not in a form tools/upstream_watch.py reads yet; pinned in the lock file and checked with OSV / npm audit when changed (P3) | 1.20.1. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [asyncpg](https://github.com/MagicStack/asyncpg) | Apache-2.0 | modules/flyp-api | daily watch: `asyncpg` | 0.32.0. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [cryptography (pyca)](https://github.com/pyca/cryptography) | Apache-2.0 OR BSD-3-Clause | modules/flyp-api | Comes with py_webauthn and is pinned with it; py_webauthn is watched | 51.0.1. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [cbor2](https://github.com/agronholm/cbor2) | MIT | modules/flyp-api | Comes with py_webauthn and is pinned with it; py_webauthn is watched | 6.3.0. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [SvelteKit](https://github.com/sveltejs/kit) | MIT | modules/web | Its release tags are not in a form tools/upstream_watch.py reads yet; pinned in the lock file and checked with OSV / npm audit when changed (P3) | @sveltejs/kit 3.5.2, @sveltejs/adapter-static 4.0.1, @sveltejs/vite-plugin-svelte 7.3.3. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version. Built as a static single-page app |
| [Svelte](https://github.com/sveltejs/svelte) | MIT | modules/web | Its release tags are not in a form tools/upstream_watch.py reads yet; pinned in the lock file and checked with OSV / npm audit when changed (P3) | 5.61.0. Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [Vite](https://github.com/vitejs/vite) | MIT | modules/web | daily watch: `vite` | 8.4.3 (build only). Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [Vitest](https://github.com/vitest-dev/vitest) | MIT | modules/web | Test tool only, not shipped; pinned in the lock file | 5.1.2 (tests only). Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [TypeScript](https://github.com/microsoft/TypeScript) | Apache-2.0 | modules/web | Build tool only, not shipped; pinned in the lock file | 6.0.3 (build only). Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [pytest](https://github.com/pytest-dev/pytest) | MIT | modules/flyp-api | Test tool only, not shipped | 9.2.0 (tests only). Licence file read and OSV checked on 14 December 2026: no advisory open at the pinned version |
| [actions/setup-node](https://github.com/actions/setup-node) | MIT | module tests | daily watch: `actions-setup-node` | v7.2.0, pinned by commit. No advisories shown on 14 December 2026 |
| [HTTPX](https://github.com/encode/httpx) | BSD-3-Clause | modules/flyp-api | daily watch: `httpx` | 0.29.0 (released 26 November 2026; two active maintainers). Our own thin JMAP and Matrix clients for UTC are built on it. Licence file read and OSV checked on 14 December 2026: no advisory open at 0.29.0 or at its pinned dependencies httpcore 1.0.9, h11 0.16.0, anyio 4.16.0, certifi 2026.11.20, idna 3.22 |
| [fake-indexeddb](https://github.com/dumbmatter/fakeIndexedDB) | Apache-2.0 | modules/utc-matrix-crypto | daily watch: `fake-indexeddb` | 6.2.9 (4 December 2026). IndexedDB in memory for Node.js, so the Rust crypto store can run on the server; the worker writes it to disk itself. One main maintainer (dumbmatter) with 4 other contributors in the last 6 months: the maintenance point is not cleanly met (owner decision in the decision log). No advisories (GitHub, OSV, 14 December 2026) |
| [loglevel](https://github.com/pimterry/loglevel) | MIT | modules/utc-matrix-crypto | matrix-js-sdk's own logging library at the version its lock pins; we only switch its debug output off. Followed through matrix-js-sdk and checked with OSV / npm audit when the lock changes | 1.9.2. No advisory (OSV, 14 December 2026); last release 2024: it comes with matrix-js-sdk, not chosen on its own |
| [matrix-js-sdk](https://github.com/matrix-org/matrix-js-sdk) | Apache-2.0 | modules/utc-matrix-crypto | daily watch: `matrix-js-sdk` | 45.2.0 (24 November 2026; matrix-org / Element, many active authors). The UTC encryption worker: each space's Matrix device with end-to-end encryption. Licence file read 14 December 2026. Advisories (GitHub, OSV) checked 14 December 2026: none open at 45.2.0; the newest, GHSA-jx97-gwvc-pfxx (low, ReDoS), fixed in 45.1.0; all older ones fixed in versions before 45 |
| [matrix-sdk-crypto-wasm](https://github.com/matrix-org/matrix-sdk-crypto-wasm) | Apache-2.0 | modules/utc-matrix-crypto | daily watch: `matrix-sdk-crypto-wasm` | 19.2.0 (7 December 2026; 5 active authors). The Rust crypto (Olm, Megolm) for matrix-js-sdk; raised from the 18.9.2 matrix-js-sdk 45.2.0 asks for with an npm override (19.x breaks only QR-login and room-key-bundle APIs we do not use; tests and the end-to-end check pass). No advisories (GitHub, OSV, 14 December 2026); vodozemac 0.12.0 inside, past the vodozemac advisories of November 2026. 19.3.0 came out 14 December 2026 (dehydration-key changes only): not taken up yet |
| [Traefik](https://github.com/traefik/traefik) | MIT | test system: reverse proxy (P3) | daily watch: `traefik` | 3.8.2. Advisories checked 14 December 2026: none open at 3.8.2 (the December fixes shipped in 3.8.1) |
| [PostgreSQL](https://github.com/postgres/postgres) | PostgreSQL | test system: shared database (P3) | publishes no GitHub releases or advisories; checked on postgresql.org/support/security at each update | 18.7, official Docker image. Advisories checked 14 December 2026 (tool check report): none open at 18.7 |
| [authentik](https://github.com/goauthentik/authentik) | MIT (core; authentik/enterprise under its own licence, not used) | test system: sign-in (P3) | daily watch: `authentik` | 2026.11.0. Advisories checked 14 December 2026: none open at 2026.11.0 (the November critical fixes are included) |
| [Prometheus](https://github.com/prometheus/prometheus) | Apache-2.0 | test system: monitoring (P3) | daily watch: `prometheus` | 3.17.0. Advisories checked 14 December 2026: none open |
| [Grafana](https://github.com/grafana/grafana) | AGPL-3.0 | test system: monitoring dashboards (P3) | daily watch: `grafana` | 13.4.0 (OSS). Advisories checked 14 December 2026: none open; the CVEs that affected 13.3.2 are fixed in 13.3.3 and 13.4.0 |
| [Grafana Loki](https://github.com/grafana/loki) | AGPL-3.0 | test system: logs (P3) | daily watch: `loki` | 3.7.11. Advisories checked 14 December 2026: none published |
| [Grafana Alloy](https://github.com/grafana/alloy) | Apache-2.0 | test system: log collection and uptime probes (P3) | daily watch: `alloy` | 1.23.0, with its built-in blackbox exporter for uptime and certificate checks. Advisories checked 14 December 2026: none published |
| [node_exporter](https://github.com/prometheus/node_exporter) | Apache-2.0 | test system: host metrics (P3) | daily watch: `node-exporter` | 1.13.1. Advisories checked 14 December 2026: none published |
| [cAdvisor](https://github.com/google/cadvisor) | Apache-2.0 | test system: container metrics (P3) | daily watch: `cadvisor` | 0.61.1. Advisories checked 14 December 2026: none published |

## Code borrowed into this repository

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [ERPNext integrations (the maintainers' own)](https://github.com/rdavuluri44/erpnext_drive_integrations) | AGPL-3.0-or-later | tools, tests, branding | our own code, copied once |  |
| [ERPNext integrations monitoring and identity (the maintainers' own)](https://github.com/rdavuluri44/erpnext_drive_integrations) | AGPL-3.0-or-later | deployment/base/monitoring | our own code, adapted once (Loki and Prometheus configuration, Grafana provisioning) |  |

## Being evaluated or chosen, not in the code yet

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [Forgejo](https://codeberg.org/forgejo/forgejo) | to verify | P4 | — | Recorded as the alternative for code hosting and checks; not examined |
| [matrix-nio](https://github.com/matrix-nio/matrix-nio) | ISC | considered for UTC (Matrix, end-to-end encrypted rooms) | — | Checked 14 December 2026 for reading end-to-end encrypted rooms on the server: fails 'actively maintained' (newest release 0.26.0 of 23 July 2026, no commit since then). Not used; encrypted rooms are not read in the first UTC slice |
