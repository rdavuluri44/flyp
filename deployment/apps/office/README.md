# Office editing (`flyp-office`)

ONLYOFFICE Docs 10.0.0 (Community), shared once per server (P3): the editing engine every space's Nextcloud opens
documents in. Guide: [`docs/guides/apps-and-spaces.md`](../../../docs/guides/apps-and-spaces.md).

- **Address:** `office.<domain>` for browsers. Nextcloud reaches it at `http://flyp-onlyoffice/` and it fetches and
  saves files at `http://flyp-space-<name>-nextcloud/` on the internal network (`ALLOW_PRIVATE_IP_ADDRESS`).
- **Every request is signed** with one shared key (JWT), in `/opt/flyp/secrets/apps/office/jwt`; each space's
  connector gets the same key.
- **Database:** `flyp_onlyoffice` on the shared PostgreSQL server (its built-in PostgreSQL is not used). Its own
  RabbitMQ and Redis run inside the container.
- **Licence:** AGPL-3.0; the legal notices and the ONLYOFFICE logo stay visible; "recommended up to 20 users" in
  the Community edition, which is enough for a family.
- **Memory:** the vendor asks for 4 GB; the limit is `FLYP_MEM_ONLYOFFICE`, measured use is in the guide.

Settings: [`deployment/apps/README.md`](../README.md#settings).
