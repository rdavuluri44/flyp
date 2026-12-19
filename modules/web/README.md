# Flyp web client

## Purpose

The browser side of Flyp: sign-in and registration with passkeys, registering a second passkey, unlocking the
user's space in the browser, and the duress message. After sign-in the home page shows **Messages**, the Unified
Threaded Communication screens (`src/lib/Utc.svelte`, calls in `src/lib/utc.ts`): threads by contact and by subject,
one thread with mail and chat items together (sender, channel, time), adding items to subjects, the reply box (which
says whether the reply goes by mail or in the same chat), Requests (accept, file into a subject, block), Junk (not
junk) and the contact card (rename, identities, "maybe the same person" suggestions, link, add an address or number,
block on every channel). All the work happens on the server; the browser only shows and asks.

The workflows and their rules: [sign-in and locked spaces](../../docs/guides/sign-in-and-locked-spaces.md),
[Unified Threaded Communication](../../docs/guides/unified-threaded-communication.md).

## How the space key is handled

All in `src/lib/crypto.ts`, with WebCrypto only:

- the space key is 32 random bytes made in the browser;
- for each passkey: wrapping key = HKDF-SHA-256 of the passkey's PRF output (salt: the passkey's credential id;
  info: `flyp/space-key-wrap/v1`); wrapped copy = AES-256-GCM of the space key (random 12-byte IV, additional data
  `flyp/space-key/v1`);
- only the wrapped copy is sent to the API. `stripPrf` removes the PRF output from every passkey response before it
  is posted; the API refuses a response that still has it;
- the space key stays in the page's memory only: reloading the page locks the space again until a passkey is used.

## Requirements

Node.js 26, a browser with passkeys and the WebAuthn PRF extension (see the guide for those known to work), and a
secure origin (HTTPS, or `localhost` in development).

## Configuration

| Build setting | Default | Meaning |
|:--|:--|:--|
| `FLYP_BRAND_DIR` | `branding/unformat` | Folder with `brand.json`, `logo.svg` and the favicons, copied into the build by `scripts/copy-brand.mjs`. A deployment points it at its own brand; colours become CSS variables |

The client has no operational settings of its own: the API's settings (for example the number of passkeys needed)
come from `/api/session` and `/api/settings`.

## Building and testing

```sh
npm ci
npm test          # Vitest: crypto helpers (with a fixed vector shared with the API's Python tests), passkey
                  # serialisation, the browser workflow against a pretend server, UTC helpers and calls
npm run check     # svelte-check (types)
npm run build     # static single-page app in build/, served by the Flyp API
npm run dev       # http://localhost:5173, with /api proxied to the API on port 8000
```

## Accessibility

Plain HTML forms with labels, a polite status region and an alert region for errors, focus moved to each new
screen's heading, visible focus outlines in the brand's accent colour, no colour-only information.

## Licence and branding

AGPL-3.0-or-later. The Unformat brand is the default look; see `branding/README.md` to replace it.

## AI-assisted development

Prepared with AI assistance (Claude Code).
