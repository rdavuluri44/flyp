# Upstream watch findings and licence changes

- **Purpose:** new releases, advisories and licence changes of what we pin are looked at.
- **Who:** the maintainer or their agent.
- **When:** at the start of each session, and when the daily "Upstream watch" run fails.

## Steps and checks

1. Read the run's output. A source that could not be checked is run again.
2. **Advisory:** read it, compare with the pinned version and our use, and record date, link, version and
   disposition. A high or critical flaw in what we ship blocks a release unless the owner accepts it in writing.
3. **Release:** read the notes and recommend to the owner: upgrade now, schedule or ignore.
4. **Licence:** read the licence file. If it is not an acceptable open-source licence, stay on our version, tell the
   owner at once and plan the replacement. A stronger copyleft is for the owner to review first.
5. After the owner's "go", update `deployment/upstream-watch.json` and `docs/open-source.json` by pull request.

## Record

The pull request, and the private records for the owner's decision.

## When it goes wrong

If the run stops appearing, enable the scheduled workflow again in GitHub's Actions page.
