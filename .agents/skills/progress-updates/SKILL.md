---
name: progress-updates
description: Close out shipped PRs/tasks, compact bloated tracking docs, or audit doc drift across ROADMAP.md, docs/agents/current-state.md, and canonical owner docs. Invoke on milestone/PR closeout, phase advance, or doc size bloat.
---

# Progress Updates

Owner map, budgets, archive rules → [progress.md](../../../docs/agents/progress.md). Ground truth = git + disk, not chat.

## Steps

1. `git diff --name-only` + `git status --short`: list every changed module, config, command, dashboard, research path.
2. Map each behavior/contract change to its single owner doc (progress.md table); edit that doc in same commit. Pure refactor/test-only: no doc entry.
3. Compact in place or archive to `docs/archive/` when a routing doc nears budget; leave 1-line pointer.
4. Delete scratch (`.tmp/agent/`, finished Work Packets, `implementation_plan.md`, `walkthrough.md`); run `bash tests/verify.sh` (includes `tests/check_docs.py`).

## Done when

- Every behavior-changing diff reflected in exactly one owner doc.
- No milestone prose duplicated across `ROADMAP.md` and `current-state.md`.
- `bash tests/verify.sh` exits `0`.
