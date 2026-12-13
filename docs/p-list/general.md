# General: P items

> **Generated file: do not edit by hand.** Published from the maintainers' private list on 14 December 2026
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

### P6 — Flyp design, and the first build for one family

**App:** general · **Also touches:** P3, P5 · **State:** open

**Why:** the owner set out what Flyp is for and settled the design and its three stages (13 and 14 December 2026).
**What:** the design guide `docs/guides/flyp-design.md` and the choices for stage 1: one family on one server,
plain accounts, the server doing the work (universal threads by contact and subject, sorting attachments into
photos and documents, tasks and payments picked out of messages), thin Android and iPhone apps, duress lock with
key-trustees, at least two ways back after a lost phone. Then the tool checks for each job and the plan of what is
built first.
**Tested by:** each tool candidate tried on the test system with real files before it is chosen; the design guide
reviewed by the owner.
**Depends on:** P5 for the test system and the production machine.
**Status:** design recorded 14 December 2026. Open: the thread store (Stalwart JMAP proposed); photos (Immich or
Nextcloud Memories), finance (Firefly III or Actual Budget), notes and tasks; disk encryption for stage 1; how the
iPhone app is built (a Mac or a cloud build service, an Apple developer account).

### P7 — Stage 2: an own server with memory encryption, friends invited to try

**App:** general · **Also touches:** P6 · **State:** parked

**Why:** friends must be able to trust that the admin cannot read their data (owner, 13 and 14 December 2026).
**What:** a server bought and kept in house with memory encryption (AMD TSME/SME or Intel TME) and a TPM built into
the processor; Flyp as a sealed appliance (no admin login or shell, signed releases only); each user's keys sealed
to the unmodified software, so maintenance or other software cannot unlock data; network-bound unlock, so a
stolen box cannot unlock alone; an admin-action log sent at once to users' devices; case-open shutdown; release
builds others can repeat. Then friends invited to try it.
**Tested by:** set out when taken up: maintenance and changed software must leave data locked and show the exact
message to users; a powered-off, moved or opened box must restart locked.
**Depends on:** P6; the owner's decision to buy the hardware.
**Status:** parked until stage 1 runs, 14 December 2026.

### P8 — Stage 3: a sealed VM in the cloud before Flyp goes public

**App:** general · **Also touches:** P7 · **State:** parked

**Why:** before going public, Flyp runs where the hosting company cannot read it either (owner, 14 December 2026).
**What:** Flyp in a confidential VM (AMD SEV-SNP) on AWS or Azure, the apps checking the processor maker's own proof
before unlocking, with the stage 2 appliance rules on top. Region, price and the form of the proof checked first.
**Tested by:** set out when taken up.
**Depends on:** P7.
**Status:** parked, 14 December 2026.
