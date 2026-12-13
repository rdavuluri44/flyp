# Flyp design: an end-to-end encrypted, contact-centric stack

**Design, nothing built yet** (owner, 13 December 2026, P6).

## 1. What it is for, and who uses it

Flyp gives a de-Googled or AOSP phone the productive tools people otherwise get from Google: mail, chat, files and
documents, photos, notes, tasks, personal finance and projects with others. It is for one person who hosts it, the
family members and friends they invite, and anyone who hosts it for themselves.

Example: an insurance company sends a mail, and its agent texts on WhatsApp. In Flyp both appear in one thread,
"Car insurance claim", each with its own sender and channel. The policy PDF and the photo of the damage are stored
encrypted on the server, the phone keeps only links, and a task "send the claim form by Friday" is picked out of the
message. Nobody but the user can read any of it.

Roles: the **user**; the **admin**, who runs a Flyp server and invites users but cannot read their data; the
**self-hoster**, who is admin and user of their own server.

## 2. Setting it up from scratch

Nothing is built yet. The checklist is written by the pull requests that build each part (P6).

## 3. The workflow

1. **Joining.** A user joins in one of three ways: an address on the host's Flyp domain, their own domain brought to
   the host's server, or their own Flyp server.
2. **Keys.** The user's own phone or browser makes their keys. The server only ever holds them locked. A new device
   is unlocked from a device the user already has or with their recovery code, which the user keeps at setup.
3. **Everything arrives encrypted.** Mail from the internet and messages arriving through the WhatsApp, Telegram
   and SMS links are encrypted with the user's key the moment they reach the server; nothing readable is stored.
4. **One thread per contact and subject.** Every form of communication from a contact (mail, Matrix chat, SMS,
   WhatsApp, Telegram, scanned paper mail) shows in the same thread. The user tags messages from several people
   and channels into one subject thread, and each message keeps the identity of the person who sent it. A reply
   goes back the way the message came.
5. **Files and photos stay on the server.** An attachment, document or photo is stored encrypted on the server;
   the app where it arrived keeps only a link. Copies on outside services are removed where those services allow
   it.
6. **Working together.** Users share, chat and work on projects with each other freely, across domains, and with
   people on other Matrix servers.
7. **Duress wipe.** Each user can switch it on. When triggered, it destroys that user's keys, which makes all their
   data unreadable everywhere, backups included.

## 4. The rules (logic)

| Rule | Decided |
|:--|:--|
| Everything is end-to-end encrypted; the admin, the hosting provider and the government cannot read a user's data unless the user chooses to show it | owner, 13 December 2026 |
| Every form of communication comes to the same thread, organised by contact and by subject | owner, 13 December 2026 |
| Three ways to use Flyp: a Flyp address, the user's own domain, or hosting it themselves | owner, 13 December 2026 |
| Users are invited: family members and friends of the host | owner, 13 December 2026 |
| Duress wipe is available to every user, off until the user switches it on | owner, 13 December 2026 |
| Flyp does not restrict who interacts with whom; it exists so people can share and work together without Google or WhatsApp groups | owner, 13 December 2026 |
| Projects together with Vikunja | owner, 13 December 2026 |
| Chat among users with Matrix, across domains, without giving up their identity (no phone number needed) | owner, 13 December 2026 |
| Concurrent (live) document editing is dropped if it is too hard to build end-to-end | owner, 13 December 2026 |
| No onion routing | owner, 13 December 2026 |
| Production runs on the maintainer's own hardware, a rented server is only the public front door for mail and Matrix federation; the test system is a separate VM | owner, 13 December 2026 |
| Disks are not encrypted at the start; each user's data is already encrypted with their own key | owner, 13 December 2026 |

**What end-to-end encryption cannot hide, said plainly to every user:**

- the admin sees account names and domains, who communicates with whom and when, and how much space each user uses;
- mail from the internet and messages through the WhatsApp, Telegram and SMS links are readable for a moment on
  arrival, before they are encrypted; an admin who changed the server's code could capture them then, and the open
  code makes such a change visible;
- the web client is served by the host's server, so the phone app, built from the public code, is the stronger
  choice;
- if a user loses every device and the recovery code, their data is gone and nobody can recover it.

## 5. In the code

Nothing is built yet.

**Proposed, not decided** (to go through the "Choosing a tool" checks in `AGENTS.md`, P6):

| Job | Candidate | Why it fits end-to-end |
|:--|:--|:--|
| Mail, contacts and the thread store | Stalwart (JMAP) | Can encrypt each incoming message with the user's key; JMAP has threads, tags, folders, contacts and push without Google |
| Chat and the WhatsApp, Telegram and SMS links | Matrix (Synapse) with bridges | Matrix chats are end-to-end; messages are copied into the user's threads and removed from Matrix |
| Photos | Ente | End-to-end; face and object search run on the phone |
| Files and documents | CryptPad (ONLYOFFICE editors running in the browser), or the official ONLYOFFICE apps fed by the Flyp app | The document is converted and edited on the user's device |
| Personal finance | Actual Budget | End-to-end sync |
| Notes | Notesnook or Standard Notes | End-to-end |
| Sorting, reading scanned letters, picking out tasks and payments | The Flyp app on the user's device | The server cannot read the data, so the work happens where the key is |

Set aside because the server would have to read the data: ONLYOFFICE Docs as a server editor, Paperless-ngx,
Immich's recognition, Firefly III.

Open: the thread design above (Stalwart JMAP as the single store, Matrix as a pipe) is proposed and not yet confirmed (P6).

Open: Vikunja stores projects readable on the server, which conflicts with the first rule; an end-to-end way of
working on projects is to be found or the exception decided (P6).

## 6. SOPs and related guides

None yet. SOPs for invitations, recovery codes and the duress wipe are written when they are built (P6).

AI-assisted by Claude Code.
