# Monitoring (`deployment/base/monitoring`)

Prometheus 3.17.0, Grafana 13.4.0, Loki 3.7.11, Alloy 1.23.0, node_exporter 1.13.1, cAdvisor 0.61.1 and our alert
relay (on the official Python 3.14.10 image), on the `flyp` network. Only Grafana is published, at `https://grafana.<FLYP_TEST_DOMAIN>`, with sign-in through authentik.
Adapted from the maintainers' other project (`integrations/monitoring/observability`, AGPL-3.0-or-later).
Guide: [operations-test-system](../../../docs/guides/operations-test-system.md).

## What is watched

| Source | How | Alerts (`prometheus/rules.yml`) |
|---|---|---|
| Every `flyp-*` container | `flyp-host-metrics host` (every minute) reads Docker: running, health, restarts | `ContainerDown` (2 min), `ContainerUnhealthy` (5 min), `ContainerRestarting` (more than 3 in 30 min) |
| Web addresses and mail | Alloy's blackbox probes (every 30 s) of the targets `flyp-host-metrics` writes to `FLYP_BASE_ROOT/data/uptime/targets.json` each minute: `auth`, `grafana`, the Flyp API inside (`flyp-api:8000/api/health`) and public (`app.<domain>/api/health`), Matrix (`matrix.<domain>/_matrix/client/versions`), MAS (`flyp-mas:8081/health`), ONLYOFFICE (`office.<domain>/healthcheck`), TCP 25 on `flyp-mail-front`, and per space `files-<space>.<domain>/status.php`, `tasks-<space>.<domain>/api/v1/info`, `mail-<space>.<domain>/healthz/live` | `ServiceDown` (2 min), `UptimeChecksMissing`, `ProbedCertificateExpiresSoon` (21 days), `ProbedCertificateExpiresWithinAWeek` (7 days) |
| Disks | node_exporter file systems (not ZFS, tmpfs or overlays) | `DiskSpaceOver80Percent` (10 min) |
| ZFS pools (`FLYP_ZFS_POOLS`) | `zpool list` and `zpool status` | `ZfsPoolNotOnline`, `ZfsPoolErrors` (read, write, checksum or data errors), `ZfsPoolOver80Percent` |
| SMART | `flyp-host-metrics smart` (every 30 minutes): `smartctl -H -A` per disk | `SmartWarning` (smartctl status bits 2 to 7: failing, attributes past threshold, error log, self-test errors), `SmartUnreadableSectors` (pending or offline-uncorrectable sectors above 0), `SmartReallocatedSectorsGrowing`, `SmartNotRead` |
| The SSD copy (`FLYP_COPY_UNIT`) | `systemctl show`: result and last successful finish | `SsdCopyFailed`, `SsdCopyNotRun` (no success for 26 hours) |
| The host checks themselves | their own timestamp | `HostMetricsStale` (5 min) |
| Scrape targets | Prometheus `up` | `ScrapeTargetDown` (3 min) |
| Proxy certificate | Traefik's certificate metric | `CertificateExpiresSoon` (21 days), `CertificateExpiresWithinAWeek` (7 days) |
| Memory | node_exporter | `HostMemoryLow` (below 10 percent for 10 min) |
| Alert delivery itself | the relay's `/metrics` | `AlertsNotDelivered` (a message waited 30 min), `AlertRoomNotReady` (15 min), `DailySummaryMissing` (26 hours) |

The host facts are written by [`../bin/flyp-host-metrics`](../bin/flyp-host-metrics) (systemd timers
`flyp-host-metrics.timer` and `flyp-smart-metrics.timer`, installed by `deploy.sh monitoring`) into
`FLYP_BASE_ROOT/data/textfile`, which node_exporter reads. They do not depend on any container being up.

**Where alerts show:** Grafana, dashboard "Flyp test system" (firing alerts at the top) and Alerting, alert rules
(folder "Flyp test system"), and the chat room "Flyp alerts" (below).

## Alert delivery (the "Flyp alerts" chat room)

There is no internet mail yet, so alerts go to an unencrypted room on Flyp's own Synapse:

```
prometheus/rules.yml --(bin/flyp-alert-rules, at deploy)--> Grafana alerting --webhook--> flyp-alert-relay --> room
```

- **One rule file.** Prometheus evaluates `prometheus/rules.yml` for its own page and the dashboard. `deploy.sh
  monitoring` gives the same groups to Grafana through its Prometheus conversion API (`bin/flyp-alert-rules`, folder
  "Flyp test system"); the imported rules cannot be edited in Grafana. Change the file through a pull request.
- **Grafana** (`grafana/provisioning/alerting/flyp-alerts.yml`) sends every alert, firing and resolved, to one
  contact point: a webhook to `http://flyp-alert-relay:9095/grafana` with a bearer token
  (`/opt/flyp/secrets/base/alerts/webhook-token`, given to Grafana as `FLYP_ALERT_RELAY_TOKEN` in `grafana.env`).
  Each alert on its own; Grafana re-sends a firing alert every hour and the relay decides what to post.
- **The relay** (`alert-relay/relay.py`, our own, standard library only, 64 MB): severity in
  `FLYP_ALERT_NOW_SEVERITIES` (default `critical`: a site down, a failed copy, a disk failing or a ZFS fault, a
  certificate within 7 days of expiry, a container down) is posted at once, again when it resolves, and again after
  `FLYP_ALERT_STILL_FIRING_HOURS` while it keeps firing. Everything else (and the critical ones too, for the record)
  goes into the daily summary at `FLYP_ALERT_DIGEST_TIME`: what is still firing and what fired and resolved in the
  last 24 hours. An empty summary is sent too ("nothing to report"), so a missing summary shows that delivery broke.
  An alert Grafana has not re-sent for 3 hours (a test alert, a lost resolution) counts as over ("no longer
  reported by Grafana").
- **Nothing is lost while chat is down.** Every message waits in the relay's outbox (volume `flyp-alert-relay-data`)
  until Synapse takes it. The relay checks Synapse every 15 seconds; when chat was unreachable for at least
  `FLYP_ALERT_CHAT_OUTAGE_MINUTES`, its first message after recovery says so ("Chat (Synapse) was unreachable from
  ... to ..."), followed by what waited. `ServiceDown` for `matrix` arrives the same way, with its resolution.
  While chat is down the place to look is Grafana (Alerting); see the guide.
- **No secrets in alert texts.** Only the alert's name, severity and summary are posted, with a link to Grafana's
  alert list; the relay hides anything that looks like a password, token or credentials in a URL, and cuts a text at
  600 characters.
- **The account and the room.** `bin/flyp-alert-account` makes the chat account `flyp-alerts` with the Matrix
  Authentication Service's admin tool (`mas-cli manage register-user`: no password, no sign-in through authentik, not
  a chat administrator) and issues its token (`mas-cli manage issue-compatibility-token`, device `FLYPALERTS`) into
  `/opt/flyp/secrets/base/alerts/matrix-token` (root, mode 600; never printed). The relay makes the room
  `#flyp-alerts:matrix.<domain>` ("Flyp alerts", private, unencrypted, so it can post without a device key) and
  keeps its members equal to `FLYP_ALERT_MEMBERS`: missing people are invited, others are removed, every hour and at
  start. `deploy.sh` sets `FLYP_ALERT_MEMBERS` to the active members of the authentik group `FLYP_ALERT_GROUP` plus
  `FLYP_ALERT_EXTRA_MEMBERS`; after changing the group, run `deploy.sh monitoring`.
- **When chat is not deployed** (the base alone), `flyp-alert-account` skips with a note and the relay keeps the
  messages until chat exists. A token chat refuses (its database was reset) is renewed once by `deploy.sh`.
- **Commands** (on the machine): `docker exec flyp-alert-relay python -I /app/relay.py check` (does the token work),
  `... relay.py digest --dry-run` (print the summary as it would be sent now), `... relay.py digest --send` (queue it
  now). A test alert through Grafana: the contact point's "Test" button in Grafana (Alerting, Contact points), or its
  API, see the guide.
- **Metrics** (`job="alert-relay"`): `flyp_alert_relay_chat_up`, `_token_ok`, `_room_ready`, `_outbox`,
  `_oldest_queued_seconds`, `_last_delivery_timestamp_seconds`, `_last_digest_timestamp_seconds`, `_webhooks_total`,
  `_webhooks_refused_total`, `_delivery_errors_total`.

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
| `FLYP_ALERT_RELAY_MEMORY` | `64m` | 32m to 256m | Memory limit of the alert relay |
| `FLYP_ALERT_GROUP` | `FLYP_MONITORING_GROUP` (`Flyp admins`) | an authentik group | Whose people are in the "Flyp alerts" room (the admin role) |
| `FLYP_ALERT_EXTRA_MEMBERS` | empty | space-separated chat user names | More people in the room (the test system: `demo1`) |
| `FLYP_ALERT_ACCOUNT` | `flyp-alerts` | a chat user name, `a-z 0-9 . _ -`, up to 32 | The account that posts |
| `FLYP_ALERT_NOW_SEVERITIES` | `critical` | space-separated severities of `rules.yml` (`critical`, `warning`) | Posted at once; the rest wait for the daily summary |
| `FLYP_ALERT_DIGEST_TIME` | `08:00` | `00:00` to `23:59` | When the daily summary is posted |
| `FLYP_ALERT_TIMEZONE` | `UTC` | a time zone name (`/usr/share/zoneinfo`) | Time zone of the summary time and of the times in messages |
| `FLYP_ALERT_DIGEST_EMPTY` | `true` | `true`, `false` | Post the summary also when there is nothing to report |
| `FLYP_ALERT_CHAT_OUTAGE_MINUTES` | `2` | 1 to 60 | A chat outage at least this long is reported when chat is back |
| `FLYP_ALERT_STILL_FIRING_HOURS` | `12` | 1 to 168 | A serious alert still firing is posted again after this long |
| `FLYP_ALERT_MATRIX_URL` | `http://flyp-synapse:8008` | an `http(s)://` address on the `flyp` network | Where the relay reaches Synapse |
| `FLYP_ALERT_FOLDER` | `Flyp test system` | a Grafana folder title | Where Grafana keeps the imported rules |

Alert thresholds (80 percent, 26 hours, 21 and 7 days, the waiting times) and severities are in
`prometheus/rules.yml`; change them there through a pull request. `deploy.sh` checks the retention settings, the
outage and still-firing settings, the summary time and the time zone against their ranges (exit 2, "is outside" or
"is not"); the relay checks its own settings again at start and stops with a message when one is out of range.

## Not yet

- Monitoring runs on the machine it watches; an outside check (a second machine or a hosted check that counts a missed
  check-in as an alert) is still to come. If the machine or Grafana is down, nothing is posted; the missing daily
  summary is then the only sign in the room.
- Mail to the admin (at once for serious alerts, and when chat is down) comes with internet mail; until then the
  fallback is Grafana's page. The alert inbox on the admin's dashboard in the Flyp app is still to come.
- Grafana logs "Error in expanding template" for the certificate rules while they are not firing (no value for
  `humanize`); the texts of firing alerts are complete.
