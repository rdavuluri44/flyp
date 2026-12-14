# Unified Threaded Communication (UTC)

## What it is for, and who uses it

Every form of a person's communication in one place, threaded **by contact and by subject**, done on the server
(design guide, "Unified Threaded Communication"). This guide covers the first slice (P9): mail and Matrix chat
(including chats bridged from WhatsApp and Telegram), the screener, subjects and tags, replies, and the web screens.

- **A person using Flyp** reads their threads, accepts or blocks new senders, ties a contact's addresses and chat
  accounts together, files messages into subjects and replies, in the web client.
- **The server's administrator** gives the UTC service its access to each space's mail and chat when a space is made
  (one script), and watches the two containers. They never see message content: the index lives in the space's data,
  and logs carry counts only.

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
   - writes `spaces.json` (names, addresses, paths; no secrets).
   It prints one line per space: `mail ready; chat …`.
2. Check that `flyp-utc` runs and its log shows `utc_worker_started` and `utc_taken_in` lines.
3. For the end-to-end check: deploy with `FLYP_UTC_TEST_PEOPLE=demo2` (a chat token for the test person) and run
   `sudo deployment/web/e2e-utc.sh`.
4. A new space later: run `deploy.sh` again (or `utc_access.py` and restart `flyp-api` and `flyp-utc`).

## The workflow

### Taking in (on the server)

1. **Mail.** For each space the worker asks the space's mail server over JMAP for changes since it last looked
   (`Email/changes`), every `utc_mail_poll_seconds`. The first time, it takes in the last `utc_first_import_days`
   days. Drafts are skipped. Mail sent from the space counts as outgoing and belongs to the thread of its first
   recipient. Removed mail leaves the index.
2. **Chat.** For a person's own space, the worker syncs Matrix as the space's own device (`/sync`, waiting up to
   `utc_chat_wait_seconds`). Messages in rooms become items. A sender whose Matrix account belongs to a bridge
   (`@wa_<space>_…`, `@tg_<space>_…`) is a WhatsApp or Telegram identity, and the room's items carry that channel.
   The bridges' own bots are ignored; a bridge bot's invitation (a new bridged chat) is joined.
3. **Encrypted rooms** are not read yet: their messages appear as "Encrypted message: not readable in this
   version", so nothing is silently missing.
4. **A family space** takes in mail only in this slice (it has no single Matrix owner).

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
3. Chat: a Matrix message in the same room, marked as a reply to the original event. In a bridged room the bridge
   carries it to WhatsApp or Telegram.
4. The reply appears in the thread at once (and in the subjects of the item it answers).

### Exceptions

- **A source is down** (mail server or Synapse): the worker logs `utc_source_failed` with the error's kind, waits
  (5 s, 15 s, 1 min, then 5 min) and tries again; the index keeps what it had. A reply then fails with
  `utc_source_unavailable`, and nothing is shown as sent.
- **The Matrix token stops working:** `utc_source_failed` with code `M_UNKNOWN_TOKEN`; run `utc_access.py` again,
  which issues a new one when the stored one is refused.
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
| End-to-end encrypted rooms are shown as unreadable items in this slice | UTC helper, 14 December 2026 (P9): matrix-nio fails "actively maintained"; the Rust crypto has no Python package |
| The UTC reaches a space's mailbox as the mail server's administrator acting as the mailbox | UTC helper, 14 December 2026 (P9): with sign-in through authentik, Stalwart refuses passwords and app passwords for the mailbox; see "Known limits" |
| A Flyp user's spaces are those whose owners list their Flyp name | UTC helper, 14 December 2026 (P9): until the Flyp name is tied to the authentik account |
| One UTC index per space, stored in the Flyp API's database with the space's name on every row | UTC helper, 14 December 2026 (P9): sharing between spaces comes later; per-space encryption of the index comes with the locked spaces |

## In the code

| What | Where |
|:--|:--|
| Tables | `modules/flyp-api/flyp_api/models.py` (`UtcPerson`, `UtcIdentity`, `UtcSubject`, `UtcRoom`, `UtcItem`, `UtcItemSubject`, `UtcItemTag`, `UtcCursor`); migration `0002_utc_index.py` |
| Screener, identities, linking, suggestions | `flyp_api/utc/index.py` (`folder_for`, `identity`, `put_item`, `refile`, `take_mail`, `take_chat`, `take_invite`, `accept`, `block`, `link`, `suggestions`, `empty_junk`) |
| Taking in | `flyp_api/utc/worker.py` (`mail_once`, `chat_once`), run as `python -m flyp_api.utc.worker` in `flyp-utc` |
| JMAP and Matrix clients | `flyp_api/utc/jmap.py`, `flyp_api/utc/matrix.py` (httpx) |
| Spaces and their sources | `flyp_api/utc/spaces.py` (`spaces.json`), written by `deployment/web/utc_access.py` |
| Calls and refusals | `flyp_api/utc/routes.py` |
| Web screens | `modules/web/src/lib/Utc.svelte`, `modules/web/src/lib/utc.ts` |
| Tests | `modules/flyp-api/tests/test_utc.py` (with `utc_fakes.py`), `modules/web/src/lib/utc.test.ts`, end to end `modules/flyp-api/tests/e2e_utc.py` |

**Calls** (all under `/api/utc`, signed in; `<space>` is one of the user's spaces): `GET spaces`;
`GET <space>/threads/contacts`, `/threads/subjects`, `/requests`, `/junk`, `/subjects`, `/counts`;
`GET <space>/people/<id>`, `/people/<id>/items`, `/subjects/<id>/items`; `POST <space>/people/<id>/accept`, `/block`,
`/unblock`, `/file` (`{name}`), `/link` (`{person_id}` or `{identity_id}`), `/identities` (`{kind, value}`);
`PUT <space>/people/<id>` (`{name}`); `POST <space>/identities/<id>/unlink`; `POST <space>/subjects` (`{name}`);
`POST <space>/items/<id>/subjects` (`{name}`), `DELETE …/subjects/<subject id>`; `POST <space>/items/<id>/tags`
(`{tag}`), `DELETE …/tags/<tag>`; `POST <space>/items/<id>/not-junk`; `POST <space>/items/<id>/reply` (`{text}`).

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
| `utc_source_unavailable` | 502 | The mail server or Matrix refused or did not answer; nothing was sent |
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

**Logs** (`flyp-utc` and `flyp-api`): `utc_worker_started`, `utc_taken_in` (space, source, count),
`utc_source_failed` (space, source, error kind), `utc_join_failed`, `utc_person_accepted`, `utc_person_blocked`,
`utc_identity_linked`, `utc_reply_sent`, `utc_reply_failed`. Never a sender, subject or text.

## Known limits of this slice

- **Mail between spaces over JMAP is refused by the sender's own mail server on the test system** (all spaces share
  one mail domain, so another space's address is looked up locally: "Mailbox does not exist"). A UTC reply to
  another space is therefore stored in Sent but not delivered. Reported to the apps part (P3); the UTC side is
  correct. The end-to-end check sends mail between spaces by SMTP to the mail front instead.
- **All test mail is judged spam** (no SPF or DKIM for the test domain), so on the test system mail lands in Junk;
  "Not junk" moves it to its thread and makes the sender known.
- **Encrypted Matrix rooms** are not read (see the rules). Bridged WhatsApp and Telegram rooms are unencrypted and
  read in full; they were tested with simulated bridge accounts only, since no real account is linked.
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
