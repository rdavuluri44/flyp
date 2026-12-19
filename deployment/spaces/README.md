# Locked spaces (`deployment/spaces`)

One **locked space** per user and one per family (P3): the apps that hold a person's or a household's own data,
one copy per space. The workflow, rules and setup checklist are in the guide
[`docs/guides/apps-and-spaces.md`](../../docs/guides/apps-and-spaces.md); the shared services and the tool are in
[`deployment/apps`](../apps/README.md).

For now a space is a plain folder and a set of containers. Encrypting each space with its owner's key (opened by
their phone or tablet) is built later; nothing here depends on it, and the folder layout is the unit that will be
encrypted.

## Make a space

    sudo deployment/spaces/new-space <name> [--owner <authentik user>]... [--kind user|family]

- `<name>`: 2 to 20 lower-case letters and digits, starting with a letter; not `admin`, `auth`, `matrix`,
  `account`, `office`, `mail`, `front`, `postmaster`, `abuse` or `root`. Default owner: the user of the same name.
- Running it again repairs the space and changes nothing that is right (folders, secrets, databases, sign-in
  clients, containers, mail routes, bridge registrations).

What it does, in order: folders under `/opt/flyp/test/apps/spaces/<name>/` with each app's owner; `space.json`
(name, kind, owners, date); the space's authentik group with its owners and the `flyp_space` claim (the base's `new-space-group`); the sign-in clients
in authentik, limited to that group; the space's secrets and env files under
`/opt/flyp/secrets/apps/spaces/<name>/`; databases `sp_<name>_nextcloud`, `_paperless`, `_vikunja`, `_whatsapp`,
`_telegram` on the shared PostgreSQL server; the bridges' settings; `compose.yaml` (a copy of
`template/compose.yaml`) and `.env`; `docker compose up`; then the space's mail server, Nextcloud's apps, office
editing and sign-in; then the mail front's routes and Synapse's bridge registrations.

## What runs in a space (`template/compose.yaml`, project `flyp-space-<name>`)

| Container | Version (pinned by digest) | Address | Data |
|:--|:--|:--|:--|
| `stalwart` | Stalwart 1.3.0 | `mail-<name>.<domain>` (JMAP; SMTP from the front only) | `stalwart/` |
| `nextcloud`, `nextcloud-cron` | Nextcloud 35.0.4 (Debian, Apache) with Notes 6.1.2, Memories 11.1.4, Recognize 13.2.1, user_oidc 8.13.0, ONLYOFFICE connector 10.2.1 | `files-<name>.<domain>` | `nextcloud/` |
| `paperless` | Paperless-ngx 3.6.0 | `docs-<name>.<domain>` | `paperless/` |
| `vikunja` | Vikunja 2.8.0 | `tasks-<name>.<domain>` | `vikunja/` |
| `redis` | Redis 8.12.2 (Alpine) | — | `redis/` |
| `whatsapp`, `telegram` | mautrix-whatsapp and mautrix-telegram v0.2611.0 | — (Matrix bridges) | `bridges/` |

- **Mail:** the space's address is `<name>@<mail domain>`, plus-addresses included (`<name>+shop@...`). JMAP only:
  IMAP, POP3, ManageSieve and submission listeners are removed. Mail for the space's own address stays; all other
  mail, other spaces' addresses of the same domain included (split delivery), goes to the mail front. Mail from
  another Flyp space skips the spam filter; check it with `flyp_apps.py mail check <from> <to>`.
- **Nextcloud's apps** are downloaded from their publishers' releases and checked against the published SHA-256
  (`flyp_apps.py`, `NEXTCLOUD_APPS`); the app store is not used, so a version never moves by itself.
- **Office editing:** the ONLYOFFICE connector points the browser at `office.<domain>` and talks to the editor on the
  internal network, signed with the shared key.
- **Recognize** runs natively (the processor needs AVX, not AVX2), with faces, objects and landmarks; video and
  music recognition are off. Its jobs keep to the space's night window (below).
- **Paperless's AI features** use local embeddings only (Hugging Face `all-MiniLM-L6-v2`, downloaded once); no
  cloud model and no large language model is configured.
- **Telegram** starts only when the server has Telegram API keys in `/opt/flyp/secrets/apps/telegram-api.env`
  (`TELEGRAM_API_ID`, `TELEGRAM_API_HASH`). They come from my.telegram.org with a person's phone number, so the set-up
  never makes them; without them the bridge refuses to start.
- **Linking WhatsApp or Telegram** needs the person's phone and is done by the person in the Flyp app later; the
  set-up links nothing. Only the space's owners may use its bridges.

## Settings for spaces

Defaults and ranges in `deployment/apps/flyp_apps.py` (`SETTINGS`), overridden in the server's settings file. They
apply to every space; a change takes effect when `new-space` or `space configure` runs for a space again. Who may
change them: the server's administrator.

| Setting | Default | Allowed | What it does |
|:--|:--|:--|:--|
| `FLYP_SPACE_GROUP_PREFIX` | `flyp-space-` | one line, no $ | Only members of the authentik group <prefix><space> may open a space's apps; empty: any signed-in person (only for a base without space groups) |
| `FLYP_SPACE_MAINTENANCE_HOUR` | `23` | 0 to 23 | Start (UTC) of each Nextcloud's 4-hour night window for heavy jobs such as photo recognition |
| `FLYP_SPACE_OCR_LANGUAGE` | `eng` | one line, no $ | Paperless's text-recognition languages (Tesseract codes joined by +) |
| `FLYP_SPACE_PAPERLESS_AI` | `true` | `true` or `false` | Paperless's AI features (local embeddings only; no cloud AI) |
| `FLYP_SPACE_PAPERLESS_AI_CRON` | `10 23 * * *` | cron, five fields | When Paperless refreshes its AI index |
| `FLYP_SPACE_PHP_MEMORY_LIMIT` | `512M` | one line, no $ | Nextcloud's PHP memory limit |
| `FLYP_SPACE_UPLOAD_LIMIT` | `4G` | one line, no $ | Largest file uploaded to Nextcloud |
| `FLYP_SPACE_REDIS_MAXMEMORY` | `64mb` | one line, no $ | Cap of each space's Redis |
| `FLYP_MEM_SPACE_STALWART` | 256 MB | 128 to 2048 MB | Each space's Stalwart |
| `FLYP_MEM_SPACE_REDIS` | 96 MB | 32 to 512 MB | Each space's Redis |
| `FLYP_MEM_SPACE_NEXTCLOUD` | 768 MB | 384 to 4096 MB | Each space's Nextcloud (web) |
| `FLYP_MEM_SPACE_NEXTCLOUD_CRON` | 2048 MB | 256 to 6144 MB | Each space's Nextcloud background jobs (photo recognition) |
| `FLYP_MEM_SPACE_PAPERLESS` | 1536 MB | 512 to 4096 MB | Each space's Paperless-ngx |
| `FLYP_MEM_SPACE_VIKUNJA` | 128 MB | 64 to 1024 MB | Each space's Vikunja |
| `FLYP_MEM_SPACE_BRIDGE` | 128 MB | 64 to 1024 MB | Each space's WhatsApp and Telegram bridge (each) |

`FLYP_MEM_SPACE_*` are Docker memory limits. Measured use is in the guide.
