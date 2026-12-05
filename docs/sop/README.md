# Standard operating procedures (SOPs)

Every step the system relies on a **person** to do or check, because no code enforces it, has a written SOP here.
One SOP per procedure, written for **roles**: purpose, who, when, what is checked, what is recorded and where, and
what to do when it goes wrong. Client names, host names, accounts and contacts go in the private companion.

| SOP | Who |
|:--|:--|
| [Pull request review and merge](pull-request-review-and-merge.md) | owner, maintainer or their agent |
| [Client identity guard](client-identity-guard.md) | maintainer |
| [Upstream watch findings and licence changes](upstream-watch.md) | maintainer |
| [Computer and account setup](computer-and-account-setup.md) | each contributor, maintainer |
| [Work list publication and event records](work-list-and-records.md) | maintainer |

Account settings every person who merges or pushes sets before their first contribution (GitHub, Settings, Emails):
"Keep my email addresses private" and "Block command line pushes that expose my email".

## Inventory of manual steps (study of 5 December 2026)

From the decision log, work list, guides, tools and private records.

| Step a person does or checks | SOP, or why none |
|---|---|
| Review and merge of a pull request, acceptance of outside work | Pull request review and merge |
| Client identity search and new fingerprints | Client identity guard |
| Account email settings, computer Git identity, adding a maintainer | Computer and account setup |
| Acting on upstream releases, advisories and licence changes | Upstream watch findings |
| Publishing the work list, closing items, recording events, handovers | Work list publication and event records |
| Protecting `main` when a repository is set up | left out: once, in the release guide's setup checklist |
| Refreshing the copy of the working agreements in `AGENTS.md` | left out: done by the owner's publication tool, whose own instructions cover it |
| Deployment, rollback, backups, access, leavers | not yet: nothing runs (P3) |
