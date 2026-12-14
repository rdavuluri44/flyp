# Apps and locked spaces

## What it is for, and who uses it

Flyp keeps each person's data in **their own locked space** and each household's shared data in **one family
space** (design guide, "Locked spaces"). This guide covers the apps that run inside every space and the few that are
shared once per server, how a space is made, how mail and chat reach it, and how sign-in works (P3).

- **The server's administrator** makes spaces, runs the shared services and keeps them up to date. They see sizes
  and health, not content.
- **People** use their space's mail, contacts, calendar, files, notes, photos, documents and tasks through the Flyp
  apps (web client first), signed in through authentik.

For now a space is a plain folder and a set of containers. The per-space encryption (the key on the person's phone
and tablet) is built later and does not change what runs inside a space.

## Setting it up from scratch

On a server where the base (P3, base part) runs: the Docker network `flyp`, Traefik, the shared PostgreSQL server
with `new-database`, the test certificate authority, and authentik with `new-oidc-client`.

1. Copy this repository at the commit to deploy to `/opt/flyp/test/apps/src` and write the commit to its `REVISION`.
2. Write `/opt/flyp/test/apps/apps.env` from `deployment/apps/apps.env.example` (root, mode 600): the test domain
   and the home network. `sudo python3 deployment/apps/flyp_apps.py check` lists every setting and refuses a value
   out of range.
3. `sudo python3 deployment/apps/flyp_apps.py ready`: every part of the base must say `true`.
4. `sudo python3 deployment/apps/flyp_apps.py shared up`: the mail front, chat (Synapse and MAS) and office editing,
   with their secrets, databases and sign-in clients.
5. For each person and each family: `sudo deployment/spaces/new-space <name> [--owner <user>]... [--kind family]`.
   The test system has `demo1` (a person) and `family` (a family space owned by `demo1` and `demo2`).
6. Only if Telegram links are wanted: put `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` (from my.telegram.org, which
   needs a person's phone number) into `/opt/flyp/secrets/apps/telegram-api.env` and run `new-space` again for each
   space. Without them the Telegram bridge stays off.
7. `sudo python3 deployment/apps/flyp_apps.py measure` and compare with "Memory" below.

Each step can be run again; it repairs what is missing and leaves the rest alone.

## The workflow

### A new space

The administrator runs `new-space <name>`. In order: the space's folders; `space.json` (name, kind, owners, date);
its authentik group `flyp-space-<name>` with its owners and the `flyp_space` claim (the base's `new-space-group`), then
its sign-in clients in authentik, limited to that group; its secrets and env files; its databases; the bridges' settings; its compose
project `flyp-space-<name>` from the template; then the space's mail server (domain, mailbox `<name>@<mail domain>`,
JMAP only, route to the front), Nextcloud's apps, office editing and sign-in; then the mail front learns the new
address and Synapse the new bridges. A wrong name is refused before anything is made (2 to 20 lower-case letters
and digits, starting with a letter, not a reserved word).

### Mail

1. A message for `<name>@<mail domain>` (or `<name>+anything@...`) reaches the **mail front**. The front accepts it
   only for an existing space's address and only from the home network or from a space, and it accepts a sender
   address of the Flyp domain only from a space; anything else is refused at RCPT with `550 5.7.1 Relay not allowed`.
2. The front hands it to that space's Stalwart, which files it. Mail from outside goes through the spam filter (spam
   to Junk); mail from another Flyp space skips it, because SPF and DMARC fail for the internal addresses and the
   front has already made sure the sender is a space.
3. Mail a person sends from their space to anyone but themselves goes to the front. Every space has the shared mail
   domain, but its Stalwart keeps only its own mailbox and passes every other address of the domain on (split
   delivery) instead of refusing it. Another space's address is delivered there, to the Inbox; an outside address is
   refused by the front until the rented server's pipe exists, and the sender gets a bounce from their own space.
4. Nothing on the test system sends mail to the internet: the front's only way out is the pipe
   (`FLYP_MAIL_PIPE_HOST`), empty for now, and its fallback route leads nowhere.

People reach their mail, contacts and calendar over JMAP at `mail-<name>.<domain>`, signed in through authentik.
There is no IMAP, POP3 or SMTP submission.

### Chat

Chat is one Synapse per server at `matrix.<domain>`; people sign in through MAS (`account.<domain>`), which sends
them to authentik. Their Matrix ID is `@<authentik user>:matrix.<domain>`. Each space has its own WhatsApp and
Telegram bridge, registered with Synapse, usable only by the space's owners. Linking a WhatsApp or Telegram account
is done later by the person in the Flyp app with their phone; the set-up links nothing.

### Files, office, photos, documents, tasks

- **Files and notes:** Nextcloud at `files-<name>.<domain>`, Notes app.
- **Office documents** open in the shared ONLYOFFICE at `office.<domain>`; the editor fetches and saves the file
  through the space's Nextcloud on the internal network, every request signed with the shared key.
- **Photos:** Memories, with Recognize tagging objects, landmarks and faces during the space's night window.
- **Documents:** Paperless-ngx at `docs-<name>.<domain>`; its AI features use local embeddings only.
- **Tasks and projects:** Vikunja at `tasks-<name>.<domain>`.

### Exceptions

- **The base is not ready:** `new-space` and `shared up` stop with the missing part (`network`, `postgres`,
  `new_database`); sign-in is configured on the next run once authentik answers.
- **A space's app is unhealthy:** `space configure <name>` repeats its configuration; logs are in the container.
- **A routing change on the mail front** restarts it for a few seconds; senders retry.

## The rules (logic)

| Rule | Decided |
|:--|:--|
| One copy of mail, files, documents, tasks and the bridges per locked space; Synapse, MAS, ONLYOFFICE and the mail front once per server | owner, design (14 December 2026); built 14 December 2026 (P3) |
| A mail front receives and sends all mail and hands each message to the recipient's own Stalwart | owner, P3 brief (14 December 2026) |
| On the test system the front receives only from the home network; no mail with the internet until the rented pipe | owner, P3 brief (14 December 2026) |
| JMAP only in the spaces: no IMAP or POP | owner, P3 brief (14 December 2026) |
| One shared PostgreSQL server, a database per app and per space | owner, 14 December 2026 |
| Mail between spaces goes through the front and lands in the Inbox; a Flyp sender address is accepted only from a space | coordinator, 14 December 2026 (P3), after mail between spaces over JMAP was refused in the sender's own space |
| Only a space's owners may open its apps (an authentik group per space); the mailbox name comes from the `flyp_space` claim | apps and base helpers, 14 December 2026 (P3): the design gives each space to its owners only |
| Sign-in through authentik wherever the app supports it | owner, 14 December 2026 |
| No real WhatsApp or Telegram account is linked by the set-up; nothing signs up to outside services | owner, P3 brief (14 December 2026) |
| Images pinned by digest; Nextcloud apps from release files checked against their SHA-256, not the app store | owner's working agreements; built 14 December 2026 (P3) |
| Each space's mailbox is `<space>@<mail domain>`, with plus-addresses | apps helper, 14 December 2026 (P3): the design asks for an address per user and per family; the owner may rename |
| Chat server name `matrix.<domain>` | apps helper, 14 December 2026 (P3): needs no delegation file on the bare domain; production may move it to the Flyp domain |
| Space mail stored in Stalwart's own database inside the space folder, not PostgreSQL | apps helper, 14 December 2026 (P3): keeps a space's mail inside the folder that will be encrypted |
| One Redis per space (Nextcloud cache and Paperless queue) | apps helper, 14 December 2026 (P3): no data shared between spaces |

## In the code

| What | Where |
|:--|:--|
| Settings, defaults and ranges | `deployment/apps/flyp_apps.py`, `SETTINGS`; listed in `deployment/apps/README.md` and `deployment/spaces/README.md` |
| Space names | `validate_space_name` (refuses with "A space name is 2 to 20 lower-case letters...", or "...is reserved") |
| The mail front's rules | `front_rules` (RCPT `allowRelaying`, routes `space-<name>`, `pipe`, `nowhere`), applied by `configure_front` through Stalwart's admin API |
| A space's mail | `configure_space_mail` (the domain's `allowRelaying` for split delivery), `space_mail_route` (own address local, everything else to `front`), `space_spam_rule` (no spam filter for Flyp senders from the flyp network) |
| Mail check between spaces | `mail_check`, run as `flyp_apps.py mail check <from> <to>`: sends through JMAP submission with a temporary app password made and removed by the recovery administrator, and fails unless the message reaches the recipient's Inbox |
| Synapse and MAS | `homeserver`, `mas_config`; compose `deployment/apps/chat/compose.yaml` |
| Bridges | `bridge_config`, `bridge_registration`, `telegram_keys` |
| Nextcloud apps, office, Recognize, sign-in | `NEXTCLOUD_APPS`, `configure_nextcloud` |
| Sign-in clients | `oidc_clients`, `ensure_clients` (the base's `new-oidc-client`) |
| The space template | `deployment/spaces/template/compose.yaml`; `deployment/spaces/new-space` |
| Memory report | `measure` |
| Tests | `tests/test_flyp_apps.py` |

Refusals people or senders see: `550 5.7.1 Relay not allowed` from the front (unknown address, outside recipient,
a sender outside the home network and the spaces, or a Flyp sender address from outside the spaces).

**What authentik provides (base part), and what is still asked of it:**

- Done by `new-oidc-client` on each `shared up` and `new-space`: confidential clients `flyp-chat` (redirect
  `https://account.<domain>/upstream/callback/01KCHAT0000000000000000000`) and per space `flyp-<space>-mail`,
  `-files` (`/apps/user_oidc/code`), `-docs` (`/accounts/oidc/authentik/login/callback/`), `-tasks`
  (`/auth/openid/authentik`), scopes openid, email, profile; issuer `https://auth.<domain>/application/o/<client>/`.
- Done by the base's `new-space-group` on each `new-space`, before the clients are made (`new-oidc-client` refuses
  a group that does not exist): the group `flyp-space-<space>` with the space's owners, every client of the space
  limited to it (`FLYP_SPACE_GROUP_PREFIX`, default `flyp-space-`), and the claim `flyp_space` holding the space's
  name on `flyp-<space>-mail`, so every member of a family space reaches the family mailbox (`FLYP_MAIL_CLAIM`,
  default `flyp_space`). An owner who is not yet an authentik user is reported by `new-space` and added by running
  it again once they exist.
- Still asked of the base (P3): test people `demo1` and `demo2`, so a whole sign-in can be tried.

## Mail checked on the test system, 14 December 2026

- From the home network: a space's address and plus-address delivered to that space; an unknown address, an outside
  address and a Flyp sender address all refused at RCPT with 550.
- Between spaces through JMAP submission (`mail check family demo1` and `mail check demo1 family`): delivered to the
  recipient's Inbox. Before the fix the sender's own Stalwart refused the other space's address ("mailbox does not
  exist"), and mail between spaces sent straight to the front landed in Junk.

## Checked on the FX processor (AVX, no AVX2), 14 December 2026

| Check | Result |
|:--|:--|
| Paperless-ngx 3.6.0 with AI on: two PDFs consumed, `document_llmindex rebuild` (Hugging Face `all-MiniLM-L6-v2`, sqlite-vec), similarity query, `document_create_classifier` | Works: index built in about 50 s, similar documents returned (scores 0.82 and 0.75), classifier trained. No crash. A Word file was refused: Paperless needs Tika and Gotenberg for office files, not set up |
| Recognize 13.2.1, native TensorFlow (`tensorflow.purejs` false): `recognize:classify` on Nextcloud's sample photos | Works: objects and landmarks tagged (Bird, Frog, Ape, Library, Food, Beach and others) in about 70 s for 9 images; no faces in the samples. It used the whole 2 GB limit of the background-jobs container while running |
| ONLYOFFICE Docs 10.0.0 converters (`x2t`): docx to pdf, ods to xlsx and pdf, odp to pptx, odt to docx | All five work |
| ONLYOFFICE through Nextcloud (`occ onlyoffice:documentserver --check`, both spaces) | "successfully connected": a signed conversion request from Nextcloud to the editor and back |

## Memory

Measured with `docker stats --no-stream` (`flyp_apps.py measure`) on the FX machine, 14 December 2026, idle after
set-up with a few test files. Docker's figure includes some page cache.

| Part | MB |
|:--|--:|
| A space (idle): Paperless 579, Nextcloud 124 to 131, Stalwart 96 to 108, Vikunja 33, WhatsApp bridge 8, Nextcloud background jobs 2 to 7, Redis 4 to 5 | 852 to 865 |
| Shared apps: ONLYOFFICE 363, mail front 130, Synapse 114, MAS 34 | 641 |
| The rest of the test system (base, web client, Coolify), for comparison | about 1 950 |

**Peaks:** Recognize used the whole 2 GB limit of a space's background-jobs container while it classified; Paperless
grows while it reads a document and loads the embedding model; ONLYOFFICE grows with every open document (the vendor
asks for 4 GB).

**How many spaces fit in 16 GB:** 16 GB less the rest of the system (about 2 GB) and the shared apps (0.6 GB) leaves
about 13.4 GB: **about 15 spaces idle**, or **about 10** keeping 4 GB free for one night-time Recognize run, Paperless
reading documents and a few documents open in ONLYOFFICE. Recognize runs inside each space's window
(`FLYP_SPACE_MAINTENANCE_HOUR`); with many spaces the windows should be staggered.

## SOPs and related guides

- The design: `flyp-design.md` (P6), "Locked spaces", "Unified Threaded Communication" and "In the code".
- No manual step for people yet; the administrator's steps are the checklist above. The Telegram keys (step 6) are
  the one step that needs a person.
