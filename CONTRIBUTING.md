# Contributing

Thank you for helping. Every change follows one path (see `AGENTS.md`, which is mandatory):

**your branch (in your fork) → pull request and checks → test site (once there is one) → owner merges → `main` →
production.**

The code is public under AGPL-3.0 (see `LICENSE`); by contributing you agree that your contribution is licensed the
same way.

## How to contribute

1. **Fork** this repository (only the maintainers push here).
2. Create a branch in your fork from `main`.
3. Make the change.
4. Run the checks:
   ```
   python tools/check_repository.py
   python tools/check_client_identity.py
   python tools/run_unit_tests.py
   ```
5. Open a **pull request** to `main` using the template.

**Your commits are reviewed on their own pull request.** The check lists every commit whose author is not one of the
maintainers and stays red until the owner has accepted that work; only a maintainer writes the
`Accepted outside work:` line. Please do not build your branch on another person's open pull request.

## Rules

- No secrets, personal data or client identity in Git.
- Respect licences; keep notices and attributions.
- AI assistance is welcome and must be disclosed in the pull request.
