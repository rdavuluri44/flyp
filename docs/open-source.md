# Open-source projects

> Generated from `docs/open-source.json` by `tools/open_source.py render`; edit the JSON. Every project we
> use, borrow code from or evaluate, with its licence, where we use it and how we track it. Licences
> as read from each repository on the date of the entry; "to verify" where the repository states none.

## In use

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [actions/checkout](https://github.com/actions/checkout) | MIT | pull request checks, upstream watch | daily watch: `actions-checkout` | No advisories shown on 5 December 2026 |
| [actions/setup-python](https://github.com/actions/setup-python) | MIT | pull request checks, upstream watch | daily watch: `actions-setup-python` | No advisories shown on 5 December 2026 |
| [CPython](https://github.com/python/cpython) | PSF-2.0 | repository tools | daily watch: `cpython` | 3.14.10. CVE-2026-124249 (http.cookiejar), checked 5 December 2026: not affected, our tools keep no cookies. 3.15 not taken up yet |

## Code borrowed into this repository

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [ERPNext integrations (the maintainers' own)](https://github.com/rdavuluri44/erpnext_drive_integrations) | AGPL-3.0-or-later | tools, tests, branding | our own code, copied once |  |

## Being evaluated or chosen, not in the code yet

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [Forgejo](https://codeberg.org/forgejo/forgejo) | to verify | P4 | — | Recorded as the alternative for code hosting and checks; not examined |
| [Sure](https://github.com/we-promise/sure) | AGPL-3.0 | P6 finance | — | Chosen as Flyp's finance base, 18 December 2026; checked and tried with Indian statements on 16 December 2026 (2026.12.9). Credited and watched once it is built in |
| [Ghostfolio](https://github.com/ghostfolio/ghostfolio) | AGPL-3.0 | P6 finance | — | Alternative on record for investments, 18 December 2026 |
| [Firefly III](https://github.com/firefly-iii/firefly-iii) | AGPL-3.0 | P6 finance | — | Set aside 18 December 2026: fails the single sign-on and maintainer checks |
| [Actual](https://github.com/actualbudget/actual) | MIT | P6 finance | — | Set aside 18 December 2026: no HTTP API |
| [MDMesh](https://github.com/rdavuluri44/MDMesh) | Apache-2.0 | P10 device control | — | Planned 18 December 2026 for people who bring de-Googled phones; each person the admin of their own phones |
| [NanoMDM](https://github.com/micromdm/nanomdm) | Apache-2.0 | P10 device control | — | Set aside 18 December 2026: Apple device management not used; the app protects Flyp's data itself |
