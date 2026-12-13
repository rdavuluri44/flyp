# Decision log

What we decided and why, for anyone building a similar setup from scratch.
Newest first. Each entry: **decision**, **why**, and where it lives.

## 2026-12-13

### Flyp's design: end-to-end encrypted, contact-centric, for the host, family and friends (P6)

- **Owner (13 December 2026):** "so its settled. pl record this", after a design discussion the same day.
- **What:** everything is end-to-end encrypted and the admin cannot see anything; every form of communication comes
  to the same thread, by contact and by subject; a user takes a Flyp address, brings their own domain or hosts
  Flyp themselves; a duress wipe every user can switch on; no limits on who interacts with whom; projects together
  with Vikunja; cross-domain Matrix chat without giving up identity; concurrent document editing dropped if it is too
  hard end-to-end.
- **Also settled in the same discussion:** no onion routing; invited family members and friends; production on the
  maintainer's own hardware with a rented server only as the public front door, a separate test VM; no disk
  encryption at the start.
- **Why:** privacy from the admin, the hosting provider and the government, unless the user chooses to show their
  data. Only keys held by the user give that when someone else runs the server: disk encryption does not, because
  the server unlocks the disks while it runs.
- **What it costs:** tools that read data on the server (ONLYOFFICE Docs as a server editor, Paperless-ngx, Immich's
  recognition, Firefly III) do not fit; their work moves to the user's device. The limits users are told about are
  in the guide.
- **Not decided yet:** the tool for each job and the thread store; Vikunja conflicts with end-to-end encryption.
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
