# Register of our changes to upstream apps

One entry per change to software we did not write: what and why, how it is applied, the files, the upstream version,
the upgrade action (re-apply, re-check or none), how to test it and the upstream issue.

## Vikunja

### The UTC's API token is written into Vikunja's token table (P9, 16 December 2026)

- **What and why:** the UTC makes tasks from messages in each space's Vikunja. Vikunja here signs people in through
  authentik only (password sign-in off), and it issues API tokens only to a signed-in person (its sessions need a
  browser sign-in). So `deployment/web/utc_access.py` makes the UTC's own account `flyp-utc` with Vikunja's own
  command line (`vikunja user create`, random password not kept) and writes its API token row itself.
- **How it is applied:** a row inserted into the table `api_tokens` of the space's Vikunja database (as PostgreSQL's
  superuser, SQL on standard input): `title` "Flyp UTC", `token_sha256` = SHA-256 (hex) of the whole token
  (`tk_` + 40 lowercase hex characters from 20 random bytes), `token_salt`, `token_hash` and `token_last_eight`
  left empty (Vikunja's older way), `permissions` JSON with the route keys of `GET /api/v1/routes`
  (`projects`: `read_all`, `create`; `projects_users`: `read_all`, `create`; `tasks`: `create`, `read_one`;
  `other`: `users`), `expires_at` five years ahead, `owner_id` = the id of `flyp-utc`. The same for the end-to-end
  check's token ("Flyp UTC end-to-end check", `tasks`: `read_one`, `update`), on the test system only. A token
  Vikunja refuses is deleted and written again.
- **Files:** `deployment/web/utc_access.py` (`issue_tasks_token`, `ensure_tasks_token`, `ensure_vikunja_account`).
- **Made against:** Vikunja 2.8.0 (`pkg/models/api_tokens.go`: `Create`, `GetTokenFromTokenString`,
  `HashAPIToken`; `pkg/models/api_routes.go` for the permission keys).
- **Upgrade action: re-check.** Before a Vikunja upgrade, on the test system: run `utc_access.py` and see `tasks …,
  kept` (or `issued`), never "issued, not accepted by Vikunja"; compare the new version's `api_tokens.go` (hashing,
  prefix, columns) and `GET /api/v1/routes` keys with the above; run the end-to-end check's task steps.
- **How to test:** `sudo deployment/web/e2e-utc.sh` (step "the UTC's own Vikunja token works").
- **Upstream issue:** none yet. A way for an administrator to issue a token for a service account from the command
  line would retire this; to be asked upstream (P9 follow-up).
- **Workaround to retire:** yes, once Vikunja offers such a way.
