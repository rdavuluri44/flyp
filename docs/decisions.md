# Decision log

What we decided and why, for anyone building a similar setup from scratch.
Newest first. Each entry: **decision**, **why**, and where it lives.

## 2026-12-14

### Flyp's design: a private, contact-centric stack in three stages (P6, P7, P8)

- **Owner (14 December 2026):** "record all this, so its settled now", after a design discussion on 13 and 14
  December 2026.
- **What:** every form of communication comes to one thread by contact and by subject, threaded on the server, with
  thin Android and iPhone apps; a Flyp address, one's own domain or self-hosting; no limits on who interacts with
  whom; projects with Vikunja; cross-domain Matrix chat without a phone number; a duress lock with key-trustees and
  at least two ways back after a lost phone; no onion routing, users on the private network.
- **Three stages:** (1) one family with plain accounts on the maintainer's own hardware; (2) friends invited to try,
  on an in-house server with memory encryption and a TPM inside the processor, running Flyp as a sealed appliance
  the admin cannot read; (3) a sealed cloud VM (AMD SEV-SNP) at AWS or Azure before Flyp goes public.
- **Why:** server-side threading, document reading, photo sorting and office editing need a server that reads the
  data; such a server is private only if its admin and its hosting company are kept out by the hardware, which
  ordinary hypervisors cannot do. Family members trust the admin; friends and the public need the sealed stages.
- **Set aside:** end-to-end encryption of every account with all work in the apps (it loses the server features the
  owner wants and makes the apps heavy); ordinary VM slices per friend (no protection from the admin); onion
  routing.
- **Not decided yet:** the thread store and the tool for each job (P6).
- **Where (SOP, guide):** `docs/guides/flyp-design.md`.

## 2026-12-05

### Open-source tracking, manual steps and tool choices (P4)

- **Owner (5 December 2026):** "go", on closing the gaps found against the working agreements.
- **What:** credits generated from `docs/open-source.json` and checked on every pull request; a daily watch of new
  releases, advisories and licence changes; Python pinned to 3.14.10; the study of manual steps and its SOPs.
- **Smaller than the other project's watch:** it follows GitHub and OSV only; Flyp has no images or servers yet.
- **Tools on record:** GitHub for code and checks, because the maintainers' other project and their agents' safeguards
  already use it; Python for the tools, because the checks were copied from that project. Alternatives: Forgejo for
  hosting and checks, Node.js for tools. This is a record of what is in use, not a full comparison: licences,
  maintenance and security history of the alternatives were not examined. GitHub as a hosted service is not open
  source, so it does not meet that "must". **Accepted by the owner in writing, 5 December 2026:** "I accept
  GitHub for Flyp".
- **Advisories checked (5 December 2026):** the two actions, none shown; CPython 3.14.10, CVE-2026-124249
  (OSV.dev), not affected.
- **Where (SOP, guide):** `docs/guides/operations-open-source.md`, `docs/sop/upstream-watch.md`,
  `docs/sop/computer-and-account-setup.md`, `docs/sop/work-list-and-records.md`.

### Repository checks and records, as on the maintainers' other project (P2)

- **Owner (5 December 2026):** "go. setup flyp the same way how erpnext is setup".
- **What:** pull requests run the offline checks (client identity, decisions written down, repository checks, unit
  tests, another author's work). `main` changes only by pull request, with the check passing, and is never
  force-pushed or deleted. Work list, decision log, guides, SOPs, open-source list, upstream posts and the register
  of upstream changes are kept as in that project.
- **Different from that project:** the check must pass before a merge (it is not required there); GitHub actions
  are pinned by commit.
- **Not set up yet:** test deployment, drift check, upstream watch and copies, monitoring, single sign-on and
  backups. Flyp has nothing to run; they come with the first deployment.
- **Where (SOP, guide):** `docs/guides/operations-work-list-and-records.md`,
  `docs/guides/operations-release-and-promotion.md`, `docs/sop/pull-request-review-and-merge.md`,
  `docs/sop/client-identity-guard.md`.

### Flyp: a personal productivity stack, public under AGPL-3.0 (P1)

- **Owner (5 December 2026):** a new project, "a personal productivity stack", licence AGPL-3.0.
- **What:** a public repository for code and a private one for operations records. The public repository carries the
  owner's working agreements in `AGENTS.md`.
- **Why:** the owner's standard two-repository setup; with AGPL-3.0, modified versions run as a service publish
  their changes.
- **Where (SOP, guide):** `docs/guides/operations-work-list-and-records.md`.
