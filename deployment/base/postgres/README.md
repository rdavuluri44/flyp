# Shared PostgreSQL (`deployment/base/postgres`)

One PostgreSQL 18.7 server, `flyp-postgres`, for every app of the test system. It is reachable only on the Docker
network `flyp` (port 5432), never published on the host. Data lives in the named volume `flyp-postgres-data`, with
page checksums on. Guide: [operations-test-system](../../../docs/guides/operations-test-system.md).

## A database for an app

```sh
sudo /opt/flyp/test/base/bin/new-database <name>
```

- `<name>`: lower-case letters, digits and `_`, starting with a letter, at most 48 characters.
- Creates the login `<name>` and the database `<name>` owned by it, and takes the database's rights away from other
  logins. Connect to `flyp-postgres:5432`, database `<name>`, user `<name>`.
- The password is generated once into `/opt/flyp/secrets/db/<name>` (root, mode 600; the password alone, hex, no
  newline) and never printed. Read it on the machine when starting the app, for example into an env file (mode 600)
  or a Docker secret.
- Running it again changes nothing, except that the login's password is set back to the file's.
- Refusals: exit 2 for a bad or reserved name (`postgres`, `template0`, `template1`); exit 1 when `flyp-postgres` is
  not healthy within two minutes.

## Settings

| Setting | Default | Range | What it does |
|---|---|---|---|
| `FLYP_POSTGRES_MEMORY` | `1g` | 512m to 4g | Memory limit of the container |
| `FLYP_POSTGRES_MAX_CONNECTIONS` | `200` | 50 to 500 | `max_connections` |
| `FLYP_POSTGRES_SHARED_BUFFERS` | `256MB` | 128MB to a quarter of the memory limit | `shared_buffers` |
| `FLYP_POSTGRES_CONTAINER` | `flyp-postgres` | a container name | Used by `new-database` |
| `FLYP_SECRETS` | `/opt/flyp/secrets` | a root-only folder | Where passwords are kept |

The superuser `postgres` has a generated password in `/opt/flyp/secrets/db/postgres`; apps never use it.
`new-database` connects inside the container over the local socket.

## Not yet

No exporter: Prometheus sees the container (cAdvisor) and its health, not PostgreSQL's own statistics. No database dump is
taken; only the machine's nightly copy of its system disk (not checked for database consistency) holds the volume.
