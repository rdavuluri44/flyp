# Flyp API and web client on the test system

Two containers from one image: `flyp-api` (the API and web client) and `flyp-utc` (the UTC worker taking in each
space's mail and chat; no web port). `flyp-api`, built from `modules/flyp-api/Dockerfile` (the web client is built into it), on the
`flyp` Docker network behind the base proxy at `https://app.<FLYP_TEST_DOMAIN>`, API under `/api`. Its database is
`flyp_api` on the shared PostgreSQL server.

## Requirements

The base stacks deployed first: the proxy (HTTPS with the test system's certificate authority), PostgreSQL and the
`new-database` script (see `deployment/base`). The machine's settings file (`deployment/test/flyp-test.env.example`,
copied to the base folder on the machine, never committed) with `FLYP_TEST_DOMAIN`.

## Deploying

1. Put this repository's revision on the machine in the web folder (for example `/opt/flyp/test/web/src`), with a
   `REVISION` file holding the commit id.
2. As root: `deployment/web/deploy.sh` (or `--env <file>` for another settings file). It:
   - creates the database and login `flyp_api` (`new-database`);
   - generates the API's server secret once, and gives the container read-only copies of it and of the database
     password, owned by the container's user (secrets are never printed);
   - gives UTC its access to each space (`utc_access.py`, see the UTC guide): the space mail server's administrator
     secret copied for the container user, a Matrix device token per person's space (registered in the Matrix
     Authentication Service, linked to authentik), and `spaces.json`. With `FLYP_UTC_TEST_PEOPLE=demo2` it also
     issues a chat token for the test person, used only by the end-to-end check;
   - saves the running containers' logs, compressed, under `/var/log/flyp/web` (kept 30 days) before recreating it;
   - builds the image `flyp-api:<revision>` (base images pinned by digest), starts it, waits until it is healthy and
     records the revision in the web folder's `REVISION`.
3. UTC end to end, on the machine: `sudo deployment/web/e2e-utc.sh` (mail between spaces, chat from demo2, an
   unknown sender, a subject from two people on two channels, replies by mail and by chat; one line per step; the
   Flyp API user `demo1` it makes is removed at the end).
4. Check from a computer that trusts the test system's certificate authority:
   `python modules/flyp-api/tests/remote_check.py https://app.<domain> --ca <ca file>` (software passkeys; leaves a
   `check-…` user behind).

Memory limits 256 MB for `flyp-api` (`FLYP_API_MEMORY`) and 192 MB for `flyp-utc` (`FLYP_UTC_MEMORY`); measured on
14 December 2026 after taking in the test spaces: 84 MB and 57 MB. The container runs read-only, as an unprivileged user, with no Linux
capabilities. Migrations run at every start (`alembic upgrade head`).

## Rolling back

Images are kept by revision: set `FLYP_WEB_REVISION` to the previous revision and run
`docker compose -f deployment/web/compose.yml up -d` from that revision's checkout. Migrations so far only add
tables; a migration that changes data will say how to go back.

## Monitoring

Health: `GET /api/health` (database included), used by `flyp-api`'s health check. `flyp-utc` has no web port and
no health check: its loops log `utc_source_failed` and retry, and the base monitoring alerts on a container that
stops or restarts. The API has no metrics
endpoint yet; uptime checks of `https://app.<domain>/api/health` belong to the base monitoring.

## AI-assisted development

Prepared with AI assistance (Claude Code).
