# Sign-in: authentik (`deployment/base/authentik`)

authentik 2026.11.0 (server and worker) at `https://auth.<FLYP_TEST_DOMAIN>`, with its own database `authentik` on
`flyp-postgres` (made by `new-database`). No Redis: authentik keeps cache, tasks and sessions in PostgreSQL since
2025.10. Guide: [operations-test-system](../../../docs/guides/operations-test-system.md).

## How people sign in (blueprint `blueprints/flyp-sign-in.yaml`)

- **Passkey by default.** The sign-in flow `flyp-authentication` (the default brand's sign-in) asks for the user name
  or mail address, or offers a passkey straight away, then requires a passkey (WebAuthn, user verification
  required). Family members have no password, so they are never asked for one.
- **The backup door.** Only the superuser marked with the attribute `flyp_backup_door` signs in with a password:
  `akadmin`, the local administrator created at first start, marked by `deploy.sh authentik`. Its password is
  generated into `/opt/flyp/secrets/authentik/admin-password` (root, mode 600) and never printed. It is for when
  passkeys or a device are lost; keep it in the owner's password manager. A password anyone else adds in their own
  settings never opens the password step.
- **Joining.** A family member joins through a single-use invitation for the flow `flyp-enrolment`: user name, name,
  optional mail address, then a passkey is registered and they are signed in. They land in the group `Flyp family`.
  No password is ever set.
- **Adding a person directly, or a lost passkey.** `new-person` (below) makes the account without a password and a
  one-time passkey link; the person opens it, is signed in once and adds a passkey in their settings (MFA devices,
  Enroll, Passkey). The same link replaces a lost passkey (`new-person --link`).
- **Groups.** `Flyp family` (members) and `Flyp admins` (superusers; admin rights in authentik and Admin in Grafana).
  An admin who joined by invitation still signs in with a passkey: they have no password.

## Clients for apps (OpenID Connect)

```sh
sudo /opt/flyp/test/base/bin/new-oidc-client <slug> "<App name>" https://<app>.<domain>/<callback> \
     [--redirect <another uri>]... [--group "<authentik group>"]... [--launch https://<app>.<domain>/] [--public]
sudo /opt/flyp/test/base/bin/new-oidc-client --claim <slug> <key>=<value>...   # add or change claims only
sudo /opt/flyp/test/base/bin/new-oidc-client --add-group <slug> "<group>"      # one more group may use the app
sudo /opt/flyp/test/base/bin/new-oidc-client --remove <slug>
```

- Client id = `<slug>`. A confidential client's secret is generated once into
  `/opt/flyp/secrets/authentik/clients/<slug>` (root, mode 600, no newline) and never printed.
- Issuer `https://auth.<domain>/application/o/<slug>/`; discovery at `.../.well-known/openid-configuration`. Scopes
  `openid email profile offline_access`; the profile scope carries `groups`. Grants: authorization code and refresh
  token only.
- `--group` limits the app to members of those groups (any of them); without it every signed-in user may use it.
  A group must exist before it is named (exit 1 otherwise).
- `--claim key=value` adds a claim to the ID token and userinfo (a scope mapping on scope `openid`,
  `flyp-client-<slug>-claims`).
- The client's description is kept in `/opt/flyp/secrets/authentik/clients/<slug>.json`. Running the script again
  keeps the secret, replaces name, redirects, launch address and type, and **adds** groups and claims to the kept
  ones (never drops them), so what `new-space-group` added survives an app's own run. `--claim` and `--add-group` on
  a client that does not exist yet are kept for when it is made. To drop a group or claim, `--remove` and make the
  client again.
- The generated blueprint is `/opt/flyp/secrets/authentik/blueprints/client-<slug>.yaml`, mounted read-only at
  `/blueprints/flyp-clients`; authentik also re-applies it on its own schedule.
- A client that calls authentik from inside the `flyp` network can use `https://auth.<domain>` (Traefik answers it
  inside the network; trust `/opt/flyp/test/base/ca/flyp-test-ca.crt`) or `http://flyp-authentik-server:9000`.

## Spaces: a group per space

```sh
sudo /opt/flyp/test/base/bin/new-space-group <space> [<username>]...
sudo /opt/flyp/test/base/bin/new-space-group --remove-member <space> <username>
```

- Makes the group `flyp-space-<space>` (prefix `FLYP_SPACE_GROUP_PREFIX`) with the attribute `flyp_space`, and adds
  the named people (existing user names; nobody is removed except with `--remove-member`).
- Gives the space's mail client `flyp-<space>-mail` the claim `flyp_space=<space>`, so a family space's mailbox
  (named after the space) accepts every owner's sign-in.
- Limits each existing client of the space (`flyp-<space>-mail`, `-files`, `-docs`, `-tasks`) to the group. The
  apps' own tool limits the clients it makes when its `FLYP_SPACE_GROUP_PREFIX` is set to the same prefix.
- Exit 1 for an unknown user name (the group and the other members are still made).

## People

```sh
sudo FLYP_TEST_DOMAIN=<domain> /opt/flyp/test/base/bin/new-person <username> "<Name>" [--group "<group>"]...
sudo FLYP_TEST_DOMAIN=<domain> /opt/flyp/test/base/bin/new-person --link <username>
```

Makes the person when missing (internal user, no password, in `Flyp family` and the listed groups) and writes a
one-time passkey link to `/opt/flyp/secrets/authentik/links/<username>` (root, mode 600; never printed), valid for
`FLYP_PASSKEY_LINK_HOURS`. Give it to the person through a private channel: anyone who has it can sign in once as
them until it is used or expires.

Other authentik objects (groups, policies, stages) belong in a blueprint file in this folder, through a pull request.

## Checking it

`sudo FLYP_TEST_DOMAIN=<domain> /opt/flyp/test/base/bin/check-sign-in` runs the sign-in rules end to end through
authentik's flow API: the backup door into Grafana, a family member offered only a passkey, an unknown name not told
apart, and an invitation up to the passkey registration. It creates throwaway users and an invitation and deletes
them. Registering and using a real passkey needs a browser and an authenticator and is checked by hand.

## Settings

| Setting | Default | Range | What it does |
|---|---|---|---|
| `FLYP_ADMIN_EMAIL` | `admin@<FLYP_TEST_DOMAIN>` | a mail address that is not a person's | The local administrator's address |
| `FLYP_SESSION_HOURS` | `12` | 1 to 720 | How long a sign-in lasts |
| `FLYP_AUTHENTIK_LOG_LEVEL` | `info` | `debug`, `info`, `warning`, `error` | authentik's log level |
| `FLYP_AUTHENTIK_SERVER_MEMORY` | `1g` | 768m to 2g | Memory limit of the server |
| `FLYP_AUTHENTIK_WORKER_MEMORY` | `1g` | 512m to 2g | Memory limit of the worker |
| `FLYP_AUTHENTIK_WORKER` | `flyp-authentik-worker` | a container name | Used by the scripts in `bin` |
| `FLYP_SPACE_GROUP_PREFIX` | `flyp-space-` | a-z, 0-9 and `-`, at most 30 | Name of a space's group: prefix + space |
| `FLYP_PASSKEY_LINK_HOURS` | `72` | 1 to 168 | How long a passkey link from `new-person` works |
| Password stage: failed attempts | `5` | 3 to 10 | In the blueprint; the flow is cancelled after that many wrong passwords |

Generated on the machine, never in the repository: `secret-key`, `admin-password` and the database password (in
`/opt/flyp/secrets/db/authentik`), joined into `authentik.env` (mode 600) by `deploy.sh`. Update checks, error
reporting and startup analytics are off.
