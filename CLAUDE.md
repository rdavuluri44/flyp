# Instructions for Claude

The development and release policy in AGENTS.md is mandatory. Read it before making any change.

## Session routine

Two repositories: this public one (code, guides, `docs/decisions.md`) and a private operations repository holding
the work list (`docs/pending.md`), release log, handovers (`docs/handover-<date>.md`) and deliberations.

1. At the start of a session: read AGENTS.md, the newest private handover, the "How to use this list" and "Priority
   order" sections of `docs/pending.md`, and the open pull requests. Summarise briefly. The owner decides what starts.
2. After every merge, production change, incident or live change: update the private records and push them.
3. At session close: write or extend the day's private handover and push it.
4. When the private work list changes: run `tools/p_index.py`, then `tools/publish_p_list.py`, read its report, and
   open a pull request here with the published list.
5. Only open work is listed: close finished items with `tools/p_close.py`.

@AGENTS.md
