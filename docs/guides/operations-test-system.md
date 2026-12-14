# The test system: proxy, database, sign-in and monitoring

## What it is for, and who uses it

The permanent test system on the test machine. Every change to Flyp is deployed here from its branch and checked
before it is merged (see [Release and promotion](operations-release-and-promotion.md)). The **operator** (the owner's
agent or a maintainer with access to the machine) deploys and checks it; **family members** sign in to the apps on
it; **admins** look after it. This guide covers the base every app builds on: the proxy and its certificates, the
shared database, sign-in and monitoring. Layout and commands: [deployment/README.md](../../deployment/README.md).

## Setting it up from scratch

1. A Linux machine with Docker Engine and Compose v2 or later, `openssl`, `jq`, `smartctl` and Python 3; its address
   reachable from the test devices. A wildcard DNS name for it (for example `<address-with-dashes>.sslip.io`).
2. Copy the repository to `/opt/flyp/test/base/src` (with its commit id in `REVISION`) and
   `deployment/test/flyp-test.env.example` to `/opt/flyp/test/base/flyp-test.env`; set `FLYP_TEST_DOMAIN`.
3. `sudo /opt/flyp/test/base/src/deployment/base/deploy.sh` and wait for "deployed".
4. Install `/opt/flyp/test/base/ca/flyp-test-ca.crt` as a trusted root on each test device.
5. Store the local administrators' passwords (`/opt/flyp/secrets/authentik/admin-password`,
   `/opt/flyp/secrets/base/grafana-admin-password`) in the owner's password manager, read on the machine.
6. `sudo FLYP_TEST_DOMAIN=<domain> /opt/flyp/test/base/bin/check-sign-in`: every line "ok".
7. Sign in to authentik as `akadmin`, create an invitation for the flow `flyp-enrolment`, open it on a phone or
   computer and register a passkey; sign out and in again with the passkey. Put the admins' accounts in `Flyp admins`.
8. Open Grafana, dashboard "Flyp test system": no unexpected firing alerts.
9. Alerts to the admin (needs chat from the apps part): put the admins in `FLYP_ALERT_GROUP` (default `Flyp admins`)
   or name them in `FLYP_ALERT_EXTRA_MEMBERS`, run `deploy.sh monitoring` and look for "alert relay: chat: token
   works". Each admin accepts the invitation to the room "Flyp alerts" in their chat app; the first daily summary
   arrives at `FLYP_ALERT_DIGEST_TIME`. Send a test alert (below) and see it arrive.

## The workflow

**Deploying a change.** The operator copies the branch's commit to the machine, runs `deploy.sh` (all stacks or the
changed one), waits for "deployed", runs `check-sign-in` when sign-in or Grafana changed, looks at the dashboard and
records the deployed commit and the results in the pull request.

**Adding an app** (any part):
1. Container named `flyp-<app>` on the `flyp` network, memory limit set, image pinned by digest.
2. A database: `sudo /opt/flyp/test/base/bin/new-database <app>`; read the password from `/opt/flyp/secrets/db/<app>`
   on the machine.
3. A web name: Traefik labels as in the [proxy README](../../deployment/base/proxy/README.md); then
   `deploy.sh proxy` so the name also works inside the network.
4. Sign-in: `sudo /opt/flyp/test/base/bin/new-oidc-client <app> "<Name>" <callback> [--group ...]`; the client
   secret is in `/opt/flyp/secrets/authentik/clients/<app>`; issuer `https://auth.<domain>/application/o/<app>/`.
   The app trusts `/opt/flyp/test/base/ca/flyp-test-ca.crt`.
5. Monitoring: every `flyp-*` container is watched for running, health and restarts without any step. A space's
   apps get uptime probes by themselves; a new shared service gets a line in `uptime_targets`
   (`deployment/base/bin/flyp-host-metrics`), see the [monitoring README](../../deployment/base/monitoring/README.md).

**A space is made** (the apps' `new-space`): `sudo /opt/flyp/test/base/bin/new-space-group <space> <owner>...`
first, so the group `flyp-space-<space>` exists with the owners; then the apps' tool makes the space's clients
limited to that group (its `FLYP_SPACE_GROUP_PREFIX=flyp-space-`). The space's mail client carries the claim
`flyp_space=<space>` (the apps' `FLYP_MAIL_CLAIM=flyp_space`), so every owner of a family space reaches its mailbox.
A new owner later: `new-space-group <space> <username>`; one leaving: `new-space-group --remove-member <space> <username>`.

**A family member joins.** An admin creates a single-use invitation (authentik admin, Directory, Invitations, flow
`flyp-enrolment`) and sends the link. The member chooses a user name, registers a passkey and is signed in. An admin
can also make the account directly: `new-person <username> "<Name>"` writes a one-time passkey link on the machine,
which the admin hands to the person privately; the person opens it, is signed in once and adds a passkey in their
settings. If they lose their only passkey, the admin runs `new-person --link <username>` and hands over the new link;
there is no password to reset. A self-service recovery (without an admin) is not built yet (P3).

**An alert fires.** It shows in Grafana (the dashboard's "Firing alerts" table and Alerting) and reaches the admins
in the chat room "Flyp alerts": a serious alert (severity `critical`: a site down, a failed copy, a failing disk or
ZFS fault, a certificate within a week of expiry, a container down) at once, with a second message when it
resolves; everything else in the daily summary. The admin reads the alert, follows the link to Grafana, reads the
log in Loki (Explore) and fixes the cause; the alert clears by itself and the room says "RESOLVED". The daily
summary lists what still fires and what fired and resolved in the last day; an empty one says "nothing to report".

**Chat is down.** Until internet mail exists, the fallback is Grafana's page: an admin who misses the daily summary,
or knows chat is down, looks at Grafana (Alerting, or the dashboard). The relay keeps every message and posts them
when chat is back, starting with "Chat (Synapse) was unreachable from ... to ...", so the outage itself is on record
in the room. If Grafana or the whole machine is down, nothing is posted at all: the missing daily summary is the
sign (an outside check is still to come).

**Changing who gets alerts.** Add or remove the person in the authentik group `FLYP_ALERT_GROUP` (or change
`FLYP_ALERT_EXTRA_MEMBERS`) and run `deploy.sh monitoring`; the relay invites new people and removes people no longer
listed. The account must exist in chat (the person signed in to chat once).

**Testing delivery.** In Grafana (Alerting, Contact points, `flyp-alert-relay`, Test) with a custom label
`severity=critical`, or on the machine through Grafana's API (`POST /apis/notifications.alerting.grafana.app/v1beta1/
namespaces/default/receivers/<name>/test` with an `alert` that has `severity: critical`): it arrives in the room
within seconds. The daily summary: `docker exec flyp-alert-relay python -I /app/relay.py digest --dry-run` prints it
without sending; `--send` queues it now.

**Exceptions.** The certificate nears expiry: run `deploy.sh proxy` (it reissues within 30 days of expiry). A disk
has SMART sector errors: plan its replacement; the ZFS mirror keeps the copy while the other disk is sound. The SSD
copy failed: read its journal in Loki (`{unit="flyp-ssd-copy.service"}`) and run it again.

## The rules (logic)

| Rule | Decided |
|---|---|
| One proxy (Traefik) on 80 and 443; HTTP redirects to HTTPS; apps are found through Docker labels on `flyp` | owner, 14 December 2026 (P3 brief); Traefik is the standard proxy in "Our open-source stack" |
| HTTPS on the test system comes from a local certificate authority made on the machine; its key never leaves it; it may only sign names under the test domain | owner, 14 December 2026 (P3 brief); name constraint added by the base helper so trusting it on a phone trusts nothing else |
| One shared PostgreSQL 18.7; one database and one login per app, password generated on the machine | owner, 14 December 2026 (P3 brief, tool check report) |
| Passkeys are the default sign-in; family members have no password | owner, 14 December 2026 (P3 brief) |
| One local administrator with a generated password is the backup door; it is the only account that signs in with a password | owner, working agreements ("Single sign-on by default"); P3 brief |
| The backup door is the account marked `flyp_backup_door`, not "any superuser with a password" | base helper, 14 December 2026: people can add a password in their own settings, and that must not turn an admin's passkey sign-in into a password sign-in (P3) |
| A space's apps are open only to its group `flyp-space-<space>` (its owners); the mail client carries `flyp_space` | owner's main session, 14 December 2026, from the apps part (P3) |
| An admin can hand out a one-time passkey link (new person or lost passkey) instead of an invitation | base helper, 14 December 2026: test people demo1 and demo2 had to exist before anyone registered a passkey (P3) |
| Family members join by single-use invitation and register a passkey; no self sign-up | base helper, 14 December 2026: the passkey needs an account first, and an open sign-up page would let anyone in (P3) |
| OpenID clients allow only the authorization code and refresh grants | base helper, 14 December 2026: authentik 2026.11 requires the list; nothing on the test system needs more (P3) |
| Containers, disks over 80 percent, the ZFS pool, SMART and the SSD copy (26 hours) raise alerts; alerts show in Grafana | owner, 14 December 2026 (P3 brief); SMART sector counts added because the health verdict alone stays "PASSED" on a disk with unreadable sectors |
| ~~Alert delivery to the admin (inbox, mail) is still to come (P3)~~ Replaced 14 December 2026 by the two rules below | owner, 14 December 2026 (P3 brief) |
| Until there is internet mail, alerts go to the unencrypted chat room "Flyp alerts" on Flyp's own Synapse, posted by the account `flyp-alerts` (made with MAS's `mas-cli`); the room's people are the alert group's members (a setting, the admin role), on the test system `demo1` | owner's main session, 14 December 2026 (P3) |
| Serious alerts (severity `critical`) at once and on resolution; the rest in one daily summary, sent even when empty; while chat is down the fallback is Grafana's page, and the outage is reported in the room once chat is back; alert texts carry no secrets | owner, working agreements ("Alerts reach the right person"); owner's main session, 14 December 2026 (P3) |
| Grafana's alerting delivers, with the rules imported from the one Prometheus rule file; a relay of our own posts to chat (daily summary, outbox while chat is down, room members) | base helper, 14 December 2026: no maintained relay does the summary and the outbox (see the decision log) (P3) |
| Certificate within 7 days of expiry is `critical` (21 days stays a `warning`, in the summary) | base helper, 14 December 2026: "a certificate close to expiry" goes out at once, 21 days ahead would ring for three weeks (P3) |
| Uptime checks for authentik, Grafana, the Flyp API (inside and public), Matrix, MAS, ONLYOFFICE, the mail front (TCP 25) and each space's files, tasks and mail | owner's main session, 14 December 2026 (P3) |
| Traefik answers every HTTPS name inside the `flyp` network (aliases) | base helper, 14 December 2026: the host firewall drops container traffic to the machine's own address, and changing the firewall is the owner's decision (P3) |
| Secrets are generated on the machine, root-only, never printed or committed; containers get them through env files read by Compose | owner, working agreements; P3 brief |

## In the code

- `deployment/base/deploy.sh`: order, folders, secrets, health waits, range checks (`FLYP_SESSION_HOURS`,
  `FLYP_POSTGRES_MAX_CONNECTIONS`, the retention settings; exit 2 with "is outside" when out of range), proxy aliases.
- `deployment/base/bin/make-ca`: the authority and wildcard (exit 2 for a setting out of range).
- `deployment/base/bin/new-database`: exit 2 for a bad or reserved name, 1 when PostgreSQL is not healthy.
- `deployment/base/bin/new-oidc-client`: exit 2 for a bad slug, quotes in a value or a redirect that is not a URL;
  1 when authentik refuses the blueprint.
- `deployment/base/authentik/blueprints/flyp-sign-in.yaml`: groups, the backup-door policy, the sign-in and
  enrolment flows, the default brand.
- `deployment/base/bin/check-sign-in`: the end-to-end check of the sign-in rules.
- `deployment/base/bin/new-space-group` (exit 2 bad space or user name, 1 unknown user or authentik refused) and
  `deployment/base/bin/new-person` (exit 2 bad arguments or `FLYP_PASSKEY_LINK_HOURS` outside 1 to 168, 1 no such
  user or group); `new-oidc-client` also exits 1 when a named group does not exist.
- `deployment/base/monitoring/`: scrape targets and alert rules (`prometheus/`), uptime probes and logs (`alloy/`),
  Grafana sign-in and dashboard; `deployment/base/bin/flyp-host-metrics` with its systemd timers.
- Alert delivery: `deployment/base/monitoring/grafana/provisioning/alerting/flyp-alerts.yml` (contact point and
  policy), `deployment/base/bin/flyp-alert-rules` (rules into Grafana; exit 1 when Grafana refuses a group),
  `deployment/base/bin/flyp-alert-account` (account and token; exit 1 MAS refused, 2 bad setting, 0 with a note when
  chat is not deployed), `deployment/base/monitoring/alert-relay/relay.py` (webhook 401 without the token, 400 for
  a body that is not JSON; `check` exits 0 token works, 1 chat down, 3 token refused; stops at start for a setting
  out of range); tests in `tests/test_alert_relay.py`. Settings with defaults and ranges: the monitoring README,
  "Settings".
- Settings with defaults and ranges: the READMEs of [proxy](../../deployment/base/proxy/README.md),
  [postgres](../../deployment/base/postgres/README.md), [authentik](../../deployment/base/authentik/README.md) and
  [monitoring](../../deployment/base/monitoring/README.md).

## Known limits

- Monitoring runs on the machine it watches; an outside check that counts a missed check-in is still to come (P3).
- Alerts reach the admin only in chat; mail (at once for serious alerts, and when chat is down) waits for internet
  mail, and the alert inbox on the admin's dashboard in the Flyp app is still to come (P3).
- No database dump of the test database; the machine's nightly disk copy holds it (P3).
- A real passkey registration and sign-in are checked by hand with a browser; `check-sign-in` stops at the passkey
  step.

## SOPs and related guides

[Release and promotion](operations-release-and-promotion.md), [Open source and upstream
watch](operations-open-source.md).
