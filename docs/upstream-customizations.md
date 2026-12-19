# Register of our changes to upstream apps

One entry per change to software we did not write: what and why, how it is applied, the files, the upstream version,
the upgrade action (re-apply, re-check or none), how to test it and the upstream issue.

## Paperless-ngx

### The space's owners get Paperless permissions through a group the UTC makes (P9, 16 December 2026)

- **What and why:** people who sign in to a space's Paperless through authentik get an account without permissions,
  so they would see no documents. The UTC (worker `flyp-utc`, as the space's Paperless administrator `flyp-admin`)
  makes the group "Flyp space owners" with permissions to use documents, adds each owner's account to it once the
  account exists, and shares the documents it files (view, change) with the group.
- **How it is applied:** objects made through Paperless's own API, nothing patched: `POST /api/groups/` (name and
  permission codenames: view, add, change and delete for `document`, `tag`, `correspondent`, `documenttype`,
  `storagepath`, `savedview`, `savedviewfilterrule`, `note`, `sharelink`, `customfield`, `customfieldinstance`,
  `uisettings`; `view_paperlesstask`), missing permissions added with `PATCH /api/groups/<id>/`; `PATCH
  /api/users/<id>/` (`groups`); `PATCH /api/documents/<id>/` (`owner` null, `set_permissions`) for each filed document
  and `POST /api/documents/bulk_edit/` (`set_permissions`, `merge` true) for documents filed earlier. Documents are
  read with `GET /api/documents/?modified__gte=…&ordering=modified&fields=…&full_perms=true`.
- **Files:** `modules/flyp-api/flyp_api/utc/attachments.py` (`Paperless`, `OWNERS_GROUP`, `OWNERS_PERMISSIONS`,
  `owners_group`), `modules/flyp-api/flyp_api/utc/documents.py` (`owner_access`, `documents_once`).
- **Made against:** Paperless-ngx 3.6.0 (`src/paperless/serialisers.py`: `GroupSerializer`, `UserSerializer`;
  `src/documents/serialisers.py`: `BulkEditSerializer._validate_parameters_set_permissions`, `DocumentSerializer`
  `set_permissions`; `src/documents/permissions.py`: `PaperlessObjectPermissions`; `src/documents/filters.py`:
  `modified` filters; the permission codenames of its `auth_permission` table).
- **Upgrade action: re-check.** Before a Paperless upgrade, on the test system: compare the permission codenames
  (a renamed or removed one makes `POST /api/groups/` fail and the worker logs `utc_documents_access_failed`), the
  `fields` and `full_perms` parameters of the document list, `modified__gte`, and the bulk edit's `set_permissions`;
  run the end-to-end check's document steps.
- **How to test:** `sudo deployment/web/e2e-utc.sh` (steps "the owners' group …" and "a reader in the owners' group
  sees …").
- **Upstream issue:** none needed: this uses Paperless's public API as intended. Related: Paperless's sign-in does not
  adopt an existing account of the same name, so accounts are not made ahead (an option such as
  `SOCIALACCOUNT_EMAIL_AUTHENTICATION` would allow it; not set by the apps part).
- **Workaround to retire:** no. If the apps part later sets `PAPERLESS_SOCIAL_ACCOUNT_DEFAULT_GROUPS` to this group,
  the membership step becomes redundant but harmless.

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
