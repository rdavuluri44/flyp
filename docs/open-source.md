# Open-source projects

> Generated from `docs/open-source.json` by `tools/open_source.py render`; edit the JSON. Every project we
> use, borrow code from or evaluate, with its licence, where we use it and how we track it. Licences
> as read from each repository on the date of the entry; "to verify" where the repository states none.

## In use

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [actions/checkout](https://github.com/actions/checkout) | MIT | pull request checks, upstream watch | daily watch: `actions-checkout` | No advisories shown on 5 December 2026 |
| [actions/setup-python](https://github.com/actions/setup-python) | MIT | pull request checks, upstream watch | daily watch: `actions-setup-python` | No advisories shown on 5 December 2026 |
| [CPython](https://github.com/python/cpython) | PSF-2.0 | repository tools | daily watch: `cpython` | 3.14.11 (released 8 December 2026, a patch release with security fixes; taken up 14 December 2026, OSV shows nothing open for it). CVE-2026-124249 (http.cookiejar), checked 5 December 2026: not affected, our tools keep no cookies. 3.15 not taken up yet (3.15.3 reviewed 14 December 2026) |

## Code borrowed into this repository

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [ERPNext integrations (the maintainers' own)](https://github.com/rdavuluri44/erpnext_drive_integrations) | AGPL-3.0-or-later | tools, tests, branding | our own code, copied once |  |

## Being evaluated or chosen, not in the code yet

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [Forgejo](https://codeberg.org/forgejo/forgejo) | to verify | P4 | — | Recorded as the alternative for code hosting and checks; not examined |
