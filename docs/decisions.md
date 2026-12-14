# Decision log

What we decided and why, for anyone building a similar setup from scratch.
Newest first. Each entry: **decision**, **why**, and where it lives.

## 2026-12-14

### Flyp's design: locked spaces, Unified Threaded Communication and finance first (P6, P7, P8)

- **Owner (14 December 2026):** "discussion finished, record it", after a design discussion from 13 and 14 December
  2026.
- **What:** every form of communication in one thread by contact and subject (Unified Threaded Communication),
  done on the server, with thin apps for de-Googled Android, Google Play Android and iPhone; each user's data in
  their own locked space, opened only by the key on their phone or tablet; one family space per family, with
  partial shares and full delegation between members; sign-in through authentik with the app's own key and no
  passwords; a duress lock; recovery only through 4 key-trustees (3 of 4, one of them more trusted, within 5 hours,
  to one of 2 recovery addresses); a legacy contact after death with a 60-day wait; children with guardians;
  finance as the main selling point; a Telegram-style cache on the phone.
- **Where it runs:** one family now on the maintainer's own machine, data disks encrypted and unlocking
  automatically at home, a rented server only as a pipe for mail and federation; friends later on an in-house
  sealed server with memory encryption (P7); the public on a sealed cloud VM (P8).
- **Why:** server-side threading, document reading, photo sorting and office editing need a server that reads the
  data; per-user keys keep a closed space unreadable, and sealed hardware keeps the admin and the hosting company
  out of an open one. Family members trust the admin until then.
- **Set aside:** end-to-end encryption with all work in the apps; ordinary VM slices for friends; onion routing; a
  rented server that stores mail; Immich for now; a cloud AI key for photos; Nextcloud Deck; any way back other than
  the key-trustees.
- **Web client first** (owner, 14 December 2026, later the same day): the phone apps come later; in the browser,
  passkeys open the locked spaces through the WebAuthn PRF feature.
- **Not decided yet:** each tool's check, the finance trial between Sure and Firefly III with Ghostfolio, and the
  memory per locked space (P6).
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
