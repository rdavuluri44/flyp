# Work list and records

## What it is for, and who uses it

The owner, contributors and their AI agents find what is to be done, what was decided and what happened.

## Setting it up from scratch

1. Create a public repository for code and a private one for operations records.
2. In the private one, keep the work lists, decision log, release log and handovers under `docs/`.
3. Enable the private "Private operations records" workflow, which records merged pull requests every hour.
4. Check that its first run succeeds.

## The workflow

1. Work starts from a numbered **P item** with an objective, scope and acceptance criteria.
2. The list is kept in the private repository and published to `docs/p-list.md` and `docs/p-list/` here, with only
   private details replaced. These files are generated; do not edit them by hand.
3. A finished, redundant or irrelevant item leaves the list and keeps one line in the closed log. Numbers are never
   reused.
4. Every decision goes into `docs/decisions.md`, with a "Where (SOP, guide)" line.
5. A publication that fails its leak scan or client identity check writes nothing; fix the source line and publish
   again.

## The rules

| Rule | Decided |
|---|---|
| No change of any kind before the owner says "go" | owner, working agreements |
| Every decision is written down in the log and in a guide or SOP | owner, 1 December 2026 |
| Two repositories: public code, private operations | owner, 5 December 2026 (P1) |

## In the code

`tools/check_decisions_documented.py` refuses a decision entry without a guide, an SOP or
"no manual step: <reason>". The publication and record tools live in the private repository.

## SOPs and related guides

[Pull request review and merge](../sop/pull-request-review-and-merge.md); P1, P2.
