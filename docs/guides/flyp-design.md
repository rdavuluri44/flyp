# Flyp design: a private, contact-centric stack in three stages

**Design, nothing built yet** (owner, 13 and 14 December 2026; P6, P7, P8).

## 1. What it is for, and who uses it

Flyp gives a de-Googled or AOSP phone, and an iPhone, the productive tools people otherwise get from Google: mail,
chat, files and documents, photos, notes, tasks, personal finance and projects with others.

Example: an insurance company sends a mail, and its agent texts on WhatsApp. In Flyp both appear in one thread,
"Car insurance claim", each with its own sender and channel. The policy PDF goes to the document store and the photo
of the damage to the photo store; the phone keeps only links. A task "send the claim form by Friday" and the premium
payment are picked out of the messages.

Roles: the **user**; the **admin**, who runs a Flyp server and invites users; the **self-hoster**, who is admin
and user of their own server; **key-trustees**, users a user nominates to help recover their key.

## 2. Three stages

| Stage | Who | Where it runs | Privacy from the admin | Work item |
|:--|:--|:--|:--|:--|
| 1 | One family | A server at home; a rented server only as the public front door for mail and Matrix federation | No: family members trust the admin | P6 |
| 2 | Friends invited to try | A server bought for it and kept in house, with memory encryption and a TPM built into the processor | Yes: the sealed appliance in section 6 | P7 |
| 3 | Public | A sealed VM (AMD SEV-SNP) at AWS or Azure | Yes, and from the hosting company | P8 |

Flyp is built as one self-contained appliance from the start, so the same build moves from stage to stage.

## 3. Setting it up from scratch

Nothing is built yet. The checklist is written by the pull requests that build each part (P6).

## 4. The workflow (stage 1)

1. **Joining.** The admin invites family members. Each gets a plain account in one of three forms: an address on
   the host's Flyp domain, their own domain brought to the server, or later their own Flyp server.
2. **Everything comes to the server.** Mail (JMAP only, no IMAP or POP access from outside), Matrix chat, and SMS,
   WhatsApp and Telegram through Matrix bridges with each user's own login (multi-user puppeting). Copies on
   outside services are removed where those services allow it.
3. **One thread per contact and subject.** The server files every message (mail, chat, SMS, WhatsApp, Telegram,
   scanned paper mail) into threads by contact and by subject. The user tags messages from several people and
   channels into one subject thread; each message keeps the identity of its sender. A reply goes back the way the
   message came.
4. **Files and photos stay on the server.** Every attachment, document or photo is processed and sorted on the
   server; the app where it arrived keeps only a link. Phones store nothing.
5. **Tasks and money.** Tasks and financial transactions are picked out of incoming messages and mails and added to
   the user's task list and finance app.
6. **Working together.** Users share, chat and work on projects freely, across domains, and with people on other
   Matrix servers, without giving up a phone number.
7. **Duress lock.** A user can switch it on. When triggered, the user's key is deleted from the phone and the app
   shows, identically for everyone: "The key on this device has been deleted. Your data can no longer be opened. If
   you nominated key-trustees, you can ask them to help you recover it." The phone forgets its trustee list; the
   server keeps no list of who is whose trustee.
8. **Recovery without an admin.** Every user sets up at least two ways back before setup finishes: another device
   they use, key-trustees (any 2 of 3, for example, each holding one piece that reveals nothing alone), a printed
   recovery code, or a hardware key. Trustees approve only after confirming the user is safe, and recovery waits a
   set time and warns the user's other devices first.

## 5. The rules (logic)

| Rule | Decided |
|:--|:--|
| Every form of communication comes to the same thread, organised by contact and by subject; the threading happens on the server and the apps do little work | owner, 13 and 14 December 2026 |
| Three ways to use Flyp: a Flyp address, the user's own domain, or hosting it themselves | owner, 13 December 2026 |
| Stage 1 is one family with plain accounts; friends come in stage 2, the public in stage 3 | owner, 14 December 2026 |
| Flyp does not restrict who interacts with whom; it exists so people share and work together without Google or WhatsApp groups | owner, 13 December 2026 |
| Projects together with Vikunja | owner, 13 December 2026 |
| Chat with Matrix across domains, without giving up identity (no phone number) | owner, 13 December 2026 |
| Duress lock with key-trustees and the message above, available to every user, off until switched on | owner, 13 December 2026 |
| Android and iPhone apps | owner, 13 December 2026 |
| No onion routing; users reach the server through the private network (VPN) | owner, 13 December 2026 |
| Stage 1 production runs on the maintainer's own hardware, the test system on a separate VM; a rented server is only the public front door | owner, 13 December 2026 |
| Before friends join, the admin must not be able to read their data: stage 2's sealed appliance | owner, 14 December 2026 |
| Before going public, the hosting company must not be able to read data either: stage 3's sealed VM | owner, 14 December 2026 |

**Considered and set aside (13 December 2026):**

- ~~End-to-end encryption of every account, with all processing in the apps~~: it costs the server-side threading,
  document reading, photo sorting and office editing the owner wants, and makes the apps heavy. Replaced by the
  stages above.
- ~~Ordinary VM slices per friend~~: they protect users from each other, not from the admin.
- ~~Onion routing~~: replaced by the private network.
- ~~Concurrent document editing dropped~~: no longer needed, because the server edits documents as before.

## 6. Stage 2 and 3: how the admin is kept out

- **Sealed appliance.** A fixed system image with no admin login, no remote shell and no way to add tools. The
  admin acts only through Flyp's admin screens, and none of them shows user data. Only signed public releases
  install, after a delay, and release builds can be repeated by anyone to the identical result.
- **Keys sealed to the unmodified software.** Each user's data is encrypted with its own key, sealed in the TPM and
  released only to the unmodified Flyp it measured at start-up. Maintenance, other software or a changed image
  cannot unlock the data. Users are told exactly what happened, for example: "Maintenance on your server at 14:32
  to 14:50. Your data stayed locked throughout and could not be read."
- **The admin log leaves the server.** Every admin action goes at once to the users' devices as a chained record,
  so an entry cannot be removed later and a gap shows.
- **Physical protection.** Memory encryption in the processor (AMD TSME or SME, Intel TME), a TPM inside the
  processor, a case-open switch that cuts power, and network-bound unlock: the disk key also needs a piece held on
  a second machine elsewhere, so a stolen box cannot unlock alone.
- **Stage 3** adds a sealed VM (AMD SEV-SNP): the processor scrambles the VM's memory against the hosting company,
  and Flyp's apps check the processor maker's own proof before unlocking.

**What remains, said plainly to users:** bugs in the software while it runs unlocked (the largest risk: few public
doors, fast updates and the advisory watch reduce it); the users' own phones and judgment; the builder of Flyp's
releases (reduced by builds anyone can repeat and a public release log); laboratory attacks on the processor; who
communicates with whom and when, which outside servers see; copies kept by senders, recipients and outside
services; legal orders; newly found processor flaws; fire, theft and disk failure (reduced by encrypted off-site
backups).

## 7. In the code

Nothing is built yet.

**Proposed for stage 1, not decided** (each goes through "Choosing a tool" in `AGENTS.md`, P6):

| Job | Candidate | Alternative |
|:--|:--|:--|
| Mail, contacts, the thread store | Stalwart (JMAP only) | — |
| Chat, SMS, WhatsApp and Telegram links | Matrix (Synapse) with bridges, multi-user puppeting | — |
| Files and documents editing | Nextcloud with ONLYOFFICE Docs | — |
| Photos | Immich | Nextcloud Memories |
| Paper and other documents | Paperless-ngx | — |
| Projects | Vikunja | — |
| Personal finance | Firefly III | Actual Budget |
| Notes and tasks | to be chosen | — |
| The apps | Android (Kotlin) and iPhone (Swift), thin clients | — |

Open: the thread store design (Stalwart JMAP as the single store, Matrix as a pipe, the threading worker on the server) is proposed, not confirmed (P6).

Open: whether stage 1's disks are encrypted, and how the iPhone app is built and published (P6).

## 8. SOPs and related guides

None yet. SOPs for invitations, key-trustees, recovery and the duress lock are written when they are built (P6).

AI-assisted by Claude Code.
