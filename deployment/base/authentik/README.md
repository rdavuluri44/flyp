# Sign-in: authentik (`deployment/base/authentik`)

authentik 2026.11.0 (server and worker) at `https://auth.<FLYP_TEST_DOMAIN>`, with its own database `authentik` on
`flyp-postgres` (made by `new-database`). No Redis: authentik keeps cache, tasks and sessions in PostgreSQL since
2025.10. Guide: [operations-test-system](../../../docs/guides/operations-test-system.md).

## How people sign in (blueprint `blueprints/flyp-sign-in.yaml`)

- **Passkey by default.** The sign-in flow `flyp-authentication` (the default brand's sign-in) asks for the user name
  or mail address, or offers a passkey straight away, then requires a passkey (WebAuthn, user verification
  required). Family members have no password, so they are never asked for one.
- **The backup door.** A superuser that still has a usable password signs in with that password instead. On a fresh
  system that is only `akadmin`, the local administrator created at first start, whose password is generated into
  `/opt/flyp/secrets/authentik/admin-password` (root, mode 600) and never printed. It is for when passkeys or a
  device are lost; keep it in the owner's password manager.
- **Joining.** A family member joins through a single-use invitation for the flow `flyp-enrolment`: user name, name,
  optional mail address, then a passkey is registered and they are signed in. They land in the group `Flyp family`.
  No password is ever set.
- **Groups.** `Flyp family` (members) and `Flyp admins` (superusers; admin rights in authentik and Admin in Grafana).
  An admin who joined by invitation still signs in with a passkey: they have no password.

## Clients for apps (OpenID Connect)

```sh
sudo /opt/flyp/test/base/bin/new-oidc-client <slug> "<App name>" https://<app>.<domain>/<callback> \
     [--redirect <another uri>]... [--group "<authentik group>"]... [--launch https://<app>.<domain>/] [--public]
sudo /opt/flyp/test/base/bin/new-oidc-client --remove <slug>
```

- Client id = `<slug>`. A confidential client's secret is generated once into
  `/opt/flyp/secrets/authentik/clients/<slug>` (root, mode 600, no newline) and never printed.
- Issuer `https://auth.<domain>/application/o/<slug>/`; discovery at `.../.well-known/openid-configuration`. Scopes
  `openid email profile offline_access`; the profile scope carries `groups`. Grants: authorization code and refresh
  token only.
- `--group` limits the app to members of those groups (any of them); without it every signed-in user may use it.
- The generated blueprint is `/opt/flyp/secrets/authentik/blueprints/client-<slug>.yaml`, mounted read-only at
  `/blueprints/flyp-clients`; authentik also re-applies it on its own schedule. Running the script again keeps the
  secret and updates the rest.
- A client that calls authentik from inside the `flyp` network can use `https://auth.<domain>` (Traefik answers it
  inside the network; trust `/opt/flyp/test/base/ca/flyp-test-ca.crt`) or `http://flyp-authentik-server:9000`.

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
| `FLYP_AUTHENTIK_WORKER` | `flyp-authentik-worker` | a container name | Used by `new-oidc-client` and `check-sign-in` |
| Password stage: failed attempts | `5` | 3 to 10 | In the blueprint; the flow is cancelled after that many wrong passwords |

Generated on the machine, never in the repository: `secret-key`, `admin-password` and the database password (in
`/opt/flyp/secrets/db/authentik`), joined into `authentik.env` (mode 600) by `deploy.sh`. Update checks, error
reporting and startup analytics are off.
