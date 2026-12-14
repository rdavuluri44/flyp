# Unified Threaded Communication (UTC)

## What it is for, and who uses it

Every form of a person's communication in one place, threaded **by contact and by subject**, done on the server
(design guide, "Unified Threaded Communication"). This guide covers P9: mail and Matrix chat (including chats bridged
from WhatsApp and Telegram), the screener, subjects and tags, replies, the web screens, and (second slice) reading
and answering **end-to-end encrypted** Matrix rooms through the space's own encrypting Matrix device.

- **A person using Flyp** reads their threads, accepts or blocks new senders, ties a contact's addresses and chat
  accounts together, files messages into subjects and replies, in the web client.
- **The server's administrator** gives the UTC service its access to each space's mail and chat when a space is made
  (one script), and watches the three containers (`flyp-api`, `flyp-utc`, `flyp-utc-crypto`). They never see message
  content: the index lives in the space's data, and logs carry counts only.
- **A space's owner** may verify the space's Matrix device ("Flyp UTC", device `FLYPUTC<SPACE>`) from their own
  Matrix app; only then do their other devices pass it the keys of messages sent before it existed.

Each message stays in its own tool (mail in the space's Stalwart, chat in Matrix). The UTC index holds people,
their identities, subjects, tags and a link to every item with its sender, channel, time and a short preview.

## Setting it up from scratch

On a test system where the base (proxy, PostgreSQL, authentik), the apps (spaces with Stalwart, Synapse with the
Matrix Authentication Service, the bridges) and the Flyp API run:

1. Deploy the web part from the branch to test: `sudo deployment/web/deploy.sh` (see `deployment/web/README.md`).
   Among its steps it runs `deployment/web/utc_access.py`, which for every space made by `new-space`:
   - copies the space mail server's administrator secret for the API's container user (mail access);
   - for a person's own space, registers its owner in the Matrix Authentication Service, linked to their authentik
     account, and issues the space's Matrix device token once (`FLYPUTC<SPACE>`), kept in the secret store;
   - for a family space, registers the space's own Matrix account `@<space>:<server>` (no sign-in link, no password;
     refused if an authentik person has that name) and issues its device token the same way;
   - makes each space's crypto store key once (`crypto-key`, 32 random bytes, never replaced);
   - writes `spaces.json` (names, addresses, paths, the encryption worker's address; no secrets).
   It prints one line per space: `mail ready; chat …`. `deploy.sh` also makes the internal secret (`utc-internal`)
   shared by the API and the encryption worker, and the crypto store folder (`utc-crypto`, mode 700).
2. Check that `flyp-utc` runs and its log shows `utc_worker_started` and `utc_taken_in` lines, and that
   `flyp-utc-crypto` is healthy and logs `utc_crypto_syncing` for each space (`store: new` the first time, `restored`
   after).
3. For the end-to-end check: deploy with `FLYP_UTC_TEST_PEOPLE=demo2` (a chat token for the test person) and run
   `sudo deployment/web/e2e-utc.sh`.
4. A new space later: run `deploy.sh` again (or `utc_access.py` and restart `flyp-api` and `flyp-utc`).

## The workflow

### Taking in (on the server)

1. **Mail.** For each space the worker asks the space's mail server over JMAP for changes since it last looked
   (`Email/changes`), every `utc_mail_poll_seconds`. The first time, it takes in the last `utc_first_import_days`
   days. Drafts are skipped. Mail sent from the space counts as outgoing and belongs to the thread of its first
   recipient. Removed mail leaves the index.
2. **Chat.** The encryption worker (`flyp-utc-crypto`) syncs Matrix as the space's own device (matrix-js-sdk with
   the Rust crypto; each sync waits up to `utc_chat_wait_seconds`). It hands every new message, membership change and
   invitation to the API's intake over the internal network, in the shape of a Matrix sync, and the index takes them
   in with the same rules as before. Messages in rooms become items. A sender whose Matrix account belongs to a bridge
   (`@wa_<space>_…`, `@tg_<space>_…`) is a WhatsApp or Telegram identity, and the room's items carry that channel.
   The bridges' own bots are ignored; a bridge bot's invitation (a new bridged chat) is joined. (A space without the
   worker in `spaces.json` is synced by `flyp-utc` directly, unencrypted rooms only.)
3. **Encrypted rooms.** The worker decrypts each message with the room keys other devices shared with the space's
   device, and hands on the clear text, marked as encrypted; the item reads like any other. A message whose key has
   not arrived after `utc_crypto_decrypt_wait_seconds` is handed on as "Encrypted message: its key has not reached
   this space yet"; when the key arrives later, the same item becomes readable. The device asks the owner's other
   devices for missing keys (room key requests); they answer only once the owner has verified the device. Messages
   sent before the device existed stay unreadable unless they do.
4. **The crypto store** (the device's identity keys, sessions and room keys) is one file per space on the machine
   (`<secrets>/web/utc-crypto/<space>.store`, mode 600, folder mode 700), its contents encrypted with the space's
   store key. It is written within `utc_crypto_store_write_ms` of every change and read back at start, so the device
   keeps its identity across restarts.
5. **A family space** has its own Matrix account (`@<space>:<server>`) and device. Its owners invite it to the family
   rooms; their invitations are joined at once (the owners are known in the family space), anyone else's wait in
   Requests.

### The screener (one for every channel)

1. Every sender is an **identity** (a mail address, a Matrix account, a WhatsApp or Telegram account) on a
   **contact card** (a person). A new identity starts as its own card.
2. An incoming item goes to:
   - nowhere visible (`blocked`) if its person is blocked;
   - **Junk** if the mail server judged it spam (it sits in the Junk mailbox or has `$junk`);
   - the person's **thread** if the person is known;
   - **Requests** otherwise.
3. A person becomes **known** when the user accepts them, files them into a subject from Requests, writes to them
   first, marks one of their messages "Not junk", or has their mail address in the space's address book.
4. A chat invitation from an unknown account waits in Requests; accepting the person joins the room. An invitation
   from a known person is joined at once.
5. **Blocking** a person blocks every identity on their card, on every channel, now and later. Unblocking returns
   them to Requests.
6. Junk items leave the index after `utc_junk_days`; the mail itself stays in the mail server's Junk mailbox.

### Threads, the contact card and subjects (web client, after sign-in)

1. **By contact:** one thread per person, newest first, with every channel they used. Opening it shows mail and
   chat items together in order, each with its sender, channel and time.
2. **Contact card** (in a person's thread): rename; the person's identities; "Maybe the same person" suggestions
   (another card with the same name on any channel) with **Same person: link**; **Add** a mail address, phone
   number or chat account; **Not this person** splits an identity off again; **Block on every channel**. Linking
   cards merges their threads; blocked wins over known.
3. **By subject:** the user adds any item to a subject ("Add to subject"); a subject collects items from several
   people and channels, each keeping its sender. From Requests, **File** accepts the person and files their waiting
   items into a subject. Items can also carry free tags.
4. **Requests:** Accept, File (into a subject), Block. **Junk:** Not junk.

### Replies go back the way the item came

1. **Reply** on an item opens the reply box, which says how it will travel ("by mail to …", "in the same WhatsApp
   chat").
2. Mail: a new message from the space's address to the item's correspondent, `Re:` subject, `In-Reply-To` the
   original, created in Drafts and submitted over JMAP; on success it moves to Sent.
3. Chat: a Matrix message in the same room, marked as a reply to the original event, sent by the encryption worker
   (the API asks it over the internal network). In an encrypted room it is encrypted to every device of the room's
   members (verified or not, as Element does). In a bridged room the bridge carries it to WhatsApp or Telegram.
4. The reply appears in the thread at once (and in the subjects of the item it answers).

### Exceptions

- **A source is down** (mail server or Synapse): the worker logs `utc_source_failed` with the error's kind, waits
  (5 s, 15 s, 1 min, then 5 min) and tries again; the index keeps what it had. A reply then fails with
  `utc_source_unavailable`, and nothing is shown as sent.
- **The Matrix token stops working:** `utc_source_failed` with code `M_UNKNOWN_TOKEN`; run `utc_access.py` again,
  which issues a new one when the stored one is refused (for the same device, so the crypto store still fits).
- **The encryption worker is down or still starting:** a chat reply fails with `utc_source_unavailable` (the worker
  answered `utc_crypto_not_ready` or did not answer); nothing is shown as sent. Events not yet handed on are handed on
  after it starts again (it reads the last `utc_crypto_initial_sync_limit` events of each room; the index ignores
  what it already has).
- **The intake refuses or the API restarts:** the worker logs `utc_intake_failed` with the code, keeps the events
  and tries again after 5 seconds.
- **The crypto store is lost or its key changed:** the device cannot open its store (`utc_source_failed`). Remove the
  space's store file and the device in the Matrix Authentication Service, then run `utc_access.py`: a new device
  starts with a new identity, and earlier encrypted messages stay unreadable to it.
- **A JMAP state is too old** (`cannotCalculateChanges`): the worker starts that space again from the first-import
  window.

## The rules (logic)

| Rule | Decided |
|:--|:--|
| Every form of communication threaded by contact and subject, on the server; each source stays in its own tool, the index links to it | owner, design (13 and 14 December 2026) |
| One screener for every channel: known contacts to their threads, unknown senders to Requests, spam to Junk; blocking blocks every linked channel; Matrix invitations from unknown accounts to Requests | owner, design (14 December 2026) |
| A reply goes back the way the item came | owner, design (14 December 2026) |
| Mail spam is Stalwart's own verdict (Junk mailbox or `$junk`) | owner, design (14 December 2026) |
| On the server the space has its own Matrix device; the JMAP client is our own thin client in the API | web client tool check, 14 December 2026 (P9 brief) |
| Writing to someone first makes them known | UTC helper, 14 December 2026 (P9): answers to one's own message should not wait in Requests; the owner may change it |
| The address book's mail addresses count as known | UTC helper, 14 December 2026 (P9): contacts live in Stalwart (design) |
| Suggestions for linking are cards with the same name (letters and digits, any case) | UTC helper, 14 December 2026 (P9): the simplest useful match; the user always confirms |
| ~~End-to-end encrypted rooms are shown as unreadable items in this slice~~ (replaced 14 December 2026 by the next row) | UTC helper, 14 December 2026 (P9): matrix-nio fails "actively maintained"; the Rust crypto has no Python package |
| Encrypted rooms are read and answered by a Node.js encryption worker (matrix-js-sdk 45.2.0 with matrix-sdk-crypto-wasm 19.2.0), the space's only Matrix device on the server; it hands clear text to the API's intake on the internal network | P9 second-slice brief, 14 December 2026 (read encrypted rooms on the server with these tools); the web client tool check of the same day |
| The space's device verifies nobody and cross-signs nothing; it encrypts to all devices of the room's members; it asks the owner's other devices for missing keys | UTC helper, 14 December 2026 (P9): the design gives the server no cross-signing keys; verification stays with the owner in their own Matrix app |
| The crypto store lives in memory (fake-indexeddb) and is written to one file per space after every change, encrypted by the Rust store with a per-space key | UTC helper, 14 December 2026 (P9): matrix-js-sdk keeps its crypto store only in IndexedDB; Node.js has none |
| A family space has its own Matrix account and device, named after the space like its mailbox; its owners are known in it | UTC helper, 14 December 2026 (P9): one device per space; neither owner's own account can stand for both; the owner may change it (see the decision log) |
| The UTC reaches a space's mailbox as the mail server's administrator acting as the mailbox | UTC helper, 14 December 2026 (P9): with sign-in through authentik, Stalwart refuses passwords and app passwords for the mailbox; see "Known limits" |
| A Flyp user's spaces are those whose owners list their Flyp name | UTC helper, 14 December 2026 (P9): until the Flyp name is tied to the authentik account |
| One UTC index per space, stored in the Flyp API's database with the space's name on every row | UTC helper, 14 December 2026 (P9): sharing between spaces comes later; per-space encryption of the index comes with the locked spaces |

## In the code

| What | Where |
|:--|:--|
| Tables | `modules/flyp-api/flyp_api/models.py` (`UtcPerson`, `UtcIdentity`, `UtcSubject`, `UtcRoom`, `UtcItem`, `UtcItemSubject`, `UtcItemTag`, `UtcCursor`); migration `0002_utc_index.py` |
| Screener, identities, linking, suggestions | `flyp_api/utc/index.py` (`folder_for`, `identity`, `put_item`, `refile`, `take_mail`, `take_chat`, `take_invite`, `accept`, `block`, `link`, `suggestions`, `empty_junk`) |
| Taking in | `flyp_api/utc/worker.py` (`mail_once`, `chat_once`, `take_rooms`), run as `python -m flyp_api.utc.worker` in `flyp-utc` |
| Encrypted chat | `modules/utc-matrix-crypto` (`flyp-utc-crypto`): `src/device.mjs` (the space's device), `src/handoff.mjs` (what is handed on), `src/store.mjs` (the crypto store on disk), `src/server.mjs` (send and join for the API); the intake `flyp_api/utc/intake.py`; `WorkerMatrix` in `flyp_api/utc/matrix.py` |
| JMAP and Matrix clients | `flyp_api/utc/jmap.py`, `flyp_api/utc/matrix.py` (httpx) |
| Spaces and their sources | `flyp_api/utc/spaces.py` (`spaces.json`), written by `deployment/web/utc_access.py` |
| Calls and refusals | `flyp_api/utc/routes.py` |
| Web screens | `modules/web/src/lib/Utc.svelte`, `modules/web/src/lib/utc.ts` |
| Tests | `modules/flyp-api/tests/test_utc.py` (with `utc_fakes.py`), `test_utc_intake.py`, `modules/utc-matrix-crypto/test/`, `modules/web/src/lib/utc.test.ts`, end to end `modules/flyp-api/tests/e2e_utc.py` with demo2's encrypting client `modules/utc-matrix-crypto/e2e/person.mjs` |

**Calls** (all under `/api/utc`, signed in; `<space>` is one of the user's spaces): `GET spaces`;
`GET <space>/threads/contacts`, `/threads/subjects`, `/requests`, `/junk`, `/subjects`, `/counts`;
`GET <space>/people/<id>`, `/people/<id>/items`, `/subjects/<id>/items`; `POST <space>/people/<id>/accept`, `/block`,
`/unblock`, `/file` (`{name}`), `/link` (`{person_id}` or `{identity_id}`), `/identities` (`{kind, value}`);
`PUT <space>/people/<id>` (`{name}`); `POST <space>/identities/<id>/unlink`; `POST <space>/subjects` (`{name}`);
`POST <space>/items/<id>/subjects` (`{name}`), `DELETE …/subjects/<subject id>`; `POST <space>/items/<id>/tags`
(`{tag}`), `DELETE …/tags/<tag>`; `POST <space>/items/<id>/not-junk`; `POST <space>/items/<id>/reply` (`{text}`).

**Internal calls** (internal network only; the proxy does not route `/internal`, a request carrying
`X-Forwarded-For` is refused, and both sides check the internal secret `utc-internal` in constant time):
`POST /internal/utc/<space>/chat` on the API (the worker hands on `{"rooms": {"join", "invite", "leave"}}`; answer
`{count, join}`: the rooms the worker joins); `POST /v1/spaces/<space>/send` (`{room_id, text, reply_to}`, answer
`{event_id}`) and `POST /v1/spaces/<space>/join` (`{room_id}`) on the worker; `GET /health` on the worker (each
space's state).

**Refusal codes** (JSON `{"error": "<code>"}`):

| Code | Status | When |
|:--|:--|:--|
| `utc_unknown_space` | 404 | The space does not exist or the user is not one of its owners |
| `utc_not_found` | 404 | No such person, item, subject or identity in this space |
| `utc_name_invalid` | 400 | An empty subject, tag or contact name |
| `utc_identity_invalid` | 400 | An added identity that is not a mail address, phone number or chat account of the right shape |
| `utc_person_blocked` | 409 | Accepting, filing or replying to a blocked person |
| `utc_reply_empty` | 400 | A reply with no text |
| `utc_reply_too_long` | 400 | A reply longer than `utc_reply_max_chars` |
| `utc_reply_not_possible` | 409 | The item cannot be answered (an invitation, an encrypted message, a source the space does not have) |
| `utc_source_unavailable` | 502 | The mail server, Matrix or the encryption worker refused or did not answer; nothing was sent |
| `utc_intake_refused` | 401 | Intake: no or wrong internal secret, or the request came through the proxy |
| `utc_intake_invalid` | 400 | Intake: the body is not JSON of the right shape, or larger than 8 MB |
| `utc_crypto_refused` | 401 | Worker: no or wrong internal secret, or the request came through a proxy |
| `utc_crypto_not_found` | 404 | Worker: no such call |
| `utc_crypto_unknown_space` | 404 | Worker: the space has no device in this worker |
| `utc_crypto_bad_request` | 400 | Worker: not a room id, an empty or too long text (over 100000 characters), or a reply-to that is not an event id |
| `utc_crypto_not_ready` | 503 | Worker: the space's device is still starting or its sync failed |
| `utc_crypto_matrix_failed` | 502 | Worker: Synapse refused the send or join |
| `utc_crypto_failed` | 500 | Worker: an unexpected error (logged with its kind) |
| `space_closed_by_duress` | 409 | The user's space was closed by the duress PIN (see the sign-in guide) |

**Settings** (default and range in `flyp_api/settings.py`; set in the deployment's environment until the admin
screen exists; a value out of range stops the service at start):

| Setting | Default | Range | Who may change it |
|:--|:--|:--|:--|
| `utc_mail_poll_seconds` | 30 | 5 to 600 seconds | the server's admin |
| `utc_chat_wait_seconds` | 30 | 5 to 120 seconds | the server's admin |
| `utc_first_import_days` | 30 | 1 to 365 days | the server's admin |
| `utc_preview_chars` | 200 | 80 to 500 characters | the server's admin |
| `utc_junk_days` | 30 | 7 to 365 days | the server's admin (later each user) |
| `utc_reply_max_chars` | 10000 | 500 to 100000 characters | the server's admin |
| `utc_crypto_initial_sync_limit` | 20 | 1 to 100 events per room | the server's admin |
| `utc_crypto_decrypt_wait_seconds` | 10 | 1 to 60 seconds | the server's admin |
| `utc_crypto_store_write_ms` | 500 | 100 to 5000 milliseconds | the server's admin |

The last three belong to the encryption worker (`modules/utc-matrix-crypto/src/settings.mjs`, same rules: a value out
of range stops it at start); it also reads `utc_chat_wait_seconds`.

**Logs** (`flyp-utc` and `flyp-api`): `utc_worker_started`, `utc_taken_in` (space, source, count),
`utc_source_failed` (space, source, error kind), `utc_join_failed`, `utc_person_accepted`, `utc_person_blocked`,
`utc_identity_linked`, `utc_reply_sent`, `utc_reply_failed`; `flyp-utc-crypto`: `utc_crypto_started`,
`utc_crypto_syncing` (space, store new or restored), `utc_handed_on` (space, count), `utc_intake_failed` (code),
`utc_crypto_sent`, `utc_join_failed`, `utc_source_failed`, `utc_crypto_store_failed`. Never a sender, subject or text;
matrix-js-sdk's own debug and info lines (which name rooms and events) are switched off.

## Known limits of this slice

- **Mail between spaces over JMAP is refused by the sender's own mail server on the test system** (all spaces share
  one mail domain, so another space's address is looked up locally: "Mailbox does not exist"). A UTC reply to
  another space is therefore stored in Sent but not delivered. Reported to the apps part (P3); the UTC side is
  correct. The end-to-end check sends mail between spaces by SMTP to the mail front instead.
- **All test mail is judged spam** (no SPF or DKIM for the test domain), so on the test system mail lands in Junk;
  "Not junk" moves it to its thread and makes the sender known.
- **Encrypted Matrix rooms** are read for messages sent after the space's device joined. Older messages, and
  messages from senders whose apps share keys only with devices their owner has cross-signed ("exclude insecure
  devices"), stay unreadable until the owner verifies the space's device; the device cannot answer an interactive
  verification yet (it has no verification screen), so for now that is a later step. Key backup is not used (the
  device has no access to the backup key). Bridged WhatsApp and Telegram rooms are unencrypted and read in full; they
  were tested with simulated bridge accounts only, since no real account is linked.
- **The crypto store** is written within half a second of each change; a crash in that half second can lose the
  newest keys (for example one-time keys already published), and the messages they would have opened. The worker
  re-reads the last 20 events of each room at every start (the index skips what it has).
- **The crypto store is on the machine, not yet inside the locked space** (it moves there with the locked spaces).
- **Mail access** uses the space mail server's administrator acting as the mailbox: the UTC service holds that
  secret. A narrower access (a service account with only the right to act as the mailbox) needs a Stalwart change
  or an OAuth client for services; to be revisited.
- **No push yet:** mail is polled (`utc_mail_poll_seconds`); JMAP push (EventSource) and the browser refreshing by
  itself come later. Search across sources, attachments, tasks and payments from messages, SMS, scanned mail and
  sharing between spaces are later slices.

## SOPs and related guides

- The design: `flyp-design.md` (P6), "Unified Threaded Communication", "Locked spaces", "Sharing between spaces".
- [Sign-in and locked spaces](sign-in-and-locked-spaces.md): signing in to the web client, sessions, duress.
- The apps and spaces guide (P3, apps part): how each space's mail server and the shared Matrix server are made.
- No manual step for people yet beyond the screens above; linking a WhatsApp or Telegram account comes with its own
  guide and SOP.
