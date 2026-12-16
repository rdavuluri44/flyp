# Unified Threaded Communication (UTC)

## What it is for, and who uses it

Every form of a person's communication in one place, threaded **by contact and by subject**, done on the server
(design guide, "Unified Threaded Communication"). This guide covers P9: mail and Matrix chat (including chats bridged
from WhatsApp and Telegram), the screener, subjects and tags, replies, the web screens, (second slice) reading
and answering **end-to-end encrypted** Matrix rooms through the space's own encrypting Matrix device, and (third
slice) **search** across a space's threads and **attachments as links**, filed into the space's own Nextcloud and
Paperless-ngx, (fourth slice) **tasks from messages**: any mail or chat message becomes a task in the space's own
Vikunja, linked both ways, and (fifth slice) **task suggestions**: an incoming message that looks like a task carries
"This looks like a task: make it?", found by rules on the server; nothing becomes a task until the person makes it.

- **A person using Flyp** reads their threads, accepts or blocks new senders, ties a contact's addresses and chat
  accounts together, files messages into subjects and replies, in the web client.
- **The server's administrator** gives the UTC service its access to each space's mail, chat, Nextcloud and
  Paperless when a space is made (one script), and watches the three containers (`flyp-api`, `flyp-utc`, `flyp-utc-crypto`). They never see message
  content: the index lives in the space's data, and logs carry counts only.
- **A space's owner** may verify the space's Matrix device ("Flyp UTC", device `FLYPUTC<SPACE>`) from their own
  Matrix app; only then do their other devices pass it the keys of messages sent before it existed.

Each message stays in its own tool (mail in the space's Stalwart, chat in Matrix). The UTC index holds people,
their identities, subjects, tags and a link to every item with its sender, channel, time and a short preview, the
item's text for search only (never shown), and for each attachment its name, type, size and a link to where it was
filed. Files themselves are never kept by the UTC, the app or the phone.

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
   - for attachments, in the space's Nextcloud: the account files are filed into (the owner's own account in a
     person's space; the space's own account, named after the space, in a family space, plus an account for each
     owner, since its folders are shared with them). An account not there yet is made with a random password nobody
     keeps; at the person's first sign-in through authentik, Nextcloud's sign-in app adopts the account of the same
     name. It issues an app password "Flyp UTC" once (`files-token`, replaced only when Nextcloud refuses it);
   - for documents, copies the space's Paperless administrator secret (made by the apps part) for the API's
     container user. With it, the worker itself (not `utc_access.py`) makes the group "Flyp space owners" in the
     space's Paperless and puts each owner's Paperless account in it once that account exists (see "Documents and
     paper mail");
   - for tasks, in the space's Vikunja: the UTC's own account `flyp-utc`, made once with Vikunja's command line
     (`vikunja user create`) with a random password nobody keeps (password sign-in is off in Vikunja here, so nobody
     can sign in as it); its API token "Flyp UTC" (`tasks-token`), written into Vikunja's token table the way Vikunja
     stores one, because Vikunja issues tokens only to a signed-in person (see "Logic" and the register of our changes
     to upstream apps), checked with a read and replaced only when Vikunja refuses it; the project "From messages",
     shared with write permission with each owner who already has a Vikunja account;
   - writes `spaces.json` (names, addresses, paths, the encryption worker's address; no secrets). A space's
     `suggest_tasks` (true or false, default true) and `time_zone` (an IANA name such as `Asia/Kolkata`, the default)
     are copied from its `space.json` when it has them: they switch task suggestions off for that space and set the
     zone in which "tomorrow" or "Friday" in its messages is read. An unknown zone, or a `suggest_tasks` that is not
     true or false, stops the API and the worker at start with a clear message.
   It prints one line per space: `mail ready; chat …; files …; documents …; tasks …` (for tasks, for example
   `exists, kept, project ready, waiting for the first sign-in of demo1`). `deploy.sh` also makes the internal secret (`utc-internal`)
   shared by the API and the encryption worker, and the crypto store folder (`utc-crypto`, mode 700).
2. Check that `flyp-utc` runs and its log shows `utc_worker_started` and `utc_taken_in` lines, and that
   `flyp-utc-crypto` is healthy and logs `utc_crypto_syncing` for each space (`store: new` the first time, `restored`
   after). Once a known person sends an attachment, `flyp-utc` logs `utc_attachments_filed`. Within
   `utc_documents_poll_seconds` it reads each space's Paperless (`utc_taken_in` with source `paperless` when documents
   came in) and logs `utc_documents_owner_waiting` (count) for owners who have not signed in to that Paperless yet.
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

### Search (third slice)

1. The search box above the lists searches the space chosen in the space list, and only that space: subject lines,
   senders, the text of messages (mail and chat, encrypted rooms included, since the space's device reads them),
   the names of attachments, people (card names, addresses, numbers, chat accounts) and subjects.
2. Every word typed must match, as the start of a word, in any case: "tick fri" finds "Train tickets for Friday".
   Words are matched as written (no stemming), so names, addresses and mixed languages behave the same.
3. Results come in three groups: people, subjects (with how many items each holds) and messages (best match first,
   at most `utc_search_max_results`). Opening a person or a subject opens its thread. Messages waiting in Requests are
   found and marked so; Junk and blocked people's messages are not searched.
4. The text kept for search is at most `utc_search_text_chars` characters per item, kept in the index next to the
   item and never shown; set to 0, the index keeps no message text beyond the short preview (search then covers
   subject lines, senders, previews, people and subjects).

### Attachments as links (third slice)

1. A mail's attachments (not the inline pictures of its layout, which have a Content-ID) and a chat's photos, videos,
   voice messages and files (in encrypted rooms too: the device passes on the file's key) are noted on their item as
   **waiting**.
2. Every `utc_attachment_poll_seconds` the worker (`flyp-utc`) files the waiting attachments of items in threads, that
   is from known people and the space's own messages. An unknown sender's attachments wait until the person is
   accepted; Junk and blocked people's are never fetched (design: "attachments from unknown senders are not
   processed until the sender is accepted").
3. Where each goes, by its type:
   - photos and videos: the space's Nextcloud, `Photos/From messages/<year>/<month>/` (Memories shows them with the
     other photos; Recognize looks at them in its night window);
   - PDF and plain-text documents: the space's Paperless-ngx, which reads and indexes them; the document belongs to
     the space (no owner), not to the administrator account that hands it over;
   - anything else (office files, archives, audio): Nextcloud, `Documents/From messages/<year>/<month>/`.
   In a family space the files go into the space's own Nextcloud account, whose two "From messages" folders are
   shared with each owner.
4. The file's name in Nextcloud is its own name with a short fingerprint of the message and part, `beach (1a2b3c4d).png`,
   so filing the same attachment again writes nothing new; Paperless is first asked for a document with the same
   checksum, and an existing one is linked instead of uploaded. An item taken in again (a restart, a lost cursor,
   an encrypted message handed on again) adds no attachment twice.
5. The item then shows each attachment's name and size with a link to it: "in Photos", "in Files" or "in
   Documents". A document Paperless is still reading shows as "being filed in Documents".
6. Larger than `utc_attachment_max_mb`: not filed ("too large to file"); it stays in its mail or chat. A failure
   (the source or the app not answering) is tried again at the next round, and given up after five tries ("could not
   be filed"); either way the original stays where it came from.
7. Once filed, the UTC keeps no way back to the original (the JMAP blob id or the chat file's address and key are
   cleared). Removing the message later does not remove the filed copy: it belongs to the space's files now.

### Tasks from messages (fourth slice)

1. In a thread, every message (mail or chat, also one waiting in Requests) has **Make a task**, when the space has a
   task list (Vikunja). It opens two fields: the title (left empty: the mail's subject, or the chat message's first
   line, at most 80 characters) and an optional due date. **Make task** sends it.
2. The task goes into the project **From messages** in the space's Vikunja. The project belongs to the UTC's own
   Vikunja account (`flyp-utc`) and is shared, with write permission, with each owner of the space: they see it in
   Vikunja next to their own projects, can change, finish or move its tasks.
3. The task's description holds a short excerpt of the message (at most `utc_task_excerpt_chars`, the stored text of
   the message, else its preview), who sent it, on which channel and when, and a link **Open the message in Flyp**
   (`https://app.<domain>/?utc=<space>&item=<id>`), which opens the message's thread in the web client after sign-in.
   No mail address, no attachment, nothing beyond the excerpt.
4. One message, one task: **Make a task** again on the same message returns the task it already has ("This message
   already has the task …"). Once a message has a task the action reads **Make another task**, which makes a second
   one on purpose. A task deleted in Vikunja shows as "no longer in your task list", and the next **Make a task**
   makes a new one.
5. The thread shows each message's tasks as chips: "To do: Book the hall, due 24 Dec", "Done: …", each a link to the
   task in Vikunja. The title, due date and done state are read from Vikunja when the thread is opened, at most every
   `utc_task_cache_seconds` per task; in between, and when Vikunja does not answer, the last known state is shown.
6. A due date given as a day is kept as noon UTC of that day, so it shows as the same day anywhere from UTC-11 to
   UTC+11; Vikunja shows it with its own time zone.
7. **Owners' Vikunja accounts** appear only at their first sign-in to the space's Vikunja through authentik. Until
   then the project is not shared with them; the share is tried again each time a task is made (the API finds the
   owner by their Vikunja username, which is their authentik username) and at each run of `utc_access.py` (which also
   finds an owner whose username Vikunja had to change, by their authentik subject).
8. ~~**Not in this slice:** finding tasks in incoming messages by themselves.~~ Replaced 16 December 2026 by the
   fifth slice, "Task suggestions" below.

### Task suggestions (fifth slice)

1. When the worker takes in a message from someone else (mail or chat), rules on the server decide whether it looks
   like a task. Nothing leaves the server: no outside service and no language model reads the message.
2. It looks like a task when it has **a request with an action** ("could you send", "can you please pick up",
   "please pay", "kindly submit", "remind me", "don't forget", "I need you to", "make sure you"), or **a bill or a
   payment** ("amount due", "payment due", "due date", "pay by", "last date", "is due", "renewal", "expires on")
   **with a date**, or **an appointment** ("appointment", "meeting at", "scheduled for", "PTM", "check-up") **with a
   date or a time**. A date alone ("Train tickets for Friday") is not enough, and neither is a polite phrase ("please
   find attached", "please let me know", "please do not reply", "please call us").
3. Never a task: **one-time codes** ("OTP", "verification code", "is your … code", "do not share"). Only with a bill
   and its date: **newsletters and marketing** ("unsubscribe", "view in browser", "% off", "use code") and **automated
   notices** (transaction alerts such as "debited from" or "Avl Bal", deliveries, payment receipts, "do not reply",
   mail from addresses such as `noreply@`, `alerts@`, `statements@`, and chat notices from bots).
4. In mail, only the sender's own words count: quoted reply text ("On … wrote:", lines starting with `>`,
   "-----Original Message-----", Gmail's and Outlook's quote blocks) and the signature (after `-- `) are left out. A
   forwarded message is read (someone forwards a bill and asks you to pay it). The subject of a reply (`Re:`) is not
   read either; the subject of a new mail is.
5. **The due date:** the deadline is preferred ("by Friday", "due on", "last date", "before", "till"), then a date tied
   to the message ("on Friday"), then any date, the one nearest the request. Dates understood: `2026-12-20`,
   `20/12/2026`, `20-12-2026`, `20.12.2026`, `20/12/26` (day first, as in India), `20 Dec`, `20th December 2026`,
   `20-Dec-2026`, `Dec 20`, `20/12` after a deadline word, "by the 22nd", weekdays ("Friday"; "next Friday" is the
   Friday of next week), "today", "tonight", "tomorrow", "day after tomorrow", "next week" (its Monday), "end of the
   week" (Friday), "end of the month", "next month" (its first day), "in 3 days", "within two weeks". They are read
   against the day the message arrived, in the space's time zone. A date in the past, or more than
   `utc_suggest_days_ahead` days ahead, is not used (a request still gets its suggestion, without a due date; a bill
   or appointment needs its date). An appointment with only a time is for that day, or the next day once that time
   has passed. A date without a year is this year's, unless it lies more than 30 days back (then next year's).
6. **The suggested title:** for a request, the sentence that asks (greetings such as "Hi Ravi," left out, at most 80
   characters); for a bill or appointment, the mail's subject unless it says nothing ("Reminder", "Hi", "Urgent"),
   else the sentence.
7. **On the item**, in the thread: a bar "This looks like a task: make it?" with why ("It says “could you book” and
   “by Friday”. Due 18 Dec.") and two buttons. **Make** opens the task form (slice 4) filled in with the suggested
   title and due date; the person may change both, then **Make task**. **Dismiss** removes the bar for good.
   The bar shows only in a space with a task list (Vikunja), and not on items in Junk or from blocked people (the
   suggestion is kept; "Not junk" brings it back).
8. **Suggested tasks** (a tab next to Junk) lists the open suggestions of the space, newest first (at most 100); a
   row opens the message's thread.
9. **Once a task is made from the item**, by the bar or by **Make a task**, the suggestion is marked made and linked to
   the task. A dismissed suggestion stays dismissed; taking the item in again (the worker restarting, mail taken in
   again from the start) changes nothing: each item is decided once.
10. **Messages taken in before this slice** get no suggestion, unless the worker takes them in again (for example
    after a lost mail cursor); they are not read again on purpose.
11. **Switching off:** for the whole server with `utc_suggest_tasks` = 0; for one space with `suggest_tasks: false` in
    its `space.json` (then `deploy.sh`). Switched off, no new suggestions are made and none are shown.

### Documents and paper mail (sixth slice)

1. **What comes in:** every document in the space's Paperless-ngx: scanned paper mail, uploads, documents Paperless
   fetched itself. Each becomes an item of channel `document` (source `paperless`): its title, Paperless's text (OCR)
   for search and the task suggestions, the day it was added (its place in the thread), and the document's facts
   (Paperless's date of the document, correspondent, document type, tags, file name) with a link to the document in
   the space's Paperless. The UTC keeps no file. A document cannot be answered.
2. **Not twice:** a document the UTC filed itself from a mail or chat attachment stays an attachment of its message
   and is never a second item (when the document round sees it before the filing finishes, the item made for it is
   removed once the filing finishes).
3. **To whom:** by the document's **correspondent** in Paperless. The first time a correspondent is seen it is tied to
   the one card with the same name (letters and digits compared, as for "may be the same person": "Electricity Board"
   matches "electricity board"), or whose mail address is the correspondent's name. With no such card, or with more
   than one, the correspondent gets a card of its own, named after it, already known (it is the space's own archive,
   not an unknown sender); "may be the same person" then offers the merge. The tie is an identity of kind
   `correspondent` on the card: linking it to another card (`/link` with its `identity_id`) moves all that
   correspondent's documents there, now and later. A correspondent renamed or changed in Paperless moves the document
   at the next round. Paperless's own automatic matching of correspondents is what learns new letters; the UTC follows
   what Paperless decides.
4. **Unsorted:** a document without a correspondent waits in **Unsorted** (folder `unsorted`; `GET
   <space>/documents/unsorted`). The person sets who it is from (`POST <space>/items/<id>/person` with `{person_id}`):
   only that document moves (an identity of kind `document`), the person's state is not changed, and a correspondent
   set later in Paperless does not move it again (the hand choice wins). Or the person files it into a subject
   (`POST <space>/items/<id>/subjects`), as any item.
5. **Into subjects:** a document joins a subject when one of its Paperless tags (not an inbox tag) or its document
   type has the same name as an existing subject (compared as in 3). Subjects are never made from tags; a subject the
   person removes by hand is added again only if Paperless's tags change.
6. **Family spaces:** only documents every owner may see in Paperless come in: those with no owner, those owned by
   the administrator account the UTC uses, and those shared with the owners' group (or with every owner). A document
   one owner keeps to themselves stays private and is not shown in the family's threads; once it is shared with the
   group it comes in, and it leaves again when made private.
7. **Search** finds documents by title, correspondent and Paperless's text, cut like a message's text at
   `utc_search_text_chars`; Unsorted documents are searched too.
8. **Task suggestions** read the document's title (as a mail's subject) and text with the fifth slice's rules: a bill
   letter with its due date gets a suggestion; **Make** makes the task (its default title is the document's title,
   its description names it a document and links back). Only documents added in the last `utc_first_import_days`
   days are read for suggestions, so an old archive brings no stale bills; each document is decided once.
9. **How often:** every `utc_documents_poll_seconds` the worker asks Paperless for the documents modified since the
   last round (`modified__gte`, ordered by modified; Paperless 3.6) and then for the list of document ids, so a
   document deleted in Paperless leaves its thread. Polling was chosen over Paperless's workflow webhook: the webhook
   needs a workflow made in every space's Paperless, a call into the API the proxy would have to route or a second
   secret, and a poll is still needed for deletions and for rounds missed while the API was down.
10. **The owners' access to their Paperless:** people who sign in to a space's Paperless through authentik get an
    account at their first sign-in, named after their authentik username, without permissions. Each round the worker
    makes (once) the group **Flyp space owners** in the space's Paperless, with the permissions to use documents (view,
    add, change and delete documents, tags, correspondents, document types, storage paths, saved views, notes, share
    links, custom fields, their own interface settings; view Paperless's tasks), nothing about accounts, mail
    fetching or the application's configuration; and puts each owner's account in it once the account exists. The
    documents the UTC files are shared (view, change) with the group and have no owner; documents filed before this
    slice are shared the same way once when the worker starts. Accounts are **not made ahead** of the first sign-in:
    Paperless's sign-in (django-allauth) does not adopt an existing account of the same name (it would make a second
    one with another name), so the worker waits for the account and adds it to the group at the next round (at most
    `utc_documents_poll_seconds` after the first sign-in; until then the owner sees no documents in Paperless).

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
- **Vikunja does not answer or refuses the token:** **Make a task** fails with `utc_tasks_unreachable` and nothing is
  recorded; the API logs `utc_task_failed` with the kind (`vikunja_unreachable`, `vikunja_token_refused`,
  `vikunja_http_<status>`). Threads still open, with the tasks' last known state (`utc_task_read_failed` in the log).
  For a refused token, run `utc_access.py` again: it issues a new one.
- **The project "From messages" was deleted or archived in Vikunja:** the next task makes it again (and shares it
  again); earlier tasks in the deleted project show as "no longer in your task list".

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
| Search uses PostgreSQL's own full-text search (a generated `tsvector`, `simple` configuration, GIN index) in the database the index already uses; every word must match as a prefix; one space per search | UTC helper, 15 December 2026 (P9 third slice brief: "use the database the UTC index already uses"): no new service to run, back up or keep in step; see the decision log for the alternatives |
| The index keeps up to `utc_search_text_chars` of each message's text for search only, never shown | UTC helper, 15 December 2026 (P9): encrypted chats cannot be searched at their source, and one search across mail and chat needs the text in one place; 0 switches it off |
| Junk and blocked people's messages are not searched; Requests are | UTC helper, 15 December 2026 (P9): spam should not crowd results; a waiting sender should still be findable |
| Attachments are filed into the space's own apps: photos and videos to Nextcloud (Photos), PDF and plain text to Paperless, the rest to Nextcloud (Documents); the index keeps a link and basic metadata | P9 third slice brief, 15 December 2026 (the phone and the app keep no files); design ("attachments, documents and photos are filed into the user's documents and photos") |
| Only known senders' attachments are fetched and filed; Junk and blocked never | design, 14 December 2026 ("attachments from unknown senders are not processed until the sender is accepted") |
| Inline layout images (with a Content-ID) are not attachments | UTC helper, 15 December 2026 (P9): logos and signatures would fill the photos |
| A person's space files into the owner's own Nextcloud account (made ahead of the first sign-in if needed); a family space into its own account, shared with its owners | UTC helper, 15 December 2026 (P9): photos belong in the person's own timeline; the family's in the family's, seen by both |
| Paperless documents filed by the UTC have no owner (they belong to the space); since 16 December 2026 they are also shared with the owners' group | UTC helper, 15 December 2026 (P9): only the space's owners can sign in to its Paperless; the administrator account is only the hand that uploads |
| Any mail or chat message can become a task in the space's own Vikunja, linked both ways; the index keeps the link and the task's last known state | P9 fourth slice brief, 16 December 2026; design ("tasks from messages") |
| The UTC has its own Vikunja account (`flyp-utc`, made with Vikunja's command line, no usable password) and an API token written into Vikunja's token table | the person running P9, 16 December 2026 (review queue 39 and 40): Vikunja here signs people in through authentik only and issues tokens only to a signed-in person; neither owner's own account can stand for a family space |
| The token may only read and make projects, share a project, look a user up, make and read tasks; it expires after five years and is replaced when refused | UTC helper, 16 December 2026 (P9): least privilege for what the UTC does; a short life would only add an outage when nobody runs `utc_access.py` in time |
| Tasks go into one project "From messages", owned by the UTC's account and shared with each owner (write) | UTC helper, 16 December 2026 (P9): the owners see one place for tasks from messages next to their own projects; a family's tasks are seen by both |
| An owner is found in Vikunja by username (the API) or by authentik subject, then username (`utc_access.py`) | UTC helper, 16 December 2026 (P9): Vikunja's user search matches usernames only; Vikunja gives a random name when the username is taken |
| One task per message unless another is asked for; a task no longer visible in Vikunja can be made again | UTC helper, 16 December 2026 (P9): a double click or a second visit must not make duplicates |
| A default title is the mail's subject or the chat message's first line (80 characters); a typed title is one line of at most 250 characters (Vikunja's limit) | UTC helper, 16 December 2026 (P9) |
| A due date given as a day is kept as noon UTC | UTC helper, 16 December 2026 (P9): the same calendar day from UTC-11 to UTC+11 without knowing the person's time zone |
| The description carries at most `utc_task_excerpt_chars` of the message and a link back, never more | P9 fourth slice brief (no full message bodies beyond a capped excerpt) |
| Incoming messages that look like a task carry a suggestion the person makes or dismisses; never a task made without them | P9 fifth slice brief, 16 December 2026 |
| Suggestions are found by rules on the server (English first, one `Language` per language), no outside service or model | P9 fifth slice brief (privacy design: nothing leaves the server) |
| A request with an action, or a bill or appointment with its date; a date alone is not enough; one-time codes never; newsletters and automated notices only with a bill and its date | UTC helper, 16 December 2026 (P9): false suggestions annoy more than missed ones (brief: be conservative) |
| Quoted reply text and signatures are not read; forwarded messages are | UTC helper, 16 December 2026 (P9): a reply quotes someone else's request; a forward is usually sent to be acted on |
| Dates are read day first (`20/12/2026` is 20 December) and resolved against the received day in the space's time zone (`time_zone`, default `Asia/Kolkata`) | P9 fifth slice brief (Indian formats day first; the space's time zone); the default zone: UTC helper, 16 December 2026 |
| "Next Friday" is the Friday of next week; "next week" its Monday; "end of the week" Friday | UTC helper, 16 December 2026 (P9): one reading had to be chosen; the person sees and can change the date before making the task |
| A suggested due date is a day only (no time); the time found is shown in the reason | UTC helper, 16 December 2026 (P9): the task form takes a day (slice 4) |
| Suggestions are made also for items in Junk and Requests, and shown in threads and Requests only | UTC helper, 16 December 2026 (P9): on the test system all mail is judged spam; "Not junk" should bring the suggestion with it |
| Each item is decided once; a task made from the item marks its suggestion made; a dismissed one stays dismissed | P9 fifth slice brief ("dismissed suggestions stay dismissed"); marking made on any task: UTC helper, 16 December 2026 |
| Items taken in before the fifth slice are not read again for suggestions | UTC helper, 16 December 2026 (P9): reading them again needs their full text, which the index does not keep in lines; mail taken in again fills them in |
| Every document in the space's Paperless is an item, except those the UTC filed from a message (they stay attachments) | P9 sixth slice brief, 16 December 2026; design guide ("paper mail processed by Paperless goes into the threads") |
| A document goes to the card of its Paperless correspondent: the one card of the same name or mail address, else a card of its own (known); without a correspondent, Unsorted | the person running P9, 16 December 2026 (review queue): contact-centric threads; never guess between two cards; Paperless's own matching learns correspondents |
| A person set by hand on a document wins over a correspondent set later | the person running P9, 16 December 2026: the person's choice is not undone by a machine |
| Tags and document types file documents only into existing subjects of the same name | the person running P9, 16 December 2026: tags are many and Paperless makes some itself; subjects stay the person's own |
| In a family space only documents every owner may see in Paperless come in | the person running P9, 16 December 2026: a document one owner keeps private must not appear in the family's threads |
| Documents are polled (modified since the last round, then the list of ids), not pushed by Paperless's webhook | the person running P9, 16 December 2026: no new route or secret; deletions need a list anyway |
| Task suggestions read only documents added in the last `utc_first_import_days` days | the person running P9, 16 December 2026: an old archive must not bring stale bills |
| The owners get Paperless permissions through the group "Flyp space owners" (documents only), joined once their account exists; UTC-filed documents are shared with the group; no accounts made ahead | the person running P9, 16 December 2026 (replaces review queue 37's open question): Paperless's sign-in does not adopt an existing account of the same name |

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
| Search | `flyp_api/utc/search.py` (`words`, `ts_query`, `items`, `people`, `subjects`); the column `body` and, on PostgreSQL, `search_vector` with its GIN index (migration `0003_utc_search_attachments.py`) |
| Attachments | `flyp_api/utc/attachments.py` (`mail_attachments`, `chat_attachment`, `classify`, `decrypt_media`, `Nextcloud`, `Paperless`, `Filer`, `file_once`), table `UtcAttachment`; the loop `attachments_loop` in `worker.py`; access made by `deployment/web/utc_access.py` |
| Tasks from messages | `flyp_api/utc/tasks.py` (`Vikunja`: `project`, `share`, `create`, `task`; `default_title`, `clean_title`, `parse_due`, `description`, `link_back`, `refresh`), table `UtcItemTask` (migration `0004_utc_item_tasks.py`), calls `make_task` and `get_item` in `routes.py`; access made by `deployment/web/utc_access.py` (`ensure_vikunja_account`, `issue_tasks_token`, `ensure_tasks_token`, `ensure_tasks_project`) |
| Task suggestions | `flyp_api/utc/suggest.py` (`Language` and `ENGLISH`: the words; `own_text` and `mail_plain`: quotes and signatures cut; `find_dates`, `relative_day`, `find_time`; `detect`: the decision; `consider`: once per item at intake; `options`: settings and the space's switch and zone), called from `take_mail` and `take_chat` in `index.py`; table `UtcItemSuggestion` (migration `0005_utc_item_suggestions.py`); calls `dismiss_suggestion`, `open_suggestions` and `mark_made` (in `make_task`) in `routes.py`; `spaces.py` (`suggest_tasks`, `time_zone`) |
| Documents and paper mail | `flyp_api/utc/documents.py` (`documents_once`: one round; `owner_access`: the owners' group and its members; `take_document`, `correspondent_identity`, `same_name`, `into_subjects`, `visible_to_all_owners`, `forget_missing`, `set_person`, `document_out`), table `UtcDocument` (migration `0006_utc_documents.py`); Paperless reading and permissions in `attachments.py` (`Paperless.pages`, `names`, `document_ids`, `user_id`, `ensure_group`, `add_to_group`, `grant`, `unowned`; `owners_group`, `drop_document_item`); the loop `documents_loop` in `worker.py`; calls `unsorted_documents` and `set_document_person` in `routes.py` |
| Web screens | `modules/web/src/lib/Utc.svelte` (search box and results, attachment links, "Make a task" and the task chips, opening a thread from a task's link back, the suggestion bar and the "Suggested tasks" tab), `modules/web/src/lib/utc.ts` (`search`, `searchable`, `attachmentStatus`, `makeTask`, `taskLabel`, `linkedItem`, `suggestionReason`, `showsSuggestion`, `dayLabel`, `dismissSuggestion`, `suggestions`) |
| Tests | `modules/flyp-api/tests/test_utc.py` (with `utc_fakes.py`), `test_utc_intake.py`, `test_utc_search.py`, `test_utc_attachments.py`, `test_utc_tasks.py`, `test_utc_suggest.py`, `test_utc_documents.py`, `modules/utc-matrix-crypto/test/`, `modules/web/src/lib/utc.test.ts`, end to end `modules/flyp-api/tests/e2e_utc.py` with demo2's encrypting client `modules/utc-matrix-crypto/e2e/person.mjs` |

**Calls** (all under `/api/utc`, signed in; `<space>` is one of the user's spaces): `GET spaces`;
`GET <space>/threads/contacts`, `/threads/subjects`, `/requests`, `/junk`, `/subjects`, `/counts`;
`GET <space>/people/<id>`, `/people/<id>/items`, `/subjects/<id>/items`; `POST <space>/people/<id>/accept`, `/block`,
`/unblock`, `/file` (`{name}`), `/link` (`{person_id}` or `{identity_id}`), `/identities` (`{kind, value}`);
`PUT <space>/people/<id>` (`{name}`); `POST <space>/identities/<id>/unlink`; `POST <space>/subjects` (`{name}`);
`POST <space>/items/<id>/subjects` (`{name}`), `DELETE …/subjects/<subject id>`; `POST <space>/items/<id>/tags`
(`{tag}`), `DELETE …/tags/<tag>`; `POST <space>/items/<id>/not-junk`; `POST <space>/items/<id>/reply` (`{text}`);
`GET <space>/search?q=<words>` (answer `{query, items, people, subjects}`; items carry their `attachments`);
`GET <space>/items/<id>` (one item, its tasks read again); `POST <space>/items/<id>/task` (`{title?, due?, again?}`;
answer `{task, created}`; marks the item's suggestion made); `POST <space>/items/<id>/suggestion/dismiss` (answer: the
item); `GET <space>/suggestions` (answer `{items, on}`: open suggestions, newest first);
`GET <space>/documents/unsorted` (answer `{items}`: documents without a person, newest first);
`POST <space>/items/<id>/person` (`{person_id}`; a document only; answer: the item). `GET spaces` says per space
whether it has `tasks` and `suggestions`. Every item in every answer carries
`attachments`: `{id, name, media_type, size, kind (photo, document, file), state (waiting, processing, filed, skipped,
failed), target (nextcloud, paperless), link, reason}` and `tasks`: `{id, title, due, done, gone, link, checked_at}`
(the last known state; the thread calls read it again from Vikunja), and `suggestion`: `{state (suggested, made,
dismissed), kind (request, bill, appointment), title, due (a day, `2026-12-18`, or null), reason: [{kind (request,
bill, appointment, date, time), text}], task_id}` or null (none, switched off, or the item is in Junk or blocked),
and `document`: `{id (Paperless's), link, file_name, media_type, date (the document's date or null), correspondent,
document_type, tags, by_hand}` for a document item, else null. A document item has `channel` and `kind` `document`,
`source` `paperless`, `can_reply` false, and its `folder` is `unsorted` until it has a person. `GET <space>/counts`
counts `unsorted` too.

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
| `utc_search_invalid` | 400 | A search of fewer than 2 or more than 200 characters, or with no letter or digit |
| `utc_source_unavailable` | 502 | The mail server, Matrix or the encryption worker refused or did not answer; nothing was sent |
| `utc_tasks_unavailable` | 409 | Making a task in a space without a task list (no Vikunja in `spaces.json`) |
| `utc_task_not_possible` | 409 | Making a task from a chat invitation or an unreadable encrypted message (a message or a document can) |
| `utc_task_title_invalid` | 400 | A typed task title that is blank or longer than 250 characters |
| `utc_task_due_invalid` | 400 | A due date that is not a date (`2026-12-24`) or a date and time with its offset, or lies outside 2000 to 2100 |
| `utc_suggestion_not_found` | 404 | Dismissing a suggestion on an item that has none |
| `utc_suggestion_made` | 409 | Dismissing a suggestion a task was already made from |
| `utc_person_not_possible` | 409 | Setting a person on an item that is not a document (messages belong to their sender) |
| `utc_tasks_unreachable` | 502 | The space's Vikunja did not answer, refused the UTC's token or refused the task; nothing was recorded |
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
| `utc_search_text_chars` | 20000 | 0 to 100000 characters (0: no message text kept for search) | the server's admin |
| `utc_search_max_results` | 50 | 10 to 200 results | the server's admin |
| `utc_attachment_max_mb` | 25 | 1 to 200 MB | the server's admin |
| `utc_attachment_poll_seconds` | 30 | 5 to 600 seconds | the server's admin |
| `utc_task_excerpt_chars` | 300 | 0 to 2000 characters (0: no message text in the task, only who, when and the link back) | the server's admin |
| `utc_task_cache_seconds` | 60 | 0 to 3600 seconds (0: read from Vikunja every time a thread opens) | the server's admin |
| `utc_suggest_tasks` | 1 | 0 to 1 (1: task suggestions on, 0: off for every space) | the server's admin |
| `utc_suggest_days_ahead` | 365 | 7 to 1095 days (a date further ahead gives no suggested due date) | the server's admin |
| `utc_documents_poll_seconds` | 120 | 30 to 3600 seconds (how often each space's Paperless is read for documents and the owners' accounts are given access) | the server's admin |

Per space, in `spaces.json` (from the space's `space.json`, checked at start): `suggest_tasks` (true or false, default
true; the space's admin, later in the admin screen) and `time_zone` (an IANA name, default `Asia/Kolkata`).

The three `utc_crypto_*` settings belong to the encryption worker (`modules/utc-matrix-crypto/src/settings.mjs`, same
rules: a value out of range stops it at start); it also reads `utc_chat_wait_seconds`.

**Logs** (`flyp-utc` and `flyp-api`): `utc_worker_started`, `utc_taken_in` (space, source, count),
`utc_source_failed` (space, source, error kind), `utc_join_failed`, `utc_person_accepted`, `utc_person_blocked`,
`utc_identity_linked`, `utc_reply_sent`, `utc_reply_failed`, `utc_attachments_filed` (space, count),
`utc_attachment_failed` (space, kind, code, count of tries), `utc_share_failed` (code),
`utc_document_owner_kept` (space, code: Paperless filed the document but kept the uploading account as its owner),
`utc_task_made` (user, space, source), `utc_task_failed` (space, code), `utc_task_read_failed` (space, code),
`utc_task_gone` (space), `utc_documents_owner_added` (space), `utc_documents_owner_waiting` (space, count),
`utc_documents_access_failed` (space, code), `utc_document_share_failed` (space, code), `utc_document_person_set`
(user, space), `utc_suggestion_dismissed` (user, space), `utc_task_project_made`, `utc_task_project_shared` (count), `utc_task_share_failed` (space,
code); `flyp-utc-crypto`: `utc_crypto_started`,
`utc_crypto_syncing` (space, store new or restored), `utc_handed_on` (space, count), `utc_intake_failed` (code),
`utc_crypto_sent`, `utc_join_failed`, `utc_source_failed`, `utc_crypto_store_failed`. Never a sender, subject or text;
matrix-js-sdk's own debug and info lines (which name rooms and events) are switched off. File names are never
logged either.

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
  itself come later. Payments from messages, SMS, scanned mail and sharing between spaces are later slices.
- **Search and attachments cover what is taken in from this slice on.** Items indexed earlier keep their preview
  only for search, and their attachments are not noted (mail taken in again from the start, for example after a lost
  cursor, fills both in).
- **The text kept for search is in the API's database, not yet inside the locked space** (like the rest of the
  index; it moves with the locked spaces). `utc_search_text_chars` set to 0 keeps none.
- **Nextcloud accounts made ahead of the first sign-in** rely on Nextcloud's sign-in app adopting an account of the
  same name (its default, `soft_auto_provision`); a real first sign-in through authentik after the account was made
  has not been tried yet. Paperless documents have no owner; whether a person signed in through authentik sees them
  depends on the permissions the apps part gives such people in Paperless (not set by this slice).
- **Memories** indexes new photos on its own schedule; the check only confirms the file is in `Photos/From messages`.
- **Encrypted chat files** are decrypted and filed (unit tests with real AES-CTR); the end-to-end check sends a photo
  in an unencrypted room only, since demo2's encrypting test client does not send files yet.

- **Tasks rely on Vikunja's own token table** (Vikunja 2.8.0): `utc_access.py` writes the token row itself. An
  upgrade of Vikunja re-checks it (register of our changes to upstream apps); if Vikunja changes how it stores tokens,
  `utc_access.py` reports "issued, not accepted by Vikunja" and tasks are refused until it is changed.
- **Sharing with owners was not tried end to end:** on the test system nobody has signed in to a space's Vikunja yet,
  so no owner account exists and the project is not shared (the unit tests cover the share; the end-to-end check
  covers everything else). Finding an owner by authentik subject assumes the tasks sign-in uses authentik's default
  subject (the hashed user id), as the chat sign-in does.
- **The API finds owners by username only**; an owner whose Vikunja username had to change gets the share at the next
  run of `utc_access.py`.
- **The project is found by its title** among the UTC account's projects; an owner who renames it gets a new
  "From messages" at the next task (earlier tasks stay where they are).
- ~~**No automatic detection** of tasks in messages yet.~~ Replaced 16 December 2026 by task suggestions.
- **Task suggestions read English only**, by fixed rules: they miss requests phrased in other ways and may still
  suggest a few that are not tasks (the person dismisses them). Hindi and other languages need their own `Language`.
  Dates such as "next Friday" follow one reading (the person sees the date before making the task). A suggested due
  date has no time.
- **Suggestions cover messages taken in from the fifth slice on** (and mail taken in again); a chat message sent as an
  edit keeps the original's suggestion.
- **The suggested title and the words that matched are kept in the index** (like the preview), not yet inside the
  locked space; they are never logged.
- **Documents (sixth slice): no screens yet.** The API carries document items, Unsorted and "set the person"; the
  web client shows them as plain items until the screens are agreed with the owner (rule of 15 December 2026, "what a
  person sees is agreed with the owner before it is built").
- **An owner sees the space's documents in Paperless only after their first sign-in there** and the next document
  round (at most `utc_documents_poll_seconds`): the account is not made ahead. Removing an owner from a space does not
  take them out of the group (a later item, with the rest of space membership changes).
- **A document's text for search is Paperless's text** (OCR); a scan Paperless could not read is found by its title
  and correspondent only. Paperless's text is read again only when the document changes in Paperless.
- **Documents still being taken in by Paperless** (its consume tasks) are not shown; they appear once Paperless has
  made the document.
- **A correspondent tied to the wrong card** is moved by linking its `correspondent` identity to the right card; a
  card made for a correspondent stays when its documents move away (it can be merged or left).

## SOPs and related guides

- The design: `flyp-design.md` (P6), "Unified Threaded Communication", "Locked spaces", "Sharing between spaces".
- [Sign-in and locked spaces](sign-in-and-locked-spaces.md): signing in to the web client, sessions, duress.
- The apps and spaces guide (P3, apps part): how each space's mail server and the shared Matrix server are made.
- No manual step for people yet beyond the screens above; linking a WhatsApp or Telegram account comes with its own
  guide and SOP.
