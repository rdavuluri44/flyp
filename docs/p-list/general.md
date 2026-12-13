# General: P items

> **Generated file: do not edit by hand.** Published from the maintainers' private list on 13 December 2026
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
**Status:** pull request 4 merged; only the scheduled ledger run is still missing (none by 08:43 UTC, 5 December). Found and not fixable after the fact: the first two public pushes went up
before the client identity check existed (a later scan of all commits is clean); pull request 3 did not use the
template; two commands stopped by the secret guard were reworked without asking first.
**Accepted:** the owner accepted in writing (5 December 2026) that GitHub, a hosted service that is not open source,
is used for code and checks.

### P5 — Flyp VM on TrueNAS at flyp.example.com, and moving the VMs off the failing disk

**App:** general · **Also touches:** none · **State:** in progress

**Why:** the owner asked for Flyp on TrueNAS at `flyp.example.com` in a separate VM, forwarded from the VPS like the
ERPNext test site (5 December 2026). The SSD pool holding the VMs is degraded since 27 November.
**What:** copy the existing VM disks to the large pool; export the TrueNAS settings; create the `flyp` VM (2 vCPU,
4 GB, 60 GB, Ubuntu 24.04, Coolify, Tailscale) on the failing disk for now (owner's choice); the same evening copy the
changes, and after the owner fits a new disk move all VMs onto it and check them.
**Not in this item without a further "go":** the forwarding on the production VPS, routine backups, any app.
**Tested by:** copies finish without read errors; each VM starts on the new disk and its services answer.
**Depends on:** a new disk of at least 512 GB.
**Status:** "go" 5 December 2026; DNS A record added by the owner and checked.
Disk copies to the large pool done and verified at 09:12 IST; TrueNAS settings exported. Disk move done by another session (reported 13:01 IST). `flyp` VM defined with its disk, stopped; its login key and
startup disc are still blocked by a permission check.
**Scope changed (owner, 13 December 2026, P6):** production runs on a separate machine of the owner's (Ubuntu
directly on it, the two data disks as a ZFS mirror); the `flyp` VM on TrueNAS becomes Flyp's permanent test system,
to be enlarged to about 8 GB, and TrueNAS holds production's backups. Nothing changed on TrueNAS yet.

### P6 — Flyp design: an end-to-end encrypted, contact-centric stack

**App:** general · **Also touches:** P3, P5 · **State:** open

**Why:** the owner set out what Flyp is for (13 December 2026): productive tools for a de-Googled phone, for the
owner, family and friends, with privacy from the admin, the hosting provider and the government.
**What:** the design and its decisions in the public guide `docs/guides/flyp-design.md`: end-to-end encryption for
every account; every form of communication in one thread by contact and by subject; three ways to use Flyp (a Flyp
address, the user's own domain, or hosting it themselves); a duress wipe each user can switch on; free interaction
between users; projects together; cross-domain Matrix chat; concurrent document editing dropped if too hard. Then
the tool checks for each job, and the plan of what is built first.
**Tested by:** each tool candidate tried on the test system with real files before it is chosen; the design guide
reviewed by the owner.
**Depends on:** P5 for the test system.
**Status:** decisions recorded 13 December 2026. Open: the thread design (Stalwart JMAP as the single store) to be
confirmed; Vikunja is not end-to-end encrypted, which conflicts with the first decision; tool checks for photos,
files and editing, finance, notes, and mail encryption on arrival.
