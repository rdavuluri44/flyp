# Open-source projects

> Generated from `docs/open-source.json` by `tools/open_source.py render`; edit the JSON. Every project we
> use, borrow code from or evaluate, with its licence, where we use it and how we track it. Licences
> as read from each repository on the date of the entry; "to verify" where the repository states none.

## In use

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [actions/checkout](https://github.com/actions/checkout) | MIT | pull request checks, upstream watch | daily watch: `actions-checkout` | No advisories shown on 5 December 2026 |
| [actions/setup-python](https://github.com/actions/setup-python) | MIT | pull request checks, upstream watch | daily watch: `actions-setup-python` | No advisories shown on 5 December 2026 |
| [CPython](https://github.com/python/cpython) | PSF-2.0 | repository tools, test system: the alert relay, on the official python:3.14.10-slim-trixie image (P3) | daily watch: `cpython` | 3.14.10. CVE-2026-124249 (http.cookiejar), checked 5 December 2026 and again 14 December 2026 for the alert relay: not affected, our tools and the relay keep no cookies. 3.15 not taken up yet |
| [Traefik](https://github.com/traefik/traefik) | MIT | test system: reverse proxy (P3) | daily watch: `traefik` | 3.8.2. Advisories checked 14 December 2026: none open at 3.8.2 (the December fixes shipped in 3.8.1) |
| [PostgreSQL](https://github.com/postgres/postgres) | PostgreSQL | test system: shared database (P3) | publishes no GitHub releases or advisories; checked on postgresql.org/support/security at each update | 18.7, official Docker image. Advisories checked 14 December 2026 (tool check report): none open at 18.7 |
| [authentik](https://github.com/goauthentik/authentik) | MIT (core; authentik/enterprise under its own licence, not used) | test system: sign-in (P3) | daily watch: `authentik` | 2026.11.0. Advisories checked 14 December 2026: none open at 2026.11.0 (the November critical fixes are included) |
| [Prometheus](https://github.com/prometheus/prometheus) | Apache-2.0 | test system: monitoring (P3) | daily watch: `prometheus` | 3.17.0. Advisories checked 14 December 2026: none open |
| [Grafana](https://github.com/grafana/grafana) | AGPL-3.0 | test system: monitoring dashboards (P3) | daily watch: `grafana` | 13.4.0 (OSS). Advisories checked 14 December 2026: none open; the CVEs that affected 13.3.2 are fixed in 13.3.3 and 13.4.0 |
| [Grafana Loki](https://github.com/grafana/loki) | AGPL-3.0 | test system: logs (P3) | daily watch: `loki` | 3.7.11. Advisories checked 14 December 2026: none published |
| [Grafana Alloy](https://github.com/grafana/alloy) | Apache-2.0 | test system: log collection and uptime probes (P3) | daily watch: `alloy` | 1.23.0, with its built-in blackbox exporter for uptime and certificate checks. Advisories checked 14 December 2026: none published |
| [node_exporter](https://github.com/prometheus/node_exporter) | Apache-2.0 | test system: host metrics (P3) | daily watch: `node-exporter` | 1.13.1. Advisories checked 14 December 2026: none published |
| [cAdvisor](https://github.com/google/cadvisor) | Apache-2.0 | test system: container metrics (P3) | daily watch: `cadvisor` | 0.61.1. Advisories checked 14 December 2026: none published |

## Code borrowed into this repository

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [ERPNext integrations (the maintainers' own)](https://github.com/rdavuluri44/erpnext_drive_integrations) | AGPL-3.0-or-later | tools, tests, branding | our own code, copied once |  |
| [ERPNext integrations monitoring and identity (the maintainers' own)](https://github.com/rdavuluri44/erpnext_drive_integrations) | AGPL-3.0-or-later | deployment/base/monitoring | our own code, adapted once (Loki and Prometheus configuration, Grafana provisioning) |  |

## Being evaluated or chosen, not in the code yet

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [Forgejo](https://codeberg.org/forgejo/forgejo) | to verify | P4 | — | Recorded as the alternative for code hosting and checks; not examined |
