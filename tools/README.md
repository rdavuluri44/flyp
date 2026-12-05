# Tools

## Purpose

The offline checks every push and pull request runs (`.github/workflows/check.yml`), and the daily upstream watch
(`.github/workflows/upstream-watch.yml`), which reads public sources.

## Contents

| File | What it checks |
|---|---|
| `check_client_identity.py` | no client identifier in files, file names, pull request text or commit messages |
| `check_decisions_documented.py` | every decision entry names its guide or SOP; behaviour changes update one |
| `check_repository.py` | syntax of Python and JSON files, imports of our own modules, private keys and tokens |
| `check_foreign_commits.py` | another author's commits only with a maintainer's acceptance |
| `open_source.py` | the credits agree with the open-source list and the upstream watch |
| `upstream_watch.py` | daily: new releases, advisories and licence changes of what we pin |
| `run_unit_tests.py` | every `tests/test_*.py`, each in its own process |

## Requirements

Python 3 and Git. No other packages.

## Reuse

The scripts stand alone. Replace `.client-identity-fingerprints`, `.github/maintainers.txt` and
`.github/our-authors.txt` with your own.

## Configuration

`BEHAVIOUR_PREFIXES` in `check_decisions_documented.py` names the folders whose changes alter behaviour:
`modules/`, `integrations/` and `deployment/`. The watched versions are in `deployment/upstream-watch.json`.

## Tests

`python tools/run_unit_tests.py`

## Licence

AGPL-3.0, see `LICENSE`. These tools were taken from the maintainers' other public project.

## AI-assisted development

Prepared with AI assistance (Claude Code).
