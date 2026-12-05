# Client identity guard

- **Purpose:** no client identity or personal address becomes public.
- **Who:** the maintainer or their agent.
- **When:** before every push to this repository, and when a new client identifier appears.

## Steps and checks

1. Search the diff, the commit messages and the pull request text for client identifiers.
2. Check the author name and address of new commits: a neutral name and the GitHub private address.
3. For a new identifier: add it to the private list, generate its fingerprint with
   `python tools/check_client_identity.py --make`, and commit only the fingerprint line.

## Record

The plain list stays in the private repository.

## When it goes wrong

If an identifier reaches this repository: tell the owner at once, open a work item, remove it from the current
files, and let the owner decide whether the history is rewritten.
