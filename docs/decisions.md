# Decision log

What we decided and why, for anyone building a similar setup from scratch.
Newest first. Each entry: **decision**, **why**, and where it lives.

## 2026-12-14

### The locked-space template and the mail front (P3, apps)

- **Owner (14 December 2026):** "go, start P3 on the FX machine"; the design guide (P6) places mail, files, documents,
  tasks and the WhatsApp and Telegram links inside each locked space, and chat, office editing and sign-in once per
  server.
- **What:** one compose project per space (`flyp-space-<name>`) made by `deployment/spaces/new-space` from one
  template: Stalwart 1.3.0 (JMAP only), Nextcloud 35.0.4 with Notes, Memories, Recognize, user_oidc and the
  ONLYOFFICE connector, Paperless-ngx 3.6.0, Vikunja 2.8.0, Redis 8.12.2 and mautrix-whatsapp and -telegram
  v0.2611.0. Shared: a **mail front** (Stalwart 1.3.0) that accepts mail only for the spaces' addresses and hands
  each message to the recipient's own Stalwart; Synapse 1.167.0 with MAS 1.31.0; ONLYOFFICE Docs 10.0.0.
- **Why a mail front:** one address on the internet and one place for the rented pipe, spam and sender checks, while
  every mailbox stays inside its owner's space; one Stalwart per space also avoids Stalwart's Enterprise-only
  multi-tenancy. The front holds no mail and, until the pipe exists, cannot send to the internet.
- **Tools on record:** versions and checks from the base tool check of 14 December 2026 (private record), "Choosing
  a tool" points 1 to 11; alternatives: Nextcloud Deck for Vikunja, Valkey for Redis, oCIS for Nextcloud, Immich for
  photos, Tuwunel for Synapse. Redis 8 is used under its AGPLv3 option. **For the owner:** Vikunja 2.x holds its
  audit log, admin panel, time tracking and invitations behind a paid licence key, which "Choosing a tool" point 4
  counts as a fail (an audit trail held back); Vikunja is built and running, the choice is the owner's.
- **Advisories checked (14 December 2026):** GHSA and OSV for every image and app pinned, NVD for ONLYOFFICE; none
  open at the pinned versions (details in `docs/open-source.json`).
- **Where (SOP, guide):** `docs/guides/apps-and-spaces.md`.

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
