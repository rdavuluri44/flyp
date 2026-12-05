# Work list publication and event records

- **Purpose:** the public work list and the private records stay true.
- **Who:** the maintainer or their agent.
- **When:** whenever the private work list changes; after every merge, production change, incident or live change.

## Steps and checks

1. Edit the private list, refresh the index and publish with the private publication tool.
2. Read its report: every substitution, and a clean leak scan.
3. Open a pull request here with the generated files.
4. Check that the hourly job recorded each merge. Incidents, deployments, rollbacks and manual changes are recorded
   with the private record tool in the same session.
5. At session close, write the handover.

## Record

The private operations repository.

## When it goes wrong

A failed publication writes nothing: fix the source line and publish again. A merge missing from the ledger: run the
job by hand and check its result.
