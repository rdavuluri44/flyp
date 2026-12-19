# Flyp design: a private, contact-centric stack

**Design** (owner, 13 and 14 December 2026; hosting by anyone, host checks and device control added 16 to
18 December 2026; P6, P7, P8, P10).

## 1. What it is for, and who uses it

Flyp gives phones the productive tools people otherwise get from Google: mail, chat, files and documents, photos,
notes, tasks, personal finance and projects with others. It runs on de-Googled Android, ordinary Android with
Google Play, and iPhone, with a web client for desktops.

Example: an insurance company sends a mail, and its agent texts on WhatsApp. In Flyp both appear in one thread,
"Car insurance claim", each with its own sender and channel. The policy PDF goes to the user's documents and the
photo of the damage to their photos; the phone keeps a cached copy for a while and a link after that. A task "send
the claim form by Friday" and the premium payment are picked out of the messages.

Roles:

- **user**, with their own locked space;
- **family member**, a user in the same family group, sharing a family space;
- **guardian**, a parent responsible for a child's account until the child turns 18;
- **host**, anyone who runs a Flyp server for others: a family, an organisation for its employees, a community for
  its residents;
- **admin**, who runs a Flyp server for a host and keeps it healthy, and cannot open any space;
- **self-hoster**, admin and user of their own server;
- **key-trustee**, one of four people a user names to approve the recovery of their key;
- **legacy contact**, the address a user names to receive their space after their death.

## 2. Who it is for, and where it runs

**Anyone can host Flyp, the way anyone can run a Matrix server** (owner, 16 December 2026: "flyp will not follow
google. it goes matrix way"). The whole stack is open source. An organisation can host it for its employees, a
community for its residents, a family for itself. Flyp is not one company holding everyone's data.

- **The spaces are always private, whoever hosts.** The admin cannot see user data; privacy and data ownership are
  the conditions Flyp sets for every host, and what Flyp advises users to expect (owner, 18 December 2026: "employer
  can host but the spaces are always private. atleast thats whay flyp is suggesting and advises the users").
- **Flyp does not vet hosts. The app checks them** (owner, 18 December 2026). Every time it connects, the app checks
  what the host can prove and tells the person in plain words. It only reports; it never refuses to connect, and the
  person decides. See "Host checks" below.
- **Bring your own domain.** A person may take an address on the host's domain, but Flyp strongly advises their own
  domain, so their address stays theirs when they move hosts.
- **Moving is always the person's right.** See "Moving between hosts" below.

Flyp's own path, as one host among others (owner, 14 December 2026):

| Who | Where it runs | Does the hardware also keep the admin out? | Work item |
|:--|:--|:--|:--|
| One family, now | The maintainer's own machine at home; a rented server only as a pipe for mail and Matrix federation | No: the keys are real, but someone with full control of an ordinary running machine could read an open space | P6 |
| Friends invited to try | A server bought for it and kept in house, with memory encryption and a TPM inside the processor, running Flyp as a sealed appliance | Yes | P7 |
| The public | A sealed VM (AMD SEV-SNP) at AWS or Azure | Yes, and the hosting company too | P8 |

A user takes Flyp in one of three ways: an address on the host's domain (for Flyp's own server, a subdomain of the
project's domain, with its own mail records), their own domain brought to a host (advised), or their own Flyp
server. A user can move between the three, and between hosts, without losing anything.

Flyp's own family server runs on ordinary hardware, so the app's host check honestly reports there that the admin
could read an open space (owner, 18 December 2026: "keep it honest"). The report changes by itself when Flyp's own
server moves to sealed hardware (P7).

## 3. Setting it up from scratch

Nothing is built yet. The checklist is written by the pull requests that build each part (P6). Planned order:

1. The production machine and the test VM.
2. The base: sign-in, the database server, mail, chat, files, backups and monitoring.
3. Unified Threaded Communication.
4. Finance.
5. The rest.

## 4. The workflow

### Locked spaces

1. Each user's data lives in **their own locked space** on the server, encrypted with their own key: mail,
   contacts and calendar, files, notes, photos, documents, tasks, finance, their Unified Threaded Communication
   index, and their WhatsApp and Telegram links.
2. The key exists on the user's **phone and tablet** (one of each), in the device's security chip. When a device
   connects, it hands the key to the server and the space opens; the server then does its work (threads, sorting,
   photo recognition at night, document reading, office editing).
3. After a **server restart**, every space is closed. The server wakes each user's phone and tablet; the app checks
   that the request comes from the real server over the private network and sends the key. The device must have
   been unlocked once since it was switched on. On Android this is silent; on iPhone a small visible alert is used,
   because Apple does not guarantee silent wake-ups. Each release of a key appears in the user's own log.
4. A space **closes by itself** when neither the phone nor the tablet has connected for some days (default 7),
   after duress, or when the user locks it in settings. Mail arriving while a space is closed is stored sealed with
   the user's key until it opens.
5. **One family space per family** holds what belongs to the household: a family mailbox, household documents,
   joint finance, family albums and shared projects. It has its own key, held by every member's phone and tablet.
6. **Storage:** each space has its own storage area with a size limit; a family's spaces can share one pooled
   limit, which allows a family storage plan later. The admin sees sizes, never content.

### Sharing between spaces

1. Jointly owned things live in the family space.
2. A user can share part of their own space with another member: a mail folder, label or thread; a document tag or
   document; a finance account, budget or loan. Each share is read-only or read-and-act, appears in the other
   member's threads as "shared by" the user, can be withdrawn at any time, and every access is in the user's log.
3. A user can give one person **full delegation** over chosen apps (all mail, all documents, all finance), after a
   clear warning. The delegate never receives the key and works through the user's open space; duress closes it.
4. Flyp's own sharing layer carries shares between the separate app copies; files and photos use Nextcloud's own
   sharing between servers. Only a space's owner grants access; the admin cannot.

### Web client first

The web client is built first and the phone apps later (owner, 14 December 2026). Until the phone apps exist:

1. A user signs in with a passkey in the browser (the computer's or phone's passkey store, or a hardware key).
2. The space key is kept on the server, locked by a secret only the user's passkey can produce (the WebAuthn PRF
   feature); touching the passkey unlocks the space key in the browser and the space opens. The server never holds
   the unlocking secret.
3. After a server restart, spaces stay closed until each user next signs in on the web.
4. The duress lock is a duress PIN at web sign-in.
5. When the phone apps come, they hold the key as described below, and the passkey stays the web's way in.

### Signing in

1. **authentik** is the single front door for every app.
2. On a phone or tablet the Flyp app holds its own sign-in key in the security chip, released by fingerprint or
   face; it needs nothing from Google. Family members have **no passwords**.
3. On a desktop, the browser shows a code; the user scans it with their phone and confirms. The desktop holds no
   key. One desktop session at a time; it ends after 12 hours or 30 minutes without use (settings).
4. A working phone approves a replacement tablet, and a working tablet a replacement phone.
5. The admin's backup door is one local administrator account per tool, reachable only over the private network,
   for when authentik is down. It cannot open any space.

### Duress lock

1. Each user can switch it on. A duress PIN deletes the keys on the device, the server drops its copy, every session
   ends, the device cache is made unreadable and deleted, and the space closes.
2. The app shows, identically for every user: "The key on this device has been deleted. Your data can no longer be
   opened. If you nominated key-trustees, you can ask them to help you recover it." The device forgets the trustee
   list; the server keeps no list of who is whose trustee that it shows to anyone.

### Recovery with key-trustees (lost devices or after duress)

1. At registration the user names **4 key-trustees** by email address, marks **2 of them as more trusted**, and
   names **2 recovery addresses**. Trustees are not told. All six addresses must be outside this Flyp server.
2. The registration screen shows the warning below; the user cannot finish without confirming it.
3. To recover, the user asks trustees personally to visit the recovery page. Each trustee enters the user's Flyp
   address and their own email, proves the email is theirs with a code, and records consent. Trustees never learn
   whether they are on the list, who the others are, or the result; every step shows the same neutral message.
4. The user enters **either** recovery address. If at least 3 of the 4 trustees consented within **5 hours**, at
   least one of them is a more-trusted trustee, and the address matches one of the two, a recovery key is sent to
   the address entered. Otherwise nothing is sent, and the same neutral message is shown.
5. The account is notified when a recovery starts, and a signed-in device can cancel it. Attempts are limited per
   account (for example 3 recovery windows a week).
6. There is **no other way back**: no admin recovery, no recovery code, no password.
7. Every **3 months** (a setting, 1 to 6 months) Flyp asks the user to check that all six addresses still work.

Registration warning (draft wording):

> **Your key-trustees and recovery addresses.** If you lose your phone and tablet, or your key is deleted, this is
> the only way to get your data back. Neither Flyp nor anyone running this server can recover it for you.
> Whoever can read either recovery address, together with 3 of your trustees, can open all your data: use only
> addresses that belong to you or to people you trust completely. If 2 of your trustees cannot be reached, or
> both recovery addresses are lost, your data is lost forever. Your trustees are not told they have been chosen:
> tell them how recovery works. Use addresses outside this Flyp server. Every 3 months Flyp will ask you to check
> that all these addresses still work.
> ☐ I understand that these people and addresses are the only way back to my data.

### Legacy after death

1. At registration the user may name **one legacy contact address**, stored on the server and never shown, or
   choose "nobody", in which case the space stays locked forever.
2. After a death, the heir starts a legacy request on the Flyp website. Flyp mails the 4 trustees (the only case
   in which Flyp contacts them); each still sees only their own request.
3. At least 3 of the 4 consent within **14 days**, including a more-trusted trustee.
4. A **60-day waiting period** follows (a setting that cannot go below 60). Every day the account is warned on its
   phone and tablet and at both recovery addresses; one tap from a living user cancels it.
5. When the waiting period ends uncancelled, the recovery key goes to the stored legacy address.

### Children and leaving the family

1. A child's account has its own locked space. The parents are guardians, fixed among the child's trustees and
   recovery addresses, and may set limits (who the child can chat with, whether the WhatsApp link and finance are
   available). A parent's consent is an explicit, recorded step. At 18 the child takes full control and chooses
   their own trustees.
2. A member who leaves the family group takes their own space with them and may move it to another Flyp server.
   They lose the family space; what they added stays; they can export their part of joint finance. Shares and
   delegations to or from them end. Removing someone needs the person leaving, or two adult members, to confirm.

### Unified Threaded Communication (UTC)

1. Mail, Matrix chat, SMS, WhatsApp, Telegram and scanned paper mail come to one place, threaded **by contact and
   by subject**, on the server. Each source stays in its own tool; a small UTC service keeps an index of people,
   subjects, tags and links to the items, with one search across them, behind one API for the apps.
2. A contact card ties together one person's mail addresses, numbers and chat accounts; the app suggests matches
   and the user confirms them.
3. The user tags items from several people and channels into one subject; each item keeps its sender. A reply goes
   back the way the item came. A subject can also hold documents, tasks and payments.
4. Attachments, documents and photos are filed into the user's documents and photos; tasks and payments are picked
   out of messages and created in tasks and finance, linked back to their thread.
5. Copies on outside services are removed where those services allow it.
6. **One screener for every channel:** known contacts go straight into their threads; unknown senders that pass the
   checks wait in Requests; spam goes to Junk (emptied after a set time). Attachments from unknown senders are not
   processed until the sender is accepted. Blocking a contact blocks them on every linked channel.
7. Mail spam is filtered by Stalwart at home (sender checks, lists, a filter each user trains); the rented server
   passes on the sender's real address (PROXY protocol). Users can give each shop its own plus-address. WhatsApp and
   Telegram privacy settings are set once; SMS sender names separate bank and service messages from marketing.
   Matrix invitations from unknown accounts go to Requests.
8. The **WhatsApp link** is switched on by each user after a warning that WhatsApp can ban accounts that use
   unofficial clients; WhatsApp stays installed on the phone as the main device.

### Finance (Flyp's main selling point)

Built on **Sure** (AGPL-3.0), one instance with its own database inside each person's space, with Flyp's UTC in
front of it (owner, 18 December 2026: "go with Sure"; the check and the trial with Indian statements are in the
maintainers' records of 16 December 2026). Ghostfolio is the alternative on record for investments.

1. Bank and card transactions come from bank SMS (Android), mail alerts and statements; investments from the
   consolidated statements of CAMS, KFintech, NSDL and CDSL, with daily fund prices.
2. UPI payments are tracked; Flyp starts a payment by opening the user's own UPI app with the details filled in, and
   matches the confirmation back to the thread and the person. It never pays itself.
3. **Later, not in the first release** (owner, 18 December 2026): loans between friends and family (peer lending),
   recorded with schedules, reminders and settlement through UPI links. Flyp records; it never lends, holds or pools
   money.
4. Budgets, subscriptions, net worth, insurance policies and renewals, tax reports from investment statements, and
   family finance in the family space.
5. **Later, not in the first release** (owner, 18 December 2026): account aggregation, perhaps as an optional add-on
   through a regulated partner.
6. Not in Flyp: paying inside the app, running a lending platform, pulling credit scores.
7. The first release has accounts and transactions, transactions and tasks picked up from messages and mail,
   investment tracking, and UPI: scanning a UPI QR code, handing the payment to the person's UPI app and marking the
   result.

### Phones

1. The apps are thin: the server does the work.
2. Recent items are **cached** on the device, as in Telegram: a size limit and a keep-for period set by the user
   (defaults 2 GB and 30 days). Older items need internet. "Keep on this phone" pins an item. The cache is encrypted
   with the device's key.
3. Two Android builds: one without Google code (F-Droid or our own download), one for Google Play that may use
   Google's alert service if the user chooses (Google then sees when alerts arrive, never their content). Alerts go
   through our own alert server by default.
4. On Google phones: no Android backup to Google Drive for Flyp, keyboards asked not to learn, optional hiding of
   Flyp's screens from screenshots and the recent-apps preview.
5. The iPhone app follows the build and publishing setup of the maintainers' other project's iPhone app, once that
   exists. SMS cannot be read on iPhone; alerts go through Apple's service carrying no content.

### Host checks

1. Flyp publishes, for every release, a signed list of the exact fingerprints of genuine Flyp: the machine image
   and every app image it runs. Anyone can rebuild Flyp's own code and get the same fingerprints (see section 6).
2. Each time the app connects, it asks the host's machine for its own signed report of what it runs (on sealed
   hardware) and compares it with the list.
3. It shows the person one of three results (wording to be agreed with the owner as a screen table before it is
   built):

   | What the check finds | What the person is told (draft) |
   |:--|:--|
   | Genuine Flyp software on sealed hardware | fully protected |
   | Genuine Flyp software on an ordinary machine without sealed memory | the admin could read your data on this host |
   | Software that differs from what Flyp published | this host runs changed software |

4. The app only reports. It never refuses to connect (owner, 18 December 2026: "app should only report, not
   refuse").
5. What a machine cannot prove is not claimed: whether a host keeps backups, stays online, is honest about its
   country or hands over its disks.
6. People may use other apps (Matrix, JMAP mail and WebDAV clients). Encrypted chat works fully in other Matrix
   apps; mail, files and documents work while the person's space is open. The check is also published as a small
   open library and a separate checker, so other apps and people can run it.

### Several hosts, one home host

1. A person can spread their services over several hosts, each on a subdomain of their own domain that their DNS
   points where they choose, for example mail at one host and files at another (owner, 18 December 2026). One
   service is not split across two hosts.
2. One host is the person's **home host**: it holds their key and their threads (UTC), and reaches the services at
   the other hosts (owner, 18 December 2026: "yes, home host holds the key and threads").
3. A second host can keep a full encrypted copy of the space, so a move takes minutes: point DNS at the copy.

### Moving between hosts

1. **Moving is always the person's right** (owner, 18 December 2026: "migration is user's right, always").
2. The whole space is exported, still encrypted, and any Flyp host imports it. A host can never refuse or slow an
   export.
3. The export carries the key-trustees' encrypted shares, the trustee list, the two recovery addresses, the legacy
   contact and any running legacy waiting period. The new host carries a running waiting period on where it was, so
   a move cannot reset it. The old host deletes its copy once the move is confirmed, and the app shows the person
   that it did (owner, 18 December 2026: "ok, move them with the space export"). Trustees need do nothing.
4. People who took the host's domain get their mail and chat forwarded for a while after they leave.

### Device control

1. **Every phone and tablet, iPhone and Android: the app protects Flyp's data itself** (owner, 18 December 2026:
   "go with the app approach for iphone"). No device management is needed:
   - the person's list of their devices lives in their own space; removing a device there cancels its key at the
     home host at once, whether the device is on or off;
   - the app clears its own cache when it learns its key was cancelled; the duress lock deletes the key at once;
   - a short cache lifetime, and Face ID, a fingerprint or a PIN each time the app opens;
   - wiping the whole phone is left to the phone's own service (Find My on iPhone).
2. **MDMesh for de-Googled phones** (owner, 18 December 2026: "lets give mdmesh for the users who wish to bring
   degoogled phones to flyp"). A person who brings a de-Googled Android phone can enrol it with MDMesh at first
   setup, for full control (lock, wipe, apps, settings). Each person is the admin of only their own phones, from
   inside their own locked space; there is no admin above everyone. MDMesh's own multi-customer mode, with a
   super-admin who sees every customer's devices, is not used.
3. Apple's device management is not used: it needs a yearly Apple push certificate per person, signed only through
   a paid developer account or a third-party community service, for little beyond what the app does itself.

### Moving in

Each user can import their history: Google Takeout (Gmail, Photos, Contacts, Drive) and WhatsApp chat exports, so it
lands in the right threads and spaces from the first day.

## 5. The rules (logic)

| Rule | Decided |
|:--|:--|
| Every form of communication in one thread by contact and subject, done on the server; thin apps | owner, 13 and 14 December 2026 |
| The key is always a real key: per-user locked spaces from the first day | owner, 14 December 2026 |
| Three ways to use Flyp: a Flyp address, one's own domain, self-hosting | owner, 13 December 2026 |
| Flyp addresses on a subdomain of the project's domain | owner, 14 December 2026 |
| Family now; friends on an in-house sealed server; a sealed cloud VM before going public | owner, 14 December 2026 |
| People interact freely; chat across domains without a phone number | owner, 13 December 2026 |
| No onion routing; users reach the server only through the private network | owner, 13 December 2026 |
| Production on the maintainer's own machine, Ubuntu directly, data disks as an encrypted mirror unlocking automatically at home; the system disk not encrypted | owner, 13 and 14 December 2026 |
| The rented server is a plain pipe for mail and federation and stores nothing | owner, 14 December 2026 |
| One shared PostgreSQL server, a separate database per app | owner, 14 December 2026 |
| One family space per family; sharing by family space, partial shares and full delegation | owner, 14 December 2026 |
| Sign-in through authentik; the app's own key; no passwords for family members | owner, 14 December 2026 |
| Keys on one phone and one tablet; one desktop session with a phone scan | owner, 14 December 2026 |
| A restarted server wakes the devices, which send the key automatically | owner, 14 December 2026 |
| Duress lock with the agreed message | owner, 13 December 2026 |
| Recovery only through 4 key-trustees, 3 of 4 including a more-trusted one, within 5 hours, to one of 2 recovery addresses; a check every 3 months | owner, 14 December 2026 |
| Legacy contact after death; 14 days for consent, 60 days of waiting | owner, 14 December 2026 |
| Children with guardians; leaving the family as above | owner, 14 December 2026 |
| Photos in Nextcloud Memories, recognised at night by Recognize; no cloud AI | owner, 14 December 2026 |
| Tasks and projects in Vikunja; notes in Nextcloud Notes; one Notes and Tasks screen | owner, 14 December 2026 |
| Contacts and calendar in Stalwart; Matrix calls among family | owner, 14 December 2026 |
| Finance is the main selling point, with the scope above | owner, 14 December 2026 |
| Telegram-style cache on the phone | owner, 14 December 2026 |
| Android builds with and without Google; iPhone after the other project's iPhone app | owner, 14 December 2026 |
| Web client first, phone apps later; in the browser, passkeys open the spaces (WebAuthn PRF) | owner, 14 December 2026 |
| Anyone can host Flyp, the Matrix way; spaces always private whoever hosts; own domain advised | owner, 16 and 18 December 2026 |
| No vetting of hosts: the app checks each host and only reports, never refuses | owner, 18 December 2026 |
| Flyp's own family server reports honestly that the admin could read an open space | owner, 18 December 2026 |
| Services may sit at several hosts on one's own subdomains; the home host holds the key and the threads | owner, 18 December 2026 |
| Moving is always the person's right; recovery and legacy move with the space export | owner, 18 December 2026 |
| Devices protected by the app itself (iPhone and Android); MDMesh for de-Googled phones, each person the admin of their own | owner, 18 December 2026 |
| Finance on Sure; account aggregation and peer lending later, not in the first release | owner, 18 December 2026 |

**Considered and set aside (13 to 18 December 2026):**

- ~~Flyp-vetted hosts, with Flyp holding audit access to every host~~ (16 December 2026): replaced on 18 December
  2026 by the app's host checks. Audit by login would make Flyp the one party able to see everything, and vetting
  every host without fail is more than Flyp can promise.
- ~~"No subscribers, just a self-hosted stack"~~ (13 December 2026): replaced on 16 December 2026 by hosting by
  anyone, with spaces always private.
- ~~Apple's device management for iPhones~~: replaced by the app approach.
- ~~Firefly III, Actual~~ for finance: Firefly III fails the single sign-on and maintainer checks; Actual has no
  HTTP API.

- ~~End-to-end encryption with all the work done in the apps~~: it loses server-side threading, document reading,
  photo sorting and office editing, and makes the apps heavy.
- ~~Ordinary VM slices for friends~~: they protect users from each other, not from the admin.
- ~~Onion routing~~: replaced by the private network.
- ~~A rented server that stores mail~~: replaced by a plain pipe.
- ~~Immich~~ for now: heavier than needed; Nextcloud Memories with Recognize at night instead.
- ~~A cloud AI key for photos~~: photos never leave the server.
- ~~Nextcloud Deck~~: Vikunja has repeating tasks, reminders, subtasks and a timeline.
- ~~The phone stores nothing~~: replaced by the Telegram-style cache.
- ~~A recovery code, a hardware key or a second device as ways back~~: recovery is only through the key-trustees
  (a working phone or tablet still approves its replacement).

## 6. How the admin is kept out on the sealed server (P7, P8, P10)

- **Sealed appliance.** A fixed system image with no admin login, no remote shell and no way to add tools; only
  signed public releases install, after a delay; release builds can be repeated by anyone to the identical result.
- **Keys sealed to the unmodified software.** Maintenance, other software or a changed image cannot unlock spaces.
  Users are told exactly what happened, for example: "Maintenance on your server at 14:32 to 14:50. Your data stayed
  locked throughout and could not be read."
- **The admin log leaves the server** at once to users' devices as a chained record.
- **Physical protection:** memory encryption in the processor (AMD TSME or SME, Intel TME), a TPM inside the
  processor, a case-open switch that cuts power, and network-bound unlock.
- **In the cloud:** a sealed VM (AMD SEV-SNP); the apps check the processor maker's own proof before unlocking.

**What host checks commit Flyp to** (explained to the owner on 18 December 2026):

- **Hosts run Flyp's machine image exactly as delivered.** The sealed machine reports everything from its first boot
  step, so any change by a host shows as "changed software". Flyp ships one complete machine image per release and
  is responsible for its operating-system security updates on a steady schedule.
- **Flyp's own code builds identically every time** (exact versions, fixed dates in the files, no downloads during
  the build), and a second, separate machine rebuilds every release and must get the same fingerprints.
- **Apps Flyp does not write** are listed by the exact fingerprints of their official images; trust in what is
  inside them rests on their makers. Small ones may be rebuilt by Flyp later if there is a reason.
- **The signing key** for the list of genuine builds is kept offline, used only at release time and replaceable if
  it leaks, under an SOP.
- **Every release adds an entry** to the public list; older releases stay genuine until withdrawn, for example after
  a security flaw, which turns hosts still running them to "changed software".

**What remains, said plainly to users:** bugs in software while a space is open (the largest risk); users' own
devices and judgment; the builder of Flyp's releases; laboratory attacks on the processor; who communicates with
whom and when; copies kept by senders, recipients and outside services; legal orders; newly found processor flaws;
fire, theft and disk failure (reduced by encrypted off-site backups).

## 7. In the code

Nothing is built yet.

**Where each part runs:**

| Inside each locked space (one copy per space) | Shared once per server |
|:--|:--|
| Stalwart (mail, contacts, calendar; JMAP only), Nextcloud (files, notes, photos), Paperless-ngx, Vikunja, finance, the UTC index, the user's WhatsApp and Telegram links | Matrix (Synapse) and the call server, ONLYOFFICE's editing engine, the scan text reader, Recognize, authentik, PostgreSQL, monitoring, backups |

**Tools, each still going through "Choosing a tool" in `AGENTS.md` (P6):**

| Job | Choice | Alternative |
|:--|:--|:--|
| Mail, contacts, calendar | Stalwart | — |
| Chat and links | Matrix (Synapse) with WhatsApp, Telegram and SMS bridges | — |
| Files and editing | Nextcloud with ONLYOFFICE Docs; chosen over ownCloud Infinite Scale for its Notes, Memories, Recognize, ONLYOFFICE connector and sharing between servers | ownCloud Infinite Scale |
| Photos | Nextcloud Memories with Recognize | Immich |
| Documents | Paperless-ngx | — |
| Tasks, projects | Vikunja | Nextcloud Deck |
| Notes | Nextcloud Notes | — |
| Finance | Sure, or Firefly III with Ghostfolio, tried side by side with real Indian data; casparser for investment statements | building the ledger ourselves |
| Sign-in | authentik | — |
| Disk unlock | Tang on the test and backup machine | a typed passphrase |

**Settings named so far** (each with a default and an allowed range, decided in code when built): desktop session
length (12 hours) and idle time (30 minutes); space auto-close (7 days); address check reminder (3 months, 1 to 6);
recovery window (5 hours); recovery attempts (3 a week); legacy consent window (14 days); legacy waiting period
(60 days, not below 60); Junk retention; phone cache size (2 GB) and keep-for period (30 days).

Open: the tool checks, the finance trial, and the memory needed per locked space, measured on the test system (P6).

## 8. SOPs and related guides

To be written as each part is built (P6): inviting a family member, registering trustees and recovery addresses,
recovery, the legacy request, the duress lock, guardians and children, a member leaving, unlocking the data disks by
hand, the admin's backup door.

AI-assisted by Claude Code.
