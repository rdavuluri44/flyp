# Decision log

What we decided and why, for anyone building a similar setup from scratch.
Newest first. Each entry: **decision**, **why**, and where it lives.

## 2026-12-14

### Passkeys open the space key in the browser: one wrapped copy per passkey (P3)

- **Owner (14 December 2026):** "go, start P3 on the FX machine"; the design guide's "Web client first" (passkeys
  with the WebAuthn PRF feature open the spaces; the server never holds the unlocking secret).
- **What:** each user's space key is 32 random bytes made in the browser. For every passkey the browser derives a
  wrapping key with HKDF-SHA-256 from that passkey's PRF output (salt: the credential id; info
  `flyp/space-key-wrap/v1`) and stores only the AES-256-GCM-wrapped copy (random IV; additional data
  `flyp/space-key/v1`; version 1) on the server. One random PRF salt per user, sent in the passkey options; py_webauthn
  3.0.1 has no extensions parameter, so our code adds `extensions.prf` to its options. The browser removes `prf` from
  every passkey response; the API refuses any response that still contains it, before checking or storing anything.
  A copy is stored only for a passkey the session has just used, and is never replaced. A space counts as set up
  with at least 2 copies (setting `min_passkeys`, 1 to 5).
- **Why:** each passkey yields a different PRF secret, so the key must be wrapped once per passkey; two passkeys so
  that losing one does not lose the space. Binding the wrapping key to the credential id keeps copies from being
  swapped between passkeys. Never replacing a copy stops a session (or an attacker holding one) from locking the
  user out.
- **Alternatives considered:** one wrapping key from a single passkey (loses the space with that passkey); WebCrypto
  `wrapKey` with AES-KW (no IV, but no authenticated additional data and the space key would need to be a
  `CryptoKey` first; AES-GCM keeps one primitive for wrapping and, later, for data); a library for WebAuthn in the
  browser (SimpleWebAuthn browser): the browser's own API is enough and adds no dependency.
- **Tools:** FastAPI 0.168.0 with py_webauthn 3.0.1, SQLAlchemy 2.1 with asyncpg and Alembic, on the shared
  PostgreSQL; SvelteKit 3.5.2 (Svelte 5.61.0) built as a static single-page app and served by the API itself (one
  origin, one container, no separate web server). As recommended by the web-client tool check of 14 December 2026;
  alternatives on record there: Fastify with SimpleWebAuthn, Next.js.
- **Advisories checked (14 December 2026, OSV):** none open for the pinned versions of fastapi, starlette, pydantic,
  webauthn, cryptography, cbor2, sqlalchemy, asyncpg, alembic, uvicorn, @sveltejs/kit, svelte, vite.
- **Where (SOP, guide):** `docs/guides/sign-in-and-locked-spaces.md`.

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
