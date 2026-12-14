# Open-source projects

> Generated from `docs/open-source.json` by `tools/open_source.py render`; edit the JSON. Every project we
> use, borrow code from or evaluate, with its licence, where we use it and how we track it. Licences
> as read from each repository on the date of the entry; "to verify" where the repository states none.

## In use

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [actions/checkout](https://github.com/actions/checkout) | MIT | pull request checks, upstream watch | daily watch: `actions-checkout` | No advisories shown on 5 December 2026 |
| [actions/setup-python](https://github.com/actions/setup-python) | MIT | pull request checks, upstream watch | daily watch: `actions-setup-python` | No advisories shown on 5 December 2026 |
| [CPython](https://github.com/python/cpython) | PSF-2.0 | repository tools | daily watch: `cpython` | 3.14.10. CVE-2026-124249 (http.cookiejar), checked 5 December 2026: not affected, our tools keep no cookies. 3.15 not taken up yet |
| [Stalwart](https://github.com/stalwartlabs/stalwart) | AGPL-3.0-only OR LicenseRef-SEL (core); enterprise parts LicenseRef-SEL | mail front, locked spaces: mail, contacts, calendar, P3 | no single licence file (REUSE folder LICENSES/), which the daily watch cannot compare yet; releases and advisories followed by hand at each version change (P3) | Image pinned by digest. Branding, undelete, multi-tenancy, SCIM and AI are Enterprise-only (SEL), not used. One Stalwart per space, so multi-tenancy is not needed. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [Synapse](https://github.com/element-hq/synapse) | AGPL-3.0 | chat, P3 | daily watch: `synapse` | Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [Matrix Authentication Service](https://github.com/element-hq/matrix-authentication-service) | AGPL-3.0 | chat sign-in, P3 | daily watch: `matrix-authentication-service` | GHSA-6wfp-jq3r-j9xh (high) fixed in 1.4.1; passwords are off in our configuration anyway. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [mautrix-whatsapp](https://github.com/mautrix/whatsapp) | AGPL-3.0 | locked spaces: WhatsApp link, P3 | daily watch: `mautrix-whatsapp` | Image from dock.mau.dev, pinned by digest. One lead developer. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [mautrix-telegram](https://github.com/mautrix/telegram) | AGPL-3.0 | locked spaces: Telegram link, P3 | daily watch: `mautrix-telegram` | Needs Telegram API keys from my.telegram.org before it starts; the set-up leaves it off without them. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [Nextcloud](https://github.com/nextcloud/server) | AGPL-3.0 | locked spaces: files, notes, photos, P3 | daily watch: `nextcloud-server` | Docker official image (Debian, Apache), pinned by digest. Advisories are published in nextcloud/security-advisories; none open at 35.0.4 on 14 December 2026. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [Nextcloud Notes](https://github.com/nextcloud/notes) | AGPL-3.0 | locked spaces: notes, P3 | daily watch: `nextcloud-notes` | Release file checked against its SHA-256. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [Memories](https://github.com/pulsejet/memories) | AGPL-3.0 | locked spaces: photos, P3 | daily watch: `nextcloud-memories` | Release file checked against its SHA-256. One main maintainer. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [Recognize](https://github.com/nextcloud/recognize) | AGPL-3.0 | locked spaces: photo recognition, P3 | daily watch: `nextcloud-recognize` | Release file checked against its SHA-256; models from its source archive. Native TensorFlow tried on the FX-8320 (AVX, no AVX2): works. One main developer. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [user_oidc](https://github.com/nextcloud/user_oidc) | AGPL-3.0 | locked spaces: Nextcloud sign-in, P3 | daily watch: `nextcloud-user-oidc` | Release file (nextcloud-releases/user_oidc) checked against its SHA-256. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [ONLYOFFICE connector for Nextcloud](https://github.com/ONLYOFFICE/onlyoffice-nextcloud) | AGPL-3.0 | locked spaces: office editing, P3 | daily watch: `onlyoffice-nextcloud` | Release file checked against its SHA-256. Last release 25 September 2026: leaves the three-month window on 25 December 2026 without a new one. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [ONLYOFFICE Docs](https://github.com/ONLYOFFICE/DocumentServer) | AGPL-3.0 | office editing (shared), P3 | daily watch: `onlyoffice-docs` | Image pinned by digest. No GHSA feed: NVD and the vendor are read by hand; the Rapid7 findings of November 2026 are fixed in 10.0.0. Converters tried on the FX-8320: work. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [Paperless-ngx](https://github.com/paperless-ngx/paperless-ngx) | GPL-3.0 | locked spaces: documents, P3 | daily watch: `paperless-ngx` | Image pinned by digest. AI features (local embeddings, sqlite-vec) tried on the FX-8320 without AVX2: work. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [Vikunja](https://github.com/go-vikunja/vikunja) | AGPL-3.0 | locked spaces: tasks and projects, P3 | daily watch: `vikunja` | Image pinned by digest. 131 advisories in 12 months; patch promptly. Since 2.x some features need a paid licence key (admin panel, time tracking, audit logs, user invites): reported to the owner, see the guide. Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |
| [Redis](https://github.com/redis/redis) | AGPL-3.0 (chosen from RSALv2, SSPLv1 or AGPLv3 for Redis 8) | locked spaces: cache and task queue, P3 | daily watch: `redis` | Image redis:8.12.2-alpine pinned by digest. Redis 8 is offered under three licences; we use it under AGPLv3. Alternative: Valkey (BSD-3-Clause). Checked 14 December 2026 (tool check, private record): no advisory open at the pinned version; the listed advisories are fixed in earlier versions. |

## Code borrowed into this repository

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [ERPNext integrations (the maintainers' own)](https://github.com/rdavuluri44/erpnext_drive_integrations) | AGPL-3.0-or-later | tools, tests, branding | our own code, copied once |  |

## Being evaluated or chosen, not in the code yet

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [Forgejo](https://codeberg.org/forgejo/forgejo) | to verify | P4 | — | Recorded as the alternative for code hosting and checks; not examined |
| [Valkey](https://github.com/valkey-io/valkey) | BSD-3-Clause | P3 | — | The alternative to Redis for the spaces cache and queue; not tried. |
| [Nextcloud Deck](https://github.com/nextcloud/deck) | AGPL-3.0 | P3 | — | The alternative to Vikunja on record (design guide); not tried. |
