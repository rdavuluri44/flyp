# Monitoring (`deployment/base/monitoring`)

Prometheus 3.17.0, Grafana 13.4.0, Loki 3.7.11, Alloy 1.23.0, node_exporter 1.13.1 and cAdvisor 0.61.1, on the `flyp`
network. Only Grafana is published, at `https://grafana.<FLYP_TEST_DOMAIN>`, with sign-in through authentik.
Adapted from the maintainers' other project (`integrations/monitoring/observability`, AGPL-3.0-or-later).
Guide: [operations-test-system](../../../docs/guides/operations-test-system.md).

## What is watched

| Source | How | Alerts (`prometheus/rules.yml`) |
|---|---|---|
| Every `flyp-*` container | `flyp-host-metrics host` (every minute) reads Docker: running, health, restarts | `ContainerDown` (2 min), `ContainerUnhealthy` (5 min), `ContainerRestarting` (more than 3 in 30 min) |
| Web addresses and mail | Alloy's blackbox probes (every 30 s) of the targets `flyp-host-metrics` writes to `FLYP_BASE_ROOT/data/uptime/targets.json` each minute: `auth`, `grafana`, the Flyp API inside (`flyp-api:8000/api/health`) and public (`app.<domain>/api/health`), Matrix (`matrix.<domain>/_matrix/client/versions`), MAS (`flyp-mas:8081/health`), ONLYOFFICE (`office.<domain>/healthcheck`), TCP 25 on `flyp-mail-front`, and per space `files-<space>.<domain>/status.php`, `tasks-<space>.<domain>/api/v1/info`, `mail-<space>.<domain>/healthz/live` | `ServiceDown` (2 min), `UptimeChecksMissing`, `ProbedCertificateExpiresSoon` (21 days) |
| Disks | node_exporter file systems (not ZFS, tmpfs or overlays) | `DiskSpaceOver80Percent` (10 min) |
| ZFS pools (`FLYP_ZFS_POOLS`) | `zpool list` and `zpool status` | `ZfsPoolNotOnline`, `ZfsPoolErrors` (read, write, checksum or data errors), `ZfsPoolOver80Percent` |
| SMART | `flyp-host-metrics smart` (every 30 minutes): `smartctl -H -A` per disk | `SmartWarning` (smartctl status bits 2 to 7: failing, attributes past threshold, error log, self-test errors), `SmartUnreadableSectors` (pending or offline-uncorrectable sectors above 0), `SmartReallocatedSectorsGrowing`, `SmartNotRead` |
| The SSD copy (`FLYP_COPY_UNIT`) | `systemctl show`: result and last successful finish | `SsdCopyFailed`, `SsdCopyNotRun` (no success for 26 hours) |
| The host checks themselves | their own timestamp | `HostMetricsStale` (5 min) |
| Scrape targets | Prometheus `up` | `ScrapeTargetDown` (3 min) |
| Proxy certificate | Traefik's certificate metric | `CertificateExpiresSoon` (21 days) |
| Memory | node_exporter | `HostMemoryLow` (below 10 percent for 10 min) |

The host facts are written by [`../bin/flyp-host-metrics`](../bin/flyp-host-metrics) (systemd timers
`flyp-host-metrics.timer` and `flyp-smart-metrics.timer`, installed by `deploy.sh monitoring`) into
`FLYP_BASE_ROOT/data/textfile`, which node_exporter reads. They do not depend on any container being up.

**Where alerts show:** Grafana, dashboard "Flyp test system" (firing alerts at the top) and Alerting, alert rules
(data source Prometheus). There is no alert inbox or mail yet, so nobody is told; see the guide.

**Logs:** Alloy sends every container's output and the host's systemd journal to Loki, so logs outlive a container
recreate. In Grafana, Explore, data source Loki: `{container="flyp-traefik"}` or `{unit="flyp-ssd-copy.service"}`.

## Adding an uptime check

A new space is picked up within a minute (its folder under `FLYP_SPACES_DIR`). A new shared service: add a line to
`uptime_targets` in `bin/flyp-host-metrics` through a pull request, or on one machine put `name|address|module`
entries in `FLYP_UPTIME_EXTRA` (module `http_2xx` or `tcp_connect`). Public `https://` addresses also check the
proxy and the certificate. The `ServiceDown` alert covers every target.

## Grafana sign-in

- Through authentik: the client `grafana` is made by `deploy.sh monitoring` with `new-oidc-client`, limited to the
  groups `FLYP_MONITORING_GROUP` and `authentik Admins`. Members of those groups get the Admin role; nobody else can
  reach Grafana. Grafana's own sign-up and organisation creation are off.
- The backup door: the local account `grafana-admin`, password generated into
  `/opt/flyp/secrets/base/grafana-admin-password` (root, mode 600).

## Settings

| Setting | Default | Range | What it does |
|---|---|---|---|
| `FLYP_METRICS_RETENTION` | `15d` | `7d` to `90d` | How long Prometheus keeps metrics |
| `FLYP_METRICS_RETENTION_SIZE` | `4GB` | `1GB` to `20GB` | Disk cap of the metrics |
| `FLYP_LOG_RETENTION` | `336h` | `168h` to `2160h` | How long Loki keeps logs (at least the 30 days the release rule asks for production; 14 days on test) |
| `FLYP_MONITORING_GROUP` | `Flyp admins` | an authentik group | Who may use Grafana, as Admin |
| `FLYP_GRAFANA_HIDE_LOGIN_FORM` | `false` | `true`, `false` | Hide the local password form; keep `false` while it is the backup door |
| `FLYP_ZFS_POOLS` | `copies` | space-separated pool names; empty turns the ZFS check off | Pools watched |
| `FLYP_COPY_UNIT` | `flyp-ssd-copy.service` | a systemd unit; empty turns the check off | The copy job watched |
| `FLYP_UPTIME_SPACES` | empty (every folder in `FLYP_SPACES_DIR`) | space-separated space names | Spaces whose apps are probed |
| `FLYP_SPACES_DIR` | `/opt/flyp/test/apps/spaces` | an absolute path | Where the spaces' folders are |
| `FLYP_UPTIME_EXTRA` | empty | space-separated `name\|address\|module` | More probes on this machine |
| `FLYP_SMART_DEVICES` | empty (every disk `smartctl --scan` finds) | space-separated device paths | Disks read for SMART |
| `FLYP_PROMETHEUS_MEMORY` | `512m` | 256m to 2g | Memory limit |
| `FLYP_GRAFANA_MEMORY` | `384m` | 256m to 1g | Memory limit |
| `FLYP_LOKI_MEMORY` | `512m` | 256m to 2g | Memory limit |
| `FLYP_ALLOY_MEMORY` | `256m` | 128m to 1g | Memory limit |
| `FLYP_NODE_EXPORTER_MEMORY` | `96m` | 64m to 256m | Memory limit |
| `FLYP_CADVISOR_MEMORY` | `256m` | 128m to 1g | Memory limit |

Alert thresholds (80 percent, 26 hours, 21 days, the waiting times) are in `prometheus/rules.yml`; change them there
through a pull request. `deploy.sh` checks the retention settings against their ranges.

## Not yet

Monitoring runs on the machine it watches; an outside check (a second machine or a hosted check that counts a missed
check-in as an alert) is still to come, as is delivery of alerts to the admin.
