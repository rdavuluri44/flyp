# Decision log

What we decided and why, for anyone building a similar setup from scratch.
Newest first. Each entry: **decision**, **why**, and where it lives.

## 2026-12-18

### Anyone can host Flyp; the app checks hosts; moving is always the person's right (P6, P10)

- **Owner (18 December 2026):** "discussion finished, record it", after a discussion from 16 to 18 December 2026.
- **What:**
  - anyone can host Flyp, the way anyone can run a Matrix server: an organisation for its employees, a community for
    its residents, a family; the spaces are always private, whoever hosts; people are advised to bring their own
    domain;
  - Flyp does not vet hosts: the app checks each host against Flyp's signed list of genuine builds every time it
    connects, and only reports what it finds; it never refuses to connect;
  - Flyp's own family server reports honestly that its admin could read an open space, until it moves to sealed
    hardware;
  - a person may put services at several hosts on subdomains of their own domain; their home host holds the key and
    the threads;
  - moving is always the person's right: the whole space is exported encrypted, including key-trustee shares,
    recovery addresses, the legacy contact and any running legacy waiting period, and the old host deletes its copy;
  - devices: the app itself protects Flyp's data on every phone and tablet (key cancelled at the home host, cache
    cleared, duress deletes the key); MDMesh for people who bring de-Googled phones, each person the admin of their
    own phones; Apple's device management not used;
  - finance on Sure; account aggregation and peer lending later, not in the first release.
- **Why:** Flyp should work like Matrix, not like Google. Audit by login would make Flyp the one party able to see
  everything, and vetting every host without fail is more than Flyp can promise; a check each person's app runs
  shows them the facts. Sure was the only finance candidate that passed every check with Indian data.
- **Cost accepted with it:** hosts run Flyp's machine image as delivered; Flyp's code builds identically every time
  and a second machine checks it; a release signing key kept offline under an SOP.
- **Replaces:** "Flyp-vetted hosts with audit access" (16 December 2026) and "no subscribers, just a self-hosted
  stack" (13 December 2026).
- **Where (SOP, guide):** `docs/guides/flyp-design.md`, sections 2, 4 and 6; the signing-key SOP is written with P10.

## 2026-12-16

### UTC documents and paper mail into threads; the space's owners see their Paperless documents (P9)

- **Asked (16 December 2026, P9 sixth slice, server side only):** (a) the space's owners can see the documents the UTC
  files into the space's Paperless; (b) paper mail and other documents in Paperless come into the threads. Decided by
  the person running P9 for the owner ("don't wait on me"); each choice is in the owner's review queue. Screens are
  not built: what a person sees is agreed with the owner first (rule of 15 December 2026); a draft table of screen
  texts is in the owner's review queue.
- **What:** `flyp_api/utc/documents.py`, a loop per space in `flyp-utc` every `utc_documents_poll_seconds` (120; 30 to
  3600): documents modified since the last round become items (channel and kind `document`, source `paperless`; table
  `utc_documents`, migration `0006`, keeps the link and Paperless's facts); then the list of ids, so deleted documents
  leave. A document the UTC filed from a message stays that message's attachment. A document goes to the card of its
  correspondent (the one card of the same name or mail address, else a card of its own; never a guess between two),
  without a correspondent to Unsorted, where the person sets who it is from (`POST <space>/items/<id>/person`, refusal
  `utc_person_not_possible` for anything but a document; the hand choice wins over a later correspondent). Tags and
  document types file into existing subjects of the same name. Searchable (title and Paperless's text, cut at
  `utc_search_text_chars`; Unsorted included). Task suggestions read documents added in the last
  `utc_first_import_days` days; a task can be made from a document. In a family space only documents every owner may
  see in Paperless come in.
- **Owners' access (replaces the open question of review queue 37):** the group "Flyp space owners" in each space's
  Paperless, made by the worker with permissions to use documents (nothing about accounts, mail fetching or
  configuration); each owner's account joins it once it exists; UTC-filed documents stay unowned and are shared (view,
  change) with the group, also those filed before. Accounts are not made ahead of the first sign-in, because
  Paperless's sign-in (django-allauth, as configured by the apps part) does not adopt an existing account of the same
  name; Nextcloud's sign-in does, which is why the third slice makes Nextcloud accounts ahead. Alternatives: setting
  `PAPERLESS_SOCIAL_ACCOUNT_DEFAULT_GROUPS` in the apps part (a change to another pull request, and the group must
  exist before the first sign-in anyway); making each owner the documents' owner (a family space has two owners).
- **Polling, not Paperless's webhook:** the webhook needs a workflow made in every space's Paperless, a route into the
  API (the proxy does not route internal calls) or a second secret, and a poll is still needed for deletions and for
  rounds missed while the API was down.
- **Advisories checked (16 December 2026):** no new library or image; Paperless-ngx 3.6.0 is the version the apps
  part pins and checked (P3); this slice uses its public API.
- **Where (SOP, guide):** `docs/guides/unified-threaded-communication.md` ("Documents and paper mail"); register
  `docs/upstream-customizations.md` ("Paperless-ngx"); module README `modules/flyp-api/README.md`. No manual step for
  people, so no SOP (setting a person on an Unsorted document is the person's own choice in the app).

### UTC task suggestions on incoming messages: rules on the server, the person decides (P9)

- **Asked (16 December 2026, P9 fifth slice):** when a mail or chat message is taken in, decide whether it looks like
  a task and keep a suggestion on the item with the reason, a suggested title and due date; the person makes it
  (slice 4's call, pre-filled) or dismisses it, and a dismissed one stays dismissed. Rule-based, on the server only,
  English first. Decided by the person running P9 for the owner ("don't wait on me"); each choice is in the owner's
  review queue.
- **What:** `flyp_api/utc/suggest.py` reads each incoming message once at intake (`take_mail`, `take_chat`): a request
  with an action ("could you send", "please pay", "remind me", "don't forget"), or a bill or appointment together
  with a date; never one-time codes; newsletters and automated notices only with a bill and its date. Quoted reply text
  and signatures are cut; forwarded text is read. Dates (ISO, day-first numeric, month names, weekdays, "tomorrow",
  "next week", "in 3 days") are resolved against the received day in the space's time zone. Stored in
  `utc_item_suggestions` (migration `0005`): state (suggested, made, dismissed), kind, reason (the matched words),
  title, due day, and the task once made. Calls: items carry `suggestion`; `POST <space>/items/<id>/suggestion/dismiss`;
  `GET <space>/suggestions`; the task call marks the suggestion made. Settings `utc_suggest_tasks` (1) and
  `utc_suggest_days_ahead` (365); per space `suggest_tasks` and `time_zone` in `spaces.json`. Refusals
  `utc_suggestion_not_found`, `utc_suggestion_made`. The web client shows a bar "This looks like a task: make it?"
  with Make and Dismiss, and a "Suggested tasks" tab.
- **Why rules and not a model:** the privacy design keeps message text on the server; a model on the server would add a
  large new component to run, patch and size for a few hundred messages a day, and its mistakes are harder to explain
  to the person. Rules show their reason ("It says “could you book” and “by Friday”") and are easy to extend.
  Alternatives on record: a small local classifier later, trained on the person's own Make and Dismiss choices.
- **Conservative on purpose:** a date alone, a polite phrase ("please find attached") or a request inside a newsletter
  or automated notice gives no suggestion. Missed tasks can still be made by hand ("Make a task").
- **Not done:** items taken in before this slice are not read again (the index keeps their text without line breaks,
  so quotes could not be cut; mail taken in again fills them in); languages other than English; times on due dates.
- **Advisories checked (16 December 2026):** no new library or image (Python's own `zoneinfo`; the API image already
  has the time zone database; a fixed offset is used for zones without daylight saving when a machine has none).
- **Where (SOP, guide):** `docs/guides/unified-threaded-communication.md` ("Task suggestions"); module README
  `modules/flyp-api/README.md`; `deployment/web/utc_access.py` (copies `suggest_tasks` and `time_zone`). No manual step
  for people, so no SOP.

### UTC tasks from messages: into each space's Vikunja, through the UTC's own account and a token we write (P9)

- **Asked (16 December 2026, P9 fourth slice):** a mail or chat message becomes a task in the space's own Vikunja,
  linked both ways; the thread shows the task's title, due date and done state. Vikunja here has no password sign-in,
  so the UTC had no API token (review queue 39). The approach was decided by the person running P9 for the owner
  ("don't wait on me"); each choice is in the owner's review queue.
- **What:** `POST /api/utc/<space>/items/<id>/task` (`{title?, due?, again?}`) makes the task in the project "From
  messages" of the space's Vikunja: the title is the mail's subject or the chat message's first line unless typed, the
  description a capped excerpt (`utc_task_excerpt_chars`), who sent it, when, and a link back to the thread in the
  web client. The index keeps the link (table `utc_item_tasks`, migration `0004`) with the task's last known title,
  due date and done state; an opened thread reads them again after `utc_task_cache_seconds`. One task per message
  unless another is asked for (the item's row is locked while the task is made). Refusals: `utc_tasks_unavailable`,
  `utc_task_not_possible`, `utc_task_title_invalid`, `utc_task_due_invalid`, `utc_tasks_unreachable`, and
  `utc_not_found` for an item not in the space. The web client has "Make a task" on each message and task chips in
  the thread; a task's link back (`/?utc=<space>&item=<id>`) opens the message's thread.
- **Access, why this way:** Vikunja 2.8 issues API tokens only to a signed-in person, and its sessions need a browser
  sign-in through authentik. Options: (a) the UTC's own account made with Vikunja's command line and its token
  written into Vikunja's token table the way Vikunja stores one (chosen); (b) a token issued by an owner in Vikunja's
  screens and handed to the server (a manual step per space and owner, and a family space has two owners);
  (c) a local password sign-in for a service account (needs password sign-in switched on for the whole Vikunja,
  which the apps part turned off on purpose); (d) Vikunja's "bot" users (they need an owner account that is signed
  in). (a) needs no person and no change to how people sign in; its cost is reliance on Vikunja's internal table, kept
  in the register of our changes to upstream apps with the upgrade action "re-check".
- **Token:** least privilege for what the UTC does (keys from `GET /api/v1/routes`): read and make projects, share a
  project, look a user up, make and read tasks. Five years' expiry (Vikunja requires one; the token never leaves the
  server and is replaced whenever Vikunja refuses it, so a short life would only add an outage). Kept in the secret
  store as `tasks-token` (root, 0400), copied for the API's container user.
- **Sharing:** the project belongs to `flyp-utc` and is shared with write permission with each owner who has a
  Vikunja account (made at their first sign-in through authentik): by `utc_access.py` (owner found by authentik
  subject, else username) and by the API when a task is made (username, through Vikunja's user search).
- **Not in this slice:** detecting tasks in incoming messages by themselves (next step: a suggestion the person
  confirms).
- **Advisories checked (16 December 2026):** no new library or image. Vikunja 2.8.0 is the version the apps part pins
  and checked (P3); this slice calls its API and writes one table row.
- **Where (SOP, guide):** `docs/guides/unified-threaded-communication.md` ("Tasks from messages"); register
  `docs/upstream-customizations.md` ("Vikunja"); module README `modules/flyp-api/README.md`; `deployment/web/README.md`.

## 2026-12-15

### UTC search and attachments as links: PostgreSQL full-text search; files into the space's Nextcloud and Paperless (P9)

- **Asked (15 December 2026, P9 third slice):** search across a space's threads (subject, people, message text), per
  space only, in the database the UTC index already uses; attachments arriving by mail or chat stored in the space's
  own Nextcloud (photos, in a folder Memories reads) or Paperless-ngx (documents), the item keeping only a link and
  basic metadata, idempotent on re-intake. The owner's word: take the agent's recommendation and put each choice in
  the review queue.
- **Search, what:** `GET /api/utc/<space>/search?q=` returns people, subjects and messages of that one space. On
  PostgreSQL a generated `tsvector` column over the subject line, sender, preview and a search-only text (`body`,
  up to `utc_search_text_chars`), with the `simple` configuration (no stemming) and a GIN index; every word must
  match as a prefix; best match first. Junk and blocked people's messages are left out; Requests are in. The text is
  never shown and never logged.
- **Search, why PostgreSQL full-text search (choosing a tool, point 1 "already covered"):** the index already lives
  in PostgreSQL 18, which has full-text search with GIN indexes built in: nothing new to run, back up, secure or keep
  in step with the index, and a search is one query with the space's name in its `WHERE`, so it cannot reach another
  space. **Alternatives on record:** a search service such as Meilisearch or Typesense (better typo tolerance, but a
  new service and a second copy of the text to keep in step and per-space keys to manage); `pg_trgm` trigram search
  (typo tolerant, larger index; can be added to the same table later); asking each source at search time (Stalwart's
  JMAP text filter, Synapse's `/search`), rejected because Synapse cannot search encrypted rooms and mail and chat
  would not rank together. `simple` rather than a language configuration because names, addresses and mixed Indian
  and English text must match as written.
- **Attachments, what:** mail attachments (RFC 8621 `attachments`, without inline layout images that have a
  Content-ID) and Matrix media messages (`m.image`, `m.video`, `m.audio`, `m.file`, plain or encrypted; the
  encryption worker now hands on the media address and the file key) are noted on their item. The worker files them
  every `utc_attachment_poll_seconds`, only for items in threads (known people, own messages): photos and videos to
  Nextcloud `Photos/From messages/<year>/<month>/`, PDF and plain text to Paperless, the rest to Nextcloud
  `Documents/From messages/<year>/<month>/`. The row keeps the name, type, size, state and a link; the way back to
  the original (blob id, media address, file key) is cleared once done. Larger than `utc_attachment_max_mb`: left in
  its source. Five failed tries: given up, original left in place.
- **Idempotent:** one row per item and part (unique); a Nextcloud name carrying a fingerprint of the message and
  part (`beach (1a2b3c4d).png`), so filing again writes nothing new; Paperless asked for a document with the same
  checksum before uploading, and a "duplicate" refusal resolved the same way.
- **Access (deployment):** `utc_access.py` makes, if missing, the Nextcloud account files go into (the owner's own in
  a person's space; the space's own in a family space, plus the owners', since the family folders are shared with
  them) with a random password nobody keeps, and issues an app password "Flyp UTC"; Nextcloud's sign-in app adopts
  such an account at the person's first sign-in through authentik (its default). Paperless is reached with the space's
  administrator secret; filed documents are made unowned (the space's). Both apps are called on the internal network
  under their public name (their trusted-host lists).
- **Owner choices (defaults now, in the review queue):** PostgreSQL full-text search; the search text kept in the index
  (up to 20,000 characters, 0 switches it off); Junk left out of search; the owner's own Nextcloud account made ahead
  of the first sign-in; the family's own account with shared folders; PDF and plain text to Paperless, office files to
  Nextcloud (Paperless here has no Tika to read office files); unowned Paperless documents; 25 MB limit; inline images
  skipped. Tasks from messages (Vikunja) are not in this slice.
- **Advisories checked (15 December 2026):** no new library or image. PostgreSQL 18.7, Nextcloud 35.0.4,
  Paperless-ngx 3.6.0 and cryptography 51.0.1 are those already pinned and checked by P3 and P9; this slice adds no
  version.
- **Where (SOP, guide):** `docs/guides/unified-threaded-communication.md` ("Search", "Attachments as links");
  module README `modules/flyp-api/README.md`; `deployment/web/README.md`.

## 2026-12-14

### Python 3.14.11 for the repository tools (P4)

- **Owner (14 December 2026):** "dont wait on me, push this as fast as you can", during P3; P4 covers keeping the
  tools' Python current and the daily watch clean.
- **What:** the checks and the daily watch run on CPython 3.14.11 instead of 3.14.10; the watch records 3.15.3 as
  reviewed (not taken up: 3.15 is a new feature line, the tools need nothing from it).
- **Why:** 3.14.11 (8 December 2026) is a patch release on the line we run and includes security fixes; the watch
  had failed daily since 9 December on the unreviewed 3.15.3.
- **Advisories checked (14 December 2026):** OSV shows nothing open for 3.14.11; CVE-2026-124249 as before.
- **Where (SOP, guide):** `docs/guides/operations-open-source.md`, `docs/sop/upstream-watch.md`.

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
  memory per locked space (P6). The finance choice was made on 18 December 2026: Sure (see above).
- **Where (SOP, guide):** `docs/guides/flyp-design.md`.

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

### UTC reads end-to-end encrypted Matrix rooms: a Node.js encryption worker as the space's device (P9)

- **Asked (14 December 2026, P9 second slice):** let UTC read end-to-end encrypted Matrix rooms on the server, with
  matrix-js-sdk 45.2.0 and matrix-sdk-crypto-wasm 19.2.0, as the space's own server-side Matrix device; replies to
  encrypted rooms encrypted by the same worker.
- **What:** a small Node.js worker, `modules/utc-matrix-crypto` (container `flyp-utc-crypto`), is each space's only
  Matrix device on the server. It syncs, decrypts, and hands clear text and metadata to the Flyp API's intake
  (`POST /internal/utc/<space>/chat`, internal network only, internal secret, refused through the proxy), in the shape
  of a Matrix sync so the index takes it in with the same rules as before. Replies and joins go from the API to the
  worker (`/v1/spaces/<space>/send`, `/join`), which encrypts where the room is. A message whose key comes late is
  first shown as waiting and becomes readable when the key arrives. The Python worker no longer syncs Matrix for a
  space served by the encryption worker. Message text is never logged; matrix-js-sdk's debug logging is switched off.
- **Trust:** the device uploads its own keys, verifies nobody and cross-signs nothing (the server holds no
  cross-signing keys; verification stays with the owner in their own Matrix app). It encrypts to all devices of the
  room's members, like Element. It asks the owner's other devices for missing room keys (matrix-js-sdk turns room key
  requests off for Element; we turn them on for this device); they answer only once the owner verifies it.
- **Crypto store:** matrix-js-sdk keeps the Rust crypto store only in IndexedDB, which Node.js lacks. The worker runs
  it on fake-indexeddb in memory and writes each space's databases to one file (mode 600, folder 700) within half a
  second of every change; the values are encrypted by the Rust store with a per-space store key kept as a separate
  secret. Tested: after a restart the device has the same identity keys. **Alternative on record:**
  matrix-js-sdk's in-memory store with a new device at every start (loses every room key: rejected); our own
  IndexedDB on SQLite (more code to carry); matrix-bot-sdk with the Rust crypto for Node.js (native bindings, not on
  the tool check's list).
- **Owner choices (defaults now):**
  1. **The family space's chat device:** the family space gets its own Matrix account, named after the space like
     its mailbox (`@family:<server>` for `family@<domain>`), registered without a sign-in link or password, with one
     device in the worker. Its owners invite it to family rooms; the owners are known in the family space, so their
     invitations are joined at once. Why: one device per space, and neither owner's own account can stand for both
     (it would read only that owner's rooms and mix one person's chats into the family's). Refused if an authentik
     person has the space's name (the Matrix Authentication Service would otherwise refuse that person's sign-in).
     Alternatives: a device on each owner's account taking in only rooms shared with the family account; or no chat
     for family spaces.
  2. **fake-indexeddb** has one main maintainer (4 other contributors in six months): the maintenance point is not
     cleanly met, as with the JMAP and WebAuthn libraries. Alternative: our own IndexedDB-on-SQLite layer.
  3. **matrix-sdk-crypto-wasm 19.2.0 instead of the 18.9.2 matrix-js-sdk 45.2.0 asks for**, raised by an npm
     override as the brief asked; 19.x changes only APIs we do not call (QR login, room key bundles); unit tests and the
     end-to-end check pass on 19.2.0. Alternative: stay on 18.9.2 until matrix-js-sdk 45.3.0 (which moves to 19.x).
- **Limits:** messages sent before the device existed, and from apps that share keys only with cross-signed devices,
  stay unreadable until the owner verifies the device, and the device cannot answer an interactive verification yet;
  no key backup; a crash within half a second of a key change can lose that change; the store is on the machine, not
  yet inside the locked space.
- **Advisories checked (14 December 2026, GitHub and OSV):** none open for matrix-js-sdk 45.2.0 (newest,
  GHSA-jx97-gwvc-pfxx, low, fixed 45.1.0), matrix-sdk-crypto-wasm 19.2.0 (none published), fake-indexeddb 6.2.9,
  loglevel 1.9.2, or any of the 18 production packages in the lock file (OSV batch; `npm audit`: 0).
- **Where (SOP, guide):** `docs/guides/unified-threaded-communication.md`; module README
  `modules/utc-matrix-crypto/README.md`.

### Unified Threaded Communication, first slice: an index on the server, our own thin clients (P9)

- **Owner (14 December 2026):** "continue with UTC"; the design guide's "Unified Threaded Communication" (threads by
  contact and by subject on the server, one screener for every channel, replies the way the item came).
- **What:** the UTC index lives in the Flyp API's database (people, identities, subjects, tags, Matrix rooms, items
  that link to the original in its own tool, taking-in cursors), one index per space. A worker container from the
  same image takes in each space's mail over JMAP (a short poll, setting `utc_mail_poll_seconds`) and, for a person's
  own space, Matrix chat through the space's own Matrix device (a token issued by the Matrix Authentication Service
  for the owner, kept in the secret store). Chats bridged from WhatsApp and Telegram keep their channel. The
  screener files each item into the person's thread, Requests, Junk (Stalwart's own verdict) or nowhere (blocked);
  blocking a person blocks every identity on their card. Replies go out by JMAP submission or Matrix send.
- **Why:** the design asks for the work on the server with thin apps; keeping each message in its own tool and only
  a link and a preview in the index means nothing is copied twice and each tool stays the record.
- **Tools:** our own thin JMAP and Matrix clients on HTTPX 0.29.0 (BSD-3-Clause, two active maintainers, released
  26 November 2026), as the web client tool check of 14 December 2026 recommended for JMAP (no Python JMAP library met
  the maintenance point; jmapc is GPL-3.0). For Matrix on the server: **matrix-nio fails "actively maintained"** (no
  release or commit since 23 July 2026) and the Rust SDK's crypto has no published Python package, so encrypted
  rooms are not read in this slice; their messages show as "not readable in this version". Alternative on record:
  a small Node.js worker with matrix-bot-sdk and the Rust crypto for Node.js, or our own bindings to the Rust crypto.
- **Choices left to the owner (defaults now):** writing to someone first makes them known; the address book's
  addresses count as known; linking suggestions by equal names; the UTC reaches a mailbox as the space mail server's
  administrator acting as the mailbox (Stalwart refuses passwords and app passwords for mailboxes signed in through
  authentik; a narrower service access is to be revisited); a Flyp user's spaces are those whose owners list their
  Flyp name, until the Flyp name is tied to the authentik account.
- **Advisories checked (14 December 2026, OSV):** none open for httpx 0.29.0, httpcore 1.0.9, h11 0.16.0,
  anyio 4.16.0, certifi 2026.11.20, idna 3.22.
- **Where (SOP, guide):** `docs/guides/unified-threaded-communication.md`.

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
### Alerts reach the admin in a chat room until there is internet mail (P3)

- **Asked (14 December 2026, owner's main session for P3):** monitoring alerts must reach the admin; with no internet
  mail yet, deliver them to a Matrix room on Flyp's own Synapse, serious ones at once and the rest as a daily
  summary, as the working agreements' "Alerts reach the right person" asks.
- **What:** Grafana's alerting imports the rules of `prometheus/rules.yml` (one rule file, through Grafana's
  Prometheus conversion API) and sends every alert by webhook to `flyp-alert-relay`, a small relay of our own
  (Python standard library, on the official Python image the Flyp API already uses). The relay posts `critical`
  alerts at once and on resolution, the rest in a daily summary (sent even when empty, so its absence shows a
  fault), keeps every message on disk while chat is down and reports the outage when chat is back. It posts as
  `flyp-alerts`, made with the Matrix Authentication Service's `mas-cli`, into the unencrypted room "Flyp alerts",
  whose people are the alert group's members (a setting). Until mail exists the fallback is Grafana's page.
- **Why our own relay:** no maintained relay does the daily summary, the outbox across a chat outage and the room's
  members from a setting; Grafana's own contact points have no Matrix integration and cannot batch a day. The relay
  is about 500 lines with unit tests and adds no new image or dependency.
- **Alternative on record:** metio/matrix-alertmanager-receiver (GPL-3.0, Go; release 2026.12.9 of 9 December 2026,
  not archived, no published advisories, checked 14 December 2026 on GitHub): posts Alertmanager-format webhooks
  to Matrix at once, but has no daily summary or outbox, so we would still need code around it and one more image to
  pin and copy. jaywink/matrix-alertmanager (MIT, Node.js; no release since v0.10.0) set aside for the same reasons.
  Prometheus Alertmanager instead of Grafana's alerting: set aside to keep one alerting place (Grafana) as asked.
- **Unencrypted room:** the relay holds no device keys; the texts carry no secrets (the relay hides anything that
  looks like one) and stay on Flyp's own server with federation off.
- **Advisories checked (14 December 2026):** Grafana 13.4.0 and CPython 3.14.10 as recorded in the open-source list;
  nothing new is pinned.
- **Where (SOP, guide):** `docs/guides/operations-test-system.md`.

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
