# Open source and upstream watch

## What it is for, and who uses it

The maintainer credits what Flyp uses and notices new releases, advisories and licence changes.

## Setting it up from scratch

1. List every project in `docs/open-source.json`.
2. Add each pinned one to `deployment/upstream-watch.json`.
3. Run `python3 tools/open_source.py render`, then `check`.
4. Start the "Upstream watch" workflow once by hand and review what it reports.

## The workflow

A project is added when it is evaluated, and credited and watched in the pull request that adopts it. The watch
runs daily; a failed run is reviewed with the SOP.

## The rules

| Rule | Decided |
|---|---|
| Credits are generated from the list and checked | owner, working agreements; built 5 December 2026 (P4) |
| An unsuitable licence change: stay on our version | owner, 30 November 2026 |

## In the code

`tools/open_source.py` (check on every pull request), `tools/upstream_watch.py` (exit 0 nothing new, 1 a source
failed, 2 something to review), `.github/workflows/upstream-watch.yml` (daily at 03:23 UTC). Settings are the
entries of `deployment/upstream-watch.json`.

## SOPs and related guides

[Upstream watch findings](../sop/upstream-watch.md).
