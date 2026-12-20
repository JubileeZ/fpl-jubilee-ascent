---
name: progress-updates
description: Close out shipped PRs/tasks, record progress across ROADMAP.md / docs/agents/current-state.md / opt-in Work Packets, compact bloated tracking docs, or audit doc drift. Invoke on milestone/PR closeout, phase advance, or doc size bloat.
---

# Progress updates

Owner map, budgets, archive rules → `docs/agents/progress.md`. Ground truth = git + disk, not chat.

## Steps

1. `git diff --name-only` + `git status --short`: list every changed code, config, command, and doc path.
2. Map each behavior/contract change to its single owner doc (`ROADMAP.md`, `docs/agents/current-state.md`, opt-in Work Packet for handoffs, or canonical owner doc per `progress.md`); edit in same commit. Pure refactor/test-only: no doc entry.
3. Compact in place or archive to `docs/archive/` when a live tracking doc nears budget; leave 1-line pointer. Never archive live `CONTEXT.md` / `CONTEXT-MAP.md`; never relocate ADRs from `docs/adr/`.
4. Delete scratch/temp dirs, finished Work Packets, `implementation_plan.md`, and `walkthrough.md`; run `bash tests/verify.sh`.

## Done when

- Every behavior-changing diff reflected in exactly one owner doc.
- No milestone prose duplicated across `ROADMAP.md` and `docs/agents/current-state.md` (nor buried in `CONTEXT.md` or `AGENTS.md`).
- `bash tests/verify.sh` exits `0`.
