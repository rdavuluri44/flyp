# Chat (`flyp-chat`)

Synapse 1.167.0 with the Matrix Authentication Service (MAS) 1.31.0, shared once per server (P3). Guide:
[`docs/guides/apps-and-spaces.md`](../../../docs/guides/apps-and-spaces.md).

- **Addresses:** `matrix.<domain>` (Synapse; the server name, so Matrix IDs are `@user:matrix.<domain>`) and
  `account.<domain>` (MAS). The login, logout and refresh paths on `matrix.<domain>` go to MAS.
- **Sign-in:** only through MAS, which sends people to authentik (client `flyp-chat`); no passwords, no
  registration. The Matrix user name is the authentik user name; name and mail address come from authentik and
  cannot be changed in chat.
- **Databases:** `flyp_synapse` and `flyp_mas` on the shared PostgreSQL server (`allow_unsafe_locale`: the base
  makes databases with the server's default collation).
- **Bridges:** each space's WhatsApp and Telegram bridge registers here; `flyp_apps.py` writes one registration file
  per bridge into `/opt/flyp/test/apps/shared/chat/appservices/` and lists them in Synapse's configuration. Each
  bridge owns only its own names (`@wa_<space>_...`, `@tg_<space>_...`).
- **Federation** with other Matrix servers is off (`FLYP_CHAT_FEDERATION`); it needs the rented pipe.
- **Files:** `/opt/flyp/test/apps/shared/chat/{synapse,mas}` (configuration with secrets, root and the service's
  user only), `synapse-data` (media). Synapse's signing key and MAS's key are made once and kept: replacing MAS's
  key signs everyone out.

Settings: [`deployment/apps/README.md`](../README.md#settings). Parts of the configuration follow the maintainers'
other project (ERPNext_Owncloud_Stalwart_Integrations, `integrations/chat/configure.py`), AGPL-3.0-or-later.
