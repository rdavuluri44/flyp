# Flyp API and web client on the test system

One container, `flyp-api`, built from `modules/flyp-api/Dockerfile` (the web client is built into it), on the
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
   - saves the running container's logs, compressed, under `/var/log/flyp/web` (kept 30 days) before recreating it;
   - builds the image `flyp-api:<revision>` (base images pinned by digest), starts it, waits until it is healthy and
     records the revision in the web folder's `REVISION`.
3. Check from a computer that trusts the test system's certificate authority:
   `python modules/flyp-api/tests/remote_check.py https://app.<domain> --ca <ca file>` (software passkeys; leaves a
   `check-…` user behind).

Memory limit 256 MB (`FLYP_API_MEMORY`). The container runs read-only, as an unprivileged user, with no Linux
capabilities. Migrations run at every start (`alembic upgrade head`).

## Rolling back

Images are kept by revision: set `FLYP_WEB_REVISION` to the previous revision and run
`docker compose -f deployment/web/compose.yml up -d` from that revision's checkout. Migrations so far only add
tables; a migration that changes data will say how to go back.

## Monitoring

Health: `GET /api/health` (database included), used by the container's health check. The API has no metrics
endpoint yet; uptime checks of `https://app.<domain>/api/health` belong to the base monitoring.

## AI-assisted development

Prepared with AI assistance (Claude Code).
