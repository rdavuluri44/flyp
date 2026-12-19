# General: P items

> **Generated file: do not edit by hand.** Published from the maintainers' private list on 19 December 2026
> with every line kept; only identifying names, addresses, paths and links to private records are
> replaced by placeholders (see the [P list index](../p-list.md) for the rules).

# General: P items

### P3 — System pieces that come with the first deployment

**App:** general · **Also touches:** none · **State:** in progress

**Why:** the working agreements ("What every project's system has", "Release rule") and the setup of the
maintainers' other project; carried over from P2.
**What:** test environment and test deployment workflow, reset on closed pull request, drift check, upstream watch
and copies, generated credits and their check, monitoring, alerts, single sign-on, backups, and a module list.
**Tested by:** each piece's own checks on the test environment; set out when the item is taken up.
**Depends on:** P6 (design, recorded); P5 (the FX test system).
**Status:** started 14 December 2026 on the owner's "go, start P3 on the FX machine", on the FX test system (P5).
First: tool checks for the base (one recommendation each to the owner), Docker and Coolify on the FX machine after
an advisory check. Then sign-in, database, mail, chat, files, monitoring and backups, built in the public repository
and tested on the FX machine.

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
**Scope changed again (owner, 14 December 2026):** the FX machine is the test system (installed, nightly copies
to its mirror and to TrueNAS); production is decided later; the `flyp` VM on TrueNAS is no longer needed.
**Scope changed (owner, 13 December 2026, P6, replaced 14 December):** production runs on a separate machine of the owner's (Ubuntu
directly on it, the two data disks as a ZFS mirror); the `flyp` VM on TrueNAS becomes Flyp's permanent test system,
to be enlarged to about 8 GB, and TrueNAS holds production's backups. Nothing changed on TrueNAS yet.

### P6 — Flyp design, and the first build for one family

**App:** general · **Also touches:** P3, P5 · **State:** open

**Why:** the owner set out what Flyp is for and settled the design (13 and 14 December 2026).
**What:** the design guide `docs/guides/flyp-design.md` and the first build for one family on the owner's
machine: locked per-user spaces, a family space, sign-in, Unified Threaded Communication, finance as the main
selling point, duress lock, key-trustee recovery and legacy, thin Android and iPhone apps. Build order: the
production machine and test VM; the base (sign-in, database, mail, chat, files, backups, monitoring); UTC; finance;
the rest. Each tool goes through "Choosing a tool" first.
**Tested by:** each tool tried on the test system with real data before it is chosen (finance: Sure against Firefly
III with Ghostfolio, with real Indian statements); memory per locked space measured on the test system; each part's
own tests when built.
**Depends on:** P5 for the test system and the production machine.
**Status:** design recorded 14 December 2026. Production machine install started the same day (owner's "give me
that ubuntu key"). 18 December 2026: finance on Sure (owner: "go with Sure"); account aggregation and peer lending
later, not in the first release (next-build list); hosting by anyone, host checks, moving and device control
recorded in the guide, built under P10.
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

### P10 — Hosting by anyone: host checks, genuine-build list, moving between hosts, device control

**App:** general · **Also touches:** P6, P7, P8 · **State:** open

**Why:** the owner, 16 to 18 December 2026: Flyp goes "the matrix way"; anyone can host it, spaces always private;
"migration is user's right, always"; the app checks hosts and "should only report, not refuse"; "go with the app
approach for iphone"; "give mdmesh for the users who wish to bring degoogled phones to flyp".
**What:** reproducible builds of Flyp's own code and one machine image per release; a signed public list of
genuine-build fingerprints, with its offline signing key and SOP; the host check in the web client and apps, plus an
open checker library; the encrypted space export and import (including key-trustee shares, recovery addresses,
legacy contact and any running legacy wait) and deletion at the old host; several hosts on one's own subdomains with
one home host; the device list in each space with key cancellation, cache clearing and lock on open; MDMesh enrolment
for de-Googled phones with each person the admin of their own. Screen texts (host check results and the rest) agreed
with the owner as tables before they are built.
**Tested by:** a second machine rebuilds a release to the same fingerprints; the check reports each of the three
cases correctly on test hosts (genuine sealed, genuine ordinary, changed); a space moved between two test hosts opens
with recovery and legacy intact and is gone from the old host; a cancelled device cannot open the space and clears
its cache.
**Depends on:** P6; sealed hardware (P7, P8) for the "fully protected" case.
**Status:** recorded 18 December 2026; nothing built.

### P9 — Unified Threaded Communication, first slice

**App:** general · **Also touches:** P3, P6 · **State:** in progress

**Why:** the heart of Flyp (design guide, "Unified Threaded Communication"); next in the build order after the base
(owner, 14 December 2026: "continue with UTC").
**What:** the UTC index in the Flyp API (people and their addresses and chat accounts, subjects, tags, links to items
in their own tools); taking in each space's mail through JMAP and its Matrix chats (including chats bridged from
WhatsApp) on the server; threads by contact and by subject in the web client; tagging items into a subject; replies
going back through the item's own source; the screener (known contacts, Requests, Junk).
**Tested by:** on the FX test system with the test spaces: mail and Matrix messages land in the right threads, a
subject collects items from two people and two channels, replies arrive through the right channel, unknown senders
land in Requests; unit tests for the index.
**Depends on:** P3 (base, Flyp API and apps on the FX test system).
**Status:** started 14 December 2026. Draft pull request #10. First slice (`d46d2b5`), second slice: encrypted chats
(`cf93bff`), third slice (15 December 2026): search within a space and attachments as links into the space's Nextcloud
and Paperless, deployed on the FX test system at `b53fb18`, end-to-end check 44 of 44 ok. Choices in the review queue
(31 to 39). Fourth slice (16 December 2026): tasks from messages into each space's Vikunja (the UTC's own Vikunja
account and token, project "From messages" shared with the owners), deployed on the Flyp VM at `d1cffdb`, end-to-end
check 58 of 58 ok; choices in the review queue (40 to 48). Fifth slice (16 December 2026): task suggestions on
incoming messages (rules on the server, Make or Dismiss by the person), deployed on the Flyp VM at `ec598ff`,
end-to-end check 72 of 72 ok; choices in the review queue (49 to 56). Sixth slice (16 December 2026, server side
only): paper mail and other documents in each space's Paperless come into the threads (by correspondent, Unsorted,
subjects by tag, search, suggestions) and the owners get access to their Paperless documents (group "Flyp space
owners"), deployed on the Flyp VM at `964d6ce`, end-to-end check 86 of 86 ok; choices in the review queue (57 to 65);
the document screens wait for the owner's agreement (queue 64). Next slices: document screens, push, payments, SMS,
family chat end to end, sharing.
