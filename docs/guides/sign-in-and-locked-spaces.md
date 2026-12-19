# Sign-in and locked spaces in the web client

**First slice, built for the test system** (P3, 14 December 2026). The design it follows is the Flyp design guide
(P6): "Web client first", "Locked spaces", "Signing in", "Duress lock" and "Recovery with key-trustees".

## 1. What it is for, and who uses it

A **user** signs in to the Flyp web client with passkeys, not a password. Each user's **space** (their data) is
locked with a **space key** that only their passkeys can unlock, in their own browser. The **admin** runs the server
and cannot open any space: the server stores only copies of the space key that are encrypted ("wrapped") with
secrets the passkeys produce and the server never sees.

Example: Asha creates her account on her laptop with the laptop's passkey, then adds her security key as a second
passkey. Each passkey holds its own wrapped copy of her space key. Next week she signs in on the laptop; touching
the passkey unlocks the space key in the browser and her space opens.

## 2. Setting it up from scratch

1. Deploy the base (proxy with HTTPS, PostgreSQL) on the test system.
2. Run `deployment/web/deploy.sh` as root on the test machine (see `deployment/web/README.md`): it creates the
   database `flyp_api`, generates the API's secrets on the machine, builds the image and starts `flyp-api` behind
   the proxy at `https://app.<test domain>`.
3. On each computer that will use the test system, trust the test system's certificate authority (passkeys refuse
   a certificate the browser does not trust).
4. Open `https://app.<test domain>`, choose "Create an account", and follow the prompts. Register a second passkey
   when asked.
5. Optional: set a duress PIN on the home page.

## 3. The workflow

### Registering (user)

1. The user enters a Flyp name and their display name and chooses "Create a passkey".
2. The browser creates a passkey, asking it for the **PRF** feature with the user's PRF salt (sent by the server).
3. The browser removes any PRF output from the passkey's response and sends the response. The server checks it,
   creates the account and the first passkey, and signs the user in.
4. The browser asks the user to touch the same passkey once more. This proves the passkey to the session and gives
   the browser that passkey's PRF output (most passkeys give it only when used, not when made).
5. The browser makes a new random space key, wraps it with a key derived from the PRF output, and stores the wrapped
   copy on the server.
6. The space now has 1 of 2 copies: the browser shows "Register a second passkey". The user adds another passkey
   (another device, a security key): it is made, then touched once, and the browser wraps the same space key for it.
   With 2 copies (setting `min_passkeys`) the space is set up.

If a passkey offers no PRF, the browser says so in plain words; the account exists but has no space until a passkey
with PRF is added ("Register a second passkey" screen, which then starts the space).

### Signing in (user)

1. The user enters their Flyp name (and a PIN only if they use a duress PIN) and touches a passkey.
2. The server checks the passkey, starts a session and returns that passkey's wrapped copy.
3. The browser unwraps the space key with the passkey's PRF output; the space is open in this browser.
4. Reloading the page keeps the session but locks the space: the user touches a passkey to open it again.

### Sessions

- One web session at a time per user (setting `desktop_sessions_max`): a new sign-in ends the older session.
- A session ends after 30 minutes without use (`session_idle_minutes`) and 12 hours after sign-in, used or not
  (`session_absolute_hours`).
- Signing out ends the session and forgets the space key in the browser.

### Duress lock (user)

1. On the home page the user can set a **duress PIN** (digits only, at least 6) or switch it off.
2. If someone forces the user to sign in, the user enters the duress PIN in the PIN field and touches their passkey
   as usual.
3. The server checks the passkey first (a PIN alone does nothing), then deletes every wrapped copy of the space key,
   ends every session of that user and marks the space closed.
4. The browser forgets everything and shows, identically for every user:
   "The key on this device has been deleted. Your data can no longer be opened. If you nominated key-trustees, you
   can ask them to help you recover it."
5. Later sign-ins still work, but the space stays closed and cannot be set up again over it: recovery with the
   key-trustees (not built yet) is the only way back.

A wrong PIN signs the user in normally, so the field gives nothing away.

### Exceptions

| What happens | What the user sees | What to do |
|:--|:--|:--|
| The passkey has no PRF | "This passkey cannot unlock a Flyp space…" | Add a passkey that offers PRF (see "Browsers and passkeys") |
| All passkeys lost | Cannot sign in | Recovery with key-trustees (not built yet). No admin recovery exists |
| A changed or wrong wrapped copy | "Your space could not be unlocked with that passkey." | Use another passkey |
| Session ended | "Your session has ended. Please sign in again." | Sign in |

### Browsers and passkeys

From the web-client tool check (14 December 2026, third-party test reports, not our own tests): PRF works with
passkeys in Chrome and Edge on Windows 11 (with the February 2026 update), Chrome on Android with Google Password
Manager, Safari 18 and later with iCloud Keychain, 1Password, Proton Pass and KeePassDX; Bitwarden only partly;
Windows 10 and Firefox for Android without Google Play services not at all. A synced passkey (iCloud Keychain,
Google Password Manager, 1Password) carries its PRF secret to every device of that account, so that provider account
becomes part of who can open the space: an owner decision still to record.

## 4. The rules (logic)

| Rule | Decided | Why |
|:--|:--|:--|
| Web client first; passkeys with PRF open the spaces in the browser | owner, 14 December 2026 (design guide) | Phone apps come later |
| The server never receives a PRF output or a space key; a passkey response that contains anything named `prf` is refused before it is checked or stored | owner's design, 14 December 2026; built in P3 | The PRF output unwraps the space key |
| One wrapped copy of the space key per passkey; a copy is never replaced, only added | P3, 14 December 2026 | An overwrite (by mistake or by an attacker with a session) could lock the user out |
| A wrapped copy is stored only for a passkey the session has just used (sign-in or "touch again") | P3 | Proves the browser held that passkey when it wrapped the key |
| A space counts as set up with at least `min_passkeys` copies (default 2) | owner's brief for P3, 14 December 2026 | Losing one passkey must not lose the space |
| One web session at a time; 30 minutes idle, 12 hours at most (settings) | owner, 14 December 2026 (design guide) | |
| The duress PIN counts only with a verified passkey; it deletes the wrapped copies and ends every session; the agreed message is shown word for word | owner, 13 December 2026 (design guide); stub built in P3 | |
| A space closed by duress cannot be set up again over itself | P3 | Recovery with key-trustees is the only way back |
| Sign-in for an unknown name returns options that look real | P3 | Sign-in does not reveal who has an account |
| At most 10 passkeys per user (twice the highest `min_passkeys`) | P3 | Bounds the stored data; not an operational choice |
| Wrapping construction: HKDF-SHA-256 (salt: credential id, info `flyp/space-key-wrap/v1`) and AES-256-GCM (additional data `flyp/space-key/v1`), version 1 | P3, see `docs/decisions.md` | |

**Still to decide (P6):** what the duress PIN field should look like for users who have no PIN; whether a
synced passkey is acceptable (see above); the desktop sign-in by phone scan, which replaces passkey sign-in on
desktops once the phone apps exist.

## 5. In the code

| Part | Where |
|:--|:--|
| API, all calls | `modules/flyp-api/flyp_api/app.py` |
| PRF rule, PIN hashing, duress message | `modules/flyp-api/flyp_api/security.py` (`refuse_prf_output`, `DURESS_MESSAGE`) |
| Settings with defaults and ranges | `modules/flyp-api/flyp_api/settings.py` |
| Tables and migrations | `modules/flyp-api/flyp_api/models.py`, `modules/flyp-api/migrations/` |
| Browser crypto (wrap, unwrap, strip PRF) | `modules/web/src/lib/crypto.ts` |
| Passkeys in the browser | `modules/web/src/lib/webauthn.ts` |
| The browser workflow | `modules/web/src/lib/flow.ts`, `modules/web/src/routes/+page.svelte` |
| Test deployment | `deployment/web/` |

### Settings

Set in the deployment's environment until the admin screen exists; a value outside its range stops the API at
start-up. Changed by the admin.

| Setting | Default | Range |
|:--|:--|:--|
| `min_passkeys` | 2 | 1 to 5 |
| `desktop_sessions_max` | 1 | 1 to 5 |
| `session_idle_minutes` | 30 | 5 to 240 |
| `session_absolute_hours` | 12 | 1 to 24 |
| `challenge_seconds` | 300 | 60 to 600 |
| `duress_pin_min_length` | 6 | 6 to 12 |

### Refusal codes

| Code | Status | Meaning |
|:--|:--|:--|
| `origin_refused` | 403 | A changing call did not come from the web client's own origin |
| `prf_output_posted` | 400 | The passkey response still contains `prf`; nothing was checked or stored |
| `bad_credential` | 400 | The passkey response is not an object |
| `bad_encoding` | 400 | A value is not valid base64url |
| `username_invalid` | 400 | Names: 2 to 32 small letters, digits, `.`, `_`, `-`, starting with a letter or digit |
| `username_taken` | 409 | The name is in use |
| `challenge_invalid` | 400 | Unknown, used or expired challenge (each is used once) |
| `passkey_not_verified` | 400 | The passkey response did not verify (or the name or passkey is unknown) |
| `not_signed_in` | 401 | No session |
| `session_expired` | 401 | The session ended (idle, too old, replaced, signed out, closed) |
| `passkey_exists` | 409 | That passkey is already registered |
| `too_many_passkeys` | 409 | The user has 10 passkeys |
| `unknown_passkey` | 404 | Not one of this user's passkeys |
| `passkey_not_proven` | 403 | This session has not used that passkey, so it may not store its wrapped copy |
| `bad_wrapped_key` | 400 | The wrapped copy has the wrong size or version |
| `wrapped_key_exists` | 409 | That passkey already has a wrapped copy |
| `space_closed_by_duress` | 409 | The space was closed by the duress PIN |
| `pin_invalid` | 400 | The duress PIN must be digits only and at least `duress_pin_min_length` long |

`modules/flyp-api/tests/test_settings.py` checks that every setting and refusal code in the code appears here.

## 6. SOPs and related guides

- Flyp design guide (P6): the design this slice follows.
- SOPs still to write (P6 list): registering trustees and recovery addresses, recovery, the duress lock.

AI-assisted by Claude Code.
