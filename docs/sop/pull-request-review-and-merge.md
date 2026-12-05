# Pull request review and merge

- **Purpose:** only reviewed, agreed work reaches `main`.
- **Who:** the maintainer (or their agent) reviews; the owner decides and merges.
- **When:** for every pull request.

## Steps and checks

1. The pull request names its P item. Without one, only the owner may grant an exception.
2. Check for overlapping open pull requests and changes on `main`; bring material conflicts to the owner.
3. List commits by other authors or from other pull requests and name them to the owner.
4. Check that the `check` job passed and that the test evidence is written in the pull request.
5. The owner merges.

## Record

Merges are recorded in the private operations repository. An accepted outside commit is named on an
"Accepted outside work: <ids> (<who, when>)" line.

## When it goes wrong

Outside work that reached `main` without acceptance is an incident: tell the owner, record it and let the owner
decide whether it stays.
