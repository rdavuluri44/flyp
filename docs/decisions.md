# Decision log

What we decided and why, for anyone building a similar setup from scratch.
Newest first. Each entry: **decision**, **why**, and where it lives.

## 2026-12-14

### The test system's base: layout, local certificate authority, sign-in and monitoring (P3)

- **Owner (14 December 2026):** "go, start P3 on the FX machine".
- **What:** the permanent test system runs on the test machine under `/opt/flyp/test/<part>` with secrets under
  `/opt/flyp/secrets/<part>`, every container on the Docker network `flyp`. The base: Traefik 3.8.2 on ports 80 and
  443; PostgreSQL 18.7 shared by every app (`new-database`); authentik 2026.11.0 with passkeys as the default sign-in,
  invitation enrolment without passwords and one local administrator as the backup door (`new-oidc-client` for
  apps); Prometheus, Grafana, Loki, Alloy, node_exporter and cAdvisor with alerts for containers, disks, the ZFS
  pool, SMART and the SSD copy, shown in Grafana.
- **Local certificate authority:** HTTPS is required (passkeys need it) and the test machine has no public name, so
  the base creates its own authority on the machine. Its key stays there (root, mode 600); only its public
  certificate is published for test devices to trust. It carries a name constraint, so it can only vouch for names
  under the test domain. Alternative: Let's Encrypt with a DNS challenge on a real domain; set aside for the test
  system because it needs a public domain and DNS credentials on the machine.
- **Names inside the network:** the host firewall drops container traffic to the machine's own address, so Traefik
  also answers every HTTPS name as an alias on `flyp`. Alternative: one firewall rule letting the `flyp` network reach
  ports 80 and 443; it is the owner's decision.
- **Tools:** as recommended in the tool check of 14 December 2026, pinned by digest; Traefik 3.8.2 checked the same
  day. **Advisories checked (14 December 2026):** Traefik (GitHub advisories, 3.8.2: none open), authentik
  (2026.11.0: none open), PostgreSQL 18.7, Prometheus 3.17.0, Grafana 13.4.0, Loki 3.7.11, Alloy 1.23.0,
  node_exporter 1.13.1, cAdvisor 0.61.1: none open.
- **Where (SOP, guide):** `docs/guides/operations-test-system.md`.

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
