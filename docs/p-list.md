# P list: roadmap and work items

> **Generated file: do not edit by hand.** This is the project's work list (every "P" number used in
> commits, pull requests, READMEs and `docs/decisions.md`) published from the maintainers' private
> list on 19 December 2026, with every line kept. Only these categories are replaced, by placeholders: the
> deploying organisation's name (`<tenant>`), host names (`example.com`), IP addresses
> (documentation ranges), server file paths and rollback folders, mail addresses, names of people and
> of third parties' internal products, business file names, and links to private records
> (marked "private record"). Everything else (scope, status, reasons, design, evidence, priorities)
> is unchanged. Changes are made in the private list and re-published; to propose a change or
> take up an item, open a pull request or an issue that names the P number.

# Work list

## How to use this list

A **P item** is one self-contained unit of work with a number, a status and a clear scope (why, what, how it is
tested, what it depends on). Numbers never change and are never reused. Each item lives in
`docs/pending/<app>.md` (`general` for platform and security items). Its heading is `### Pnn — Title`, followed by
`**App:** x · **Also touches:** y · **State:** open` (states: open, in progress, blocked, parked, recurring, done,
closed).

To change an item: edit its list, run `python3 tools/p_index.py`, publish with `tools/publish_p_list.py`, read the
report and open a pull request in the public repository. Finished items are closed with `tools/p_close.py`.

## Priority order

1. P3 (started 14 December: the base on the FX test system)
2. P9 (started 14 December: Unified Threaded Communication)
3. P5
4. P6
5. P4
6. P7, then P8 (parked: later stages)

<!-- APP-INDEX-BEGIN -->
## Work lists by app

Each P item lives in the list of the app it belongs to; items that address the platform or security in
general are in `general`. Numbers run across the whole project and never change. A new item goes into
its app's list (copy the `**App:**` line from a neighbour), then run `python3 tools/p_index.py`.

| App | List | Items | Not done |
|---|---|---|---|
| General | [pending/general.md](p-list/general.md) | 8 | 8 |

## All P items (index)

| P | Title | App | Also touches | State |
|---|---|---|---|---|
| P3 | System pieces that come with the first deployment | [General](p-list/general.md) | none | in progress |
| P4 | Close the gaps found against the working agreements | [General](p-list/general.md) | none | in progress |
| P5 | Flyp VM on TrueNAS at flyp.example.com, and moving the VMs off the failing disk | [General](p-list/general.md) | none | in progress |
| P6 | Flyp design, and the first build for one family | [General](p-list/general.md) | P3, P5 | open |
| P7 | Stage 2: an own server with memory encryption, friends invited to try | [General](p-list/general.md) | P6 | parked |
| P8 | Stage 3: a sealed VM in the cloud before Flyp goes public | [General](p-list/general.md) | P7 | parked |
| P9 | Unified Threaded Communication, first slice | [General](p-list/general.md) | P3, P6 | in progress |
| P10 | Hosting by anyone: host checks, genuine-build list, moving between hosts, device control | [General](p-list/general.md) | P6, P7, P8 | open |
<!-- APP-INDEX-END -->
