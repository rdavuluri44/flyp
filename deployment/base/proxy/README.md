# Proxy and test certificates (`deployment/base/proxy`)

Traefik is the one reverse proxy of the test system, on ports 80 and 443. HTTP is redirected to HTTPS. Services are
found through Docker labels on the `flyp` network. Certificates come from a small certificate authority created on
the test machine by [`../bin/make-ca`](../bin/make-ca). Guide: [operations-test-system](../../../docs/guides/operations-test-system.md).

## Attaching a service

Put the container on the external network `flyp` and add these labels (replace `NAME` and the port):

```yaml
labels:
  traefik.enable: "true"
  traefik.http.routers.NAME.rule: Host(`NAME.${FLYP_TEST_DOMAIN}`)
  traefik.http.services.NAME.loadbalancer.server.port: "8080"
networks: [flyp]   # with: networks: {flyp: {external: true}}
```

Routers go to the HTTPS entry point and use the wildcard certificate by default; no `entrypoints` or `tls` label is
needed. Use one-level names (`NAME.<domain>`): the wildcard does not cover `a.b.<domain>`. After adding a new name,
run `deploy.sh proxy` once so containers on the `flyp` network can reach that name too (see "Names inside the
network").

## Names inside the network

Containers cannot reach the machine's own address on port 443: the host firewall drops it. A service that calls
another by its public name (OpenID discovery at `https://auth.<domain>`, for example) would time out. `deploy.sh proxy`
therefore gives Traefik every HTTPS name as an alias on the `flyp` network: the names in the Traefik labels of running
containers, plus `auth`, `grafana`, `app` and `FLYP_PROXY_NAMES`. The list is written to
`FLYP_BASE_ROOT/data/proxy-aliases.yml`. Services that call a public name must trust the test authority: mount
`/opt/flyp/test/base/ca/flyp-test-ca.crt` and point the app's CA setting at it.

## Certificates

- The authority's public certificate: `FLYP_BASE_ROOT/ca/flyp-test-ca.crt`. Install it as a trusted root on test
  devices (browsers and phones) to use passkeys. It carries a name constraint: it can only vouch for names under
  `FLYP_TEST_DOMAIN`, so trusting it trusts nothing else.
- Its private key: `FLYP_SECRETS/base/ca/flyp-test-ca.key` (root, mode 600). It never leaves the machine.
- The wildcard certificate `*.FLYP_TEST_DOMAIN` (and the bare domain), in `FLYP_SECRETS/base/tls/`, is reissued by
  `make-ca` (run by `deploy.sh proxy`) when it has fewer than `FLYP_CERT_RENEW_DAYS` left. An alert fires 21 days
  before it expires.

## Settings

| Setting | Default | Range | What it does |
|---|---|---|---|
| `FLYP_TEST_DOMAIN` | none (required) | a DNS name that resolves to the machine | Every service is `NAME.<domain>` |
| `FLYP_HTTP_PORT` | `80` | 1 to 65535 | Host port of the HTTP entry point (redirects only) |
| `FLYP_HTTPS_PORT` | `443` | 1 to 65535 | Host port of the HTTPS entry point |
| `FLYP_TRAEFIK_MEMORY` | `128m` | 64m to 512m | Memory limit |
| `FLYP_TRAEFIK_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARN`, `ERROR` | Traefik's log level |
| `FLYP_TRAEFIK_ACCESS_LOG` | `false` | `true`, `false` | Access log in the container output (and so in Loki) |
| `FLYP_TRAEFIK_CONSTRAINT` | empty | a Traefik constraint expression | Limits which labelled containers are published |
| `FLYP_PROXY_NAMES` | empty | space-separated first labels | Extra names Traefik answers inside the network |
| `FLYP_CA_DAYS` | `3650` | 365 to 7300 | Lifetime of a new authority |
| `FLYP_CERT_DAYS` | `365` | 30 to 397 | Lifetime of the wildcard certificate (browsers refuse more than 398) |
| `FLYP_CERT_RENEW_DAYS` | `30` | 7 to 90 | Reissue the wildcard when fewer days are left |

`make-ca` refuses values outside their range. The dashboard and API of Traefik are off; Prometheus reads its metrics
on the internal entry point `:8082`.

## Security notes

Traefik reads the Docker socket (read-only mount) to find labels. A socket proxy that allows only reads would narrow
that; it is not used on the test system. TLS 1.2 is the minimum.
