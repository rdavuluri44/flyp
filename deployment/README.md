# Deployment

How Flyp's test system is laid out and started. Workflow, rules and setup checklist:
[docs/guides/operations-test-system.md](../docs/guides/operations-test-system.md).

## Layout on the test machine

Every part has one owner folder under `/opt/flyp/test`, and its secrets under `/opt/flyp/secrets/<part>` (root,
mode 700 folders and 600 files; never copied off the machine, never printed, never committed).

| Folder | Holds |
|---|---|
| `/opt/flyp/test/base/src` | The deployed copy of this repository (its commit in `/opt/flyp/test/base/REVISION`) |
| `/opt/flyp/test/base/flyp-test.env` | Machine settings, from [`test/flyp-test.env.example`](test/flyp-test.env.example) |
| `/opt/flyp/test/base/bin` | `new-database`, `new-oidc-client`, `new-space-group`, `new-person`, `make-ca`, `check-sign-in`, `flyp-host-metrics` |
| `/opt/flyp/test/base/ca/flyp-test-ca.crt` | The test certificate authority's public certificate (to trust on test devices) |
| `/opt/flyp/test/base/data` | Host metrics, proxy aliases, state |
| `/opt/flyp/test/web`, `/opt/flyp/test/apps` | The Flyp API and web client; the apps (their own READMEs) |
| `/opt/flyp/secrets/base`, `db`, `authentik` | CA key and wildcard certificate, database passwords, authentik secrets and client secrets |

Containers are named `flyp-*` and share the external Docker network `flyp`. Only Traefik publishes ports (80 and 443);
everything else is reached through it by name (`NAME.<FLYP_TEST_DOMAIN>`) or inside the network.

## The base stacks (`deployment/base`)

| Stack | Containers | README |
|---|---|---|
| `proxy` | `flyp-traefik` | [proxy](base/proxy/README.md) |
| `postgres` | `flyp-postgres` | [postgres](base/postgres/README.md) |
| `authentik` | `flyp-authentik-server`, `flyp-authentik-worker` | [authentik](base/authentik/README.md) |
| `monitoring` | `flyp-prometheus`, `flyp-grafana`, `flyp-loki`, `flyp-alloy`, `flyp-node-exporter`, `flyp-cadvisor` | [monitoring](base/monitoring/README.md) |

## Starting it

From a checkout of the branch or commit to deploy, copied to `/opt/flyp/test/base/src` with its commit id in
`/opt/flyp/test/base/src/REVISION`:

```sh
sudo /opt/flyp/test/base/src/deployment/base/deploy.sh            # all four stacks, in order
sudo /opt/flyp/test/base/src/deployment/base/deploy.sh monitoring # one stack
```

`deploy.sh` creates the folders and the `flyp` network, installs the scripts into `bin`, generates missing secrets,
then starts each stack and waits until its containers are healthy: proxy (and the certificates), PostgreSQL,
authentik (after `new-database authentik`), monitoring (after the Grafana sign-in client and the host-check timers).
It is safe to run again. A stack's containers are recreated only when a file of that stack (other than a README)
changed, so a documentation change does not restart the shared database.

Order for other parts: wait until `flyp-postgres` is healthy and `bin/new-database` exists before creating a
database; wait until `flyp-authentik-worker` is healthy before `bin/new-oidc-client`. After a new HTTPS name appears,
run `deploy.sh proxy` once so the name also works inside the network.
