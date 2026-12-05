# Release and promotion

## What it is for, and who uses it

Contributors bring a change to `main`; the owner decides what is merged.

## Setting it up from scratch

1. Keep `.github/workflows/check.yml` on `main`.
2. Protect `main`: changes only by pull request, the `check` job must pass, no force push, no deletion.
3. List the maintainers in `.github/maintainers.txt` and their GitHub private addresses in
   `.github/our-authors.txt`.
4. Open a test pull request and confirm the check runs.

## The workflow

1. Branch from `main` and make the change for one P item.
2. Open a pull request using the template. The checks run.
3. Once Flyp has a test site: deploy the branch there, validate it and write the tested commit in the pull request.
   Until then nothing is deployed.
4. The owner merges. A merge is not a release.
5. A failing check is fixed on the branch. Another author's commits wait for a maintainer's acceptance.

## The rules

| Rule | Decided |
|---|---|
| Branch → test → merge → `main` → production | owner, working agreements |
| The check must pass before a merge | owner, 5 December 2026 (P2) |

## In the code

`.github/workflows/check.yml`; the checks are described in `tools/README.md`.

## SOPs and related guides

[Pull request review and merge](../sop/pull-request-review-and-merge.md),
[Client identity guard](../sop/client-identity-guard.md).
