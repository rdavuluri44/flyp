# Workflow guides

One guide per workflow: how the work flows, the rules behind it, and where the code enforces them. The rule behind
them is "Every decision written down" in `AGENTS.md`.

Each guide is written for roles, not names. Client identity, host names, addresses and people stay in the private
companion. A pull request that changes a workflow's behaviour updates its guide in the same pull request.

## How every guide is laid out

1. **What it is for, and who uses it.**
2. **Setting it up from scratch:** a numbered checklist.
3. **The workflow:** who does what, in which order, and what happens on each exception.
4. **The rules (logic):** one line per rule, with who decided it, when and why. A replaced rule stays, struck
   through, with what replaced it and when.
5. **In the code:** the files, calls, refusal codes and settings.
6. **SOPs and related guides.**

## Guides

| Guide | Covers |
|:--|:--|
| [Flyp design](flyp-design.md) | What Flyp is, end-to-end encryption, threads, the rules and their limits |
| [Work list and records](operations-work-list-and-records.md) | P items, decisions, the public and private records |
| [Release and promotion](operations-release-and-promotion.md) | Branch, checks, review, merge |
| [Open source and upstream watch](operations-open-source.md) | Credits, tracking, releases, advisories, licences |
| [Apps and locked spaces](apps-and-spaces.md) | The space template, the mail front, chat, office editing, sign-in for the apps |
| [Sign-in and locked spaces](sign-in-and-locked-spaces.md) | Passkeys with PRF, wrapped space keys, sessions, the duress PIN (web client) |
| [Unified Threaded Communication](unified-threaded-communication.md) | The UTC index, taking in mail and chat, the screener, contact cards, subjects, replies |
| [The test system](operations-test-system.md) | Proxy and certificates, shared database, sign-in, monitoring |
