# Apps on a Flyp server (`deployment/apps`)

The services that run **once per server** and the tool that sets up both them and every locked space (P3). The
locked spaces themselves are in [`deployment/spaces`](../spaces/README.md). The workflow, rules and setup checklist
are in the guide [`docs/guides/apps-and-spaces.md`](../../docs/guides/apps-and-spaces.md).

| Stack (compose project) | What | README |
|:--|:--|:--|
| `flyp-mail-front` | Stalwart 1.3.0: receives all mail for the Flyp mail domain and hands each message to the recipient's space | [mail-front](mail-front/README.md) |
| `flyp-chat` | Synapse 1.167.0 with the Matrix Authentication Service 1.31.0 (sign-in through authentik) | [chat](chat/README.md) |
| `flyp-office` | ONLYOFFICE Docs 10.0.0, the editing engine every space's Nextcloud uses | [office](office/README.md) |

## The tool: `flyp_apps.py`

Runs on the server as root, from a copy of this repository at the commit being deployed
(`/opt/flyp/test/apps/src` on the test system, with the commit in `REVISION`):

| Command | What it does |
|:--|:--|
| `check` | Prints every setting with its effective value, after checking it against its range |
| `ready` | Shows which parts of the base are ready: the `flyp` network, PostgreSQL, `new-database`, the test CA, authentik |
| `shared up [--only mail-front\|chat\|office]` | Makes secrets, databases and sign-in clients, writes the configuration, starts the shared stacks and configures the mail front |
| `space new <name> [--owner <user>]... [--kind user\|family]` | One locked space (also `deployment/spaces/new-space`) |
| `space configure <name>` | Repeats a space's configuration (mail, Nextcloud apps, sign-in); changes nothing that is right |
| `space list` | The spaces on this server |
| `mail sync` | Gives the mail front the routes of every space |
| `mail check <from> <to>` | Sends from one space to another through JMAP submission and checks it reaches the Inbox |
| `authentik list` / `authentik clients` | Lists / makes the sign-in clients the apps need, with the base's `new-oidc-client` |
| `measure` | Memory of every container (`docker stats --no-stream`), per space and for the shared apps, and how many spaces fit in 16 GB |

It relies on the base (P3, base part): the Docker network `flyp`, Traefik with the entry point `websecure`, the
shared PostgreSQL server `flyp-postgres` with `/opt/flyp/test/base/bin/new-database`, the test certificate authority,
and authentik with `/opt/flyp/test/base/bin/new-oidc-client`.

**Secrets** are made on the server, kept one per file under `/opt/flyp/secrets/apps/` (root, mode 600) and passed to
containers through env files there. Database passwords come from `/opt/flyp/secrets/db/<name>`, sign-in client
secrets from `/opt/flyp/secrets/authentik/clients/<client>`. Nothing is printed.

**Addresses** (all HTTPS through Traefik): `matrix.<domain>` (Synapse; Matrix IDs end in `:matrix.<domain>`),
`account.<domain>` (MAS), `office.<domain>` (ONLYOFFICE), and for each space `mail-`, `files-`, `docs-` and
`tasks-<space>.<domain>`.

## Settings

Every setting has its default and allowed range in `flyp_apps.py` (`SETTINGS`), and nowhere else. The server's
settings file `/opt/flyp/test/apps/apps.env` (not in the repository; see `apps.env.example`) overrides them;
`check` refuses a value outside its range. Settings that only concern the spaces are listed in
[`deployment/spaces/README.md`](../spaces/README.md). Who may change them: the server's administrator.

| Setting | Default | Allowed | What it does |
|:--|:--|:--|:--|
| `FLYP_TEST_DOMAIN` | (required) | a domain name | Every web address is <app>.<this>; on the FX machine a public wildcard name |
| `FLYP_HOME_NETWORK` | (required) | a network (CIDR) | The only network (besides the spaces) the mail front accepts mail from |
| `FLYP_MAIL_DOMAIN` | (empty) | empty or a domain name | The Flyp mail domain; empty means FLYP_TEST_DOMAIN |
| `FLYP_TIME_ZONE` | `UTC` | one line, no $ | Time zone of Paperless and Vikunja |
| `FLYP_APPS_ROOT` | `/opt/flyp/test/apps` | an absolute path | Folder of the apps part on the server |
| `FLYP_SECRETS` | `/opt/flyp/secrets` | an absolute path | Root-only folder of secrets; the apps use <this>/apps |
| `FLYP_POSTGRES_HOST` | `flyp-postgres` | a host name | The shared PostgreSQL server on the flyp network |
| `FLYP_NEW_DATABASE` | `/opt/flyp/test/base/bin/new-database` | an absolute path | The base's script that makes a database and its login |
| `FLYP_DB_SECRETS` | `/opt/flyp/secrets/db` | an absolute path | Where that script keeps each database password |
| `FLYP_CA_CERT` | `/opt/flyp/test/base/ca/flyp-test-ca.crt` | an absolute path | The test certificate authority's public certificate |
| `FLYP_TRAEFIK_ENTRYPOINT` | `websecure` | one line, no $ | Traefik's HTTPS entry point name |
| `FLYP_AUTH_HOST` | (empty) | empty or a domain name | authentik address; empty means auth.<FLYP_TEST_DOMAIN> |
| `FLYP_NEW_OIDC_CLIENT` | `/opt/flyp/test/base/bin/new-oidc-client` | an absolute path | The base's script that makes a sign-in client in authentik |
| `FLYP_OIDC_CLIENT_SECRETS` | `/opt/flyp/secrets/authentik/clients` | an absolute path | Where that script keeps each client secret |
| `FLYP_NEW_SPACE_GROUP` | `/opt/flyp/test/base/bin/new-space-group` | an absolute path | The base's script that makes a space's authentik group, its owners and the flyp_space claim |
| `FLYP_MAIL_CLAIM` | `flyp_space` | `flyp_space` or `preferred_username` | The sign-in claim a space's mail server takes as the mailbox name: flyp_space (the space's name, set by the base for the space's members) or preferred_username (only a space named after its one owner) |
| `FLYP_MAIL_FRONT_BIND` | `0.0.0.0` | one line, no $ | Host address the mail front listens on for SMTP |
| `FLYP_MAIL_FRONT_SMTP_PORT` | `25` | 1 to 65535 | Host port of the mail front (SMTP) |
| `FLYP_MAIL_PIPE_HOST` | (empty) | one line, no $ | The rented server that passes mail to and from the internet; empty: no outside mail |
| `FLYP_CHAT_FEDERATION` | `off` | `off` or `on` | Chat with other Matrix servers (needs the rented pipe) |
| `FLYP_CHAT_MAX_UPLOAD_MB` | `50` | 1 to 2048 | Largest file a chat message can carry |
| `FLYP_MEM_MAIL_FRONT` | 256 MB | 128 to 2048 MB | Mail front |
| `FLYP_MEM_SYNAPSE` | 768 MB | 256 to 8192 MB | Synapse |
| `FLYP_MEM_MAS` | 192 MB | 64 to 1024 MB | Matrix Authentication Service |
| `FLYP_MEM_ONLYOFFICE` | 3072 MB | 1536 to 8192 MB | ONLYOFFICE Docs |

Values derived at each deploy, not settings: the `flyp` network's range, Traefik's address on it (the sign-in
address inside the network, see the guide), and the hosts `matrix.`, `account.` and `office.<FLYP_TEST_DOMAIN>`.

## Tests

`tests/test_flyp_apps.py`: settings and ranges, space names, the mail front's rules, Synapse, MAS and bridge
settings, sign-in clients, the memory report, image digests, Nextcloud app checksums, and that every setting is in
these READMEs.

Parts of the chat configuration and the Stalwart admin calls follow the maintainers' other project
(ERPNext_Owncloud_Stalwart_Integrations), AGPL-3.0-or-later. Written with AI assistance (Claude Code).
