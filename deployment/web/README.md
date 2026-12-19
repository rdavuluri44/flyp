# Flyp API and web client on the test system

Three containers: `flyp-api` (the API and web client) and `flyp-utc` (the UTC worker taking in each space's mail and
filing attachments into each space's Nextcloud and Paperless; no web port) from one image, and `flyp-utc-crypto` (each space's Matrix device with end-to-end encryption, built from
`modules/utc-matrix-crypto/Dockerfile`; it hands chat to the API's intake and sends replies; no proxy route). `flyp-api`, built from `modules/flyp-api/Dockerfile` (the web client is built into it), on the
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
   - generates the API's server secret and the internal secret (`utc-internal`, shared by the API and the
     encryption worker) once, and gives the containers read-only copies of them and of the database password, owned
     by the containers' user (secrets are never printed); makes the crypto store folder `utc-crypto` (mode 700);
   - gives UTC its access to each space (`utc_access.py`, see the UTC guide): the space mail server's administrator
     secret copied for the container user, a Matrix device token per person's space (registered in the Matrix
     Authentication Service, linked to authentik), the family space's own Matrix account and device token, each
     space's crypto store key, for attachments a Nextcloud app password ("Flyp UTC", for the owner's account or the
     family space's own account, made if missing) and the space's Paperless administrator secret, for tasks the UTC's
     own Vikunja account `flyp-utc` with its API token ("Flyp UTC", written into Vikunja's token table) and the shared
     project "From messages", and `spaces.json`. With `FLYP_UTC_TEST_PEOPLE=demo2` it also issues two chat tokens
     for the test person (a plain one and one for its own encrypting client) and, per space, a second Vikunja token
     that may also change tasks, used only by the end-to-end check;
   - saves the running containers' logs, compressed, under `/var/log/flyp/web` (kept 30 days) before recreating it;
   - builds the images `flyp-api:<revision>` and `flyp-utc-crypto:<revision>` (base images pinned by digest), starts
     them, waits until the API is healthy and records the revision in the web folder's `REVISION`.
3. UTC end to end, on the machine: `sudo deployment/web/e2e-utc.sh` (mail between spaces, chat from demo2, an
   unknown sender, a subject from two people on two channels, replies by mail and by chat, and an end-to-end encrypted
   room from demo2's own encrypting client, started next to the check as `flyp-utc-e2e-person` and removed after;
   search within a space; a photo and a PDF by mail and a photo by chat filed into demo1's Nextcloud and Paperless,
   and nothing filed twice when the mail is taken in again; tasks made from the family mail and from demo2's chat
   message in demo1's Vikunja, once each, with the excerpt and link back, shown in the thread and shown done once
   marked done in Vikunja, and the task refusals; task suggestions; documents scanned straight into demo1's
   Paperless (a bill letter with a correspondent and a tag, a page without a correspondent) in the right thread,
   subject and Unsorted, searchable, with a suggestion, and the owners' group in Paperless seeing what the UTC filed
   (a reader made for the check and removed after); one line per step; the Flyp API user `demo1` it makes is
   removed at the end; the test photos and documents stay in demo1's apps).
4. Check from a computer that trusts the test system's certificate authority:
   `python modules/flyp-api/tests/remote_check.py https://app.<domain> --ca <ca file>` (software passkeys; leaves a
   `check-…` user behind).

Memory limits 256 MB for `flyp-api` (`FLYP_API_MEMORY`), 256 MB for `flyp-utc` (`FLYP_UTC_MEMORY`; raised from 192 MB
on 15 December 2026, since an attachment up to `utc_attachment_max_mb` is held in memory while it is filed) and 256 MB for
`flyp-utc-crypto` (`FLYP_UTC_CRYPTO_MEMORY`; Node.js heap 160 MB); measured on 14 December 2026 after taking in the
test spaces and the end-to-end check: 85 MB, 56 MB and 58 MB (two spaces). The container runs read-only, as an unprivileged user, with no Linux
capabilities. Migrations run at every start (`alembic upgrade head`).

## Rolling back

Images are kept by revision: set `FLYP_WEB_REVISION` to the previous revision and run
`docker compose -f deployment/web/compose.yml up -d` from that revision's checkout. Going back to a revision without
the encryption worker leaves its crypto store folder unused (keep it: it holds the devices' identities). Migrations so far only add
tables and columns. An older image refuses to start on a database migrated past what it knows, so going back across
`0003` (search text, full-text index, attachments table) is: with the newer image still in place,
`docker exec flyp-api python -m alembic downgrade 0002` (drops those, keeps everything else), then start the older
revision. Going back across `0006` (documents from Paperless): first remove the document items (`DELETE FROM
utc_items WHERE source = 'paperless'` in `flyp_api`; they are read again from Paperless later), then `alembic
downgrade 0005`. The group "Flyp space owners" in each space's Paperless and its members can stay. A migration that changes data will say how to go back.

## Monitoring

Health: `GET /api/health` (database included), used by `flyp-api`'s health check; `flyp-utc-crypto` answers
`GET /health` on its internal port 8010 (each space's device state), used by its health check. `flyp-utc` has no web port and
no health check: its loops log `utc_source_failed` and retry, and the base monitoring alerts on a container that
stops or restarts. The API has no metrics
endpoint yet; uptime checks of `https://app.<domain>/api/health` belong to the base monitoring.

## AI-assisted development

Prepared with AI assistance (Claude Code).
