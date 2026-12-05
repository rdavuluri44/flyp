# General: P items

> **Generated file: do not edit by hand.** Published from the maintainers' private list on 5 December 2026
> with every line kept; only identifying names, addresses, paths and links to private records are
> replaced by placeholders (see the [P list index](../p-list.md) for the rules).

# General: P items

### P3 — System pieces that come with the first deployment

**App:** general · **Also touches:** none · **State:** blocked

**Why:** the working agreements ("What every project's system has", "Release rule") and the setup of the
maintainers' other project; carried over from P2.
**What:** test environment and test deployment workflow, reset on closed pull request, drift check, upstream watch
and copies, generated credits and their check, monitoring, alerts, single sign-on, backups, and a module list.
**Tested by:** each piece's own checks on the test environment; set out when the item is taken up.
**Depends on:** the choice of what Flyp does first, who uses it and where it runs.
**Status:** not started, 5 December 2026.

### P4 — Close the gaps found against the working agreements

**App:** general · **Also touches:** none · **State:** in progress

**Why:** the owner asked whether the working agreements were followed (5 December 2026); a check found gaps.
**What:** generated open-source credits, their check and a daily watch of releases, advisories and licences; the
tool choices, alternatives and Python advisory check on record; the study of manual steps with SOPs; a check that
the hourly merge ledger runs on its schedule.
**Tested by:** the unit tests and checks, a manual run of the watch, and a scheduled run of the ledger job.
**Depends on:** nothing.
**Status:** pull request being prepared. Found and not fixable after the fact: the first two public pushes went up
before the client identity check existed (a later scan of all commits is clean); pull request 3 did not use the
template; two commands stopped by the secret guard were reworked without asking first.
**Accepted:** the owner accepted in writing (5 December 2026) that GitHub, a hosted service that is not open source,
is used for code and checks.
