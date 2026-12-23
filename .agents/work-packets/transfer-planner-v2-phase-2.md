# Active Task: transfer-planner-v2-phase-2

- **Status:** In Progress
- **Objective:** Chart Phase 2 live review and shared refresh.
- **Acceptance:** Phase 2 map linked from roadmap with review, audit, storage and rollback criteria.
- **Issue/Ticket:** Predecessor #411

## Work Packet (SFDBN)

- **Status:** Shadow implementation complete. Live validation pending.
- **Files:** ROADMAP.md, docs/product/transfer-planner-v2.md, docs/research/transfer-planner-v2/
- **Decisions:** Keep three responsibilities. Retain production queue pending live evidence.
- **Blocked:** None for planning.
- **Next:** Bind packet, read linked sources, chart Phase 2 with Wayfinder.

Resume Phase 2 with Wayfinder. Chart one new map for live review, shared refresh, audit and rollback. Link from ROADMAP.md and [Phase 1 map](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/411).

- Read [product handoff](../../docs/product/transfer-planner-v2.md), [refresh and storage](../../docs/research/transfer-planner-v2/transfer-planner-v2.md#shared-refresh-and-data-storage), [replay](../../docs/research/transfer-planner-v2/discovery-replay.md), [review criteria](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/413).
- Phase 1 implemented in 29530ce7. Comparison source `docs/research/transfer-planner-v2/discovery_summary.csv`, lag 4, shadow30 vs production, columns `recall`, `hit_gains`, `hit_losses`. Check lag 0 loss regression. Retrospective proxy only.
- Start with blinded review per [.agents/skills/transfer-planner/minutes-review.md](../skills/transfer-planner/minutes-review.md). Keep shadow opt-in. Unknown fitness → review both rivals, leave minutes unchanged. Measure workload where available. No scheduled Codex research.
- Personal GitHub only. One official fetch on main, independent Site and planner consumers. Keep private squad, credentials and overrides local. No publication to Agoda.
- Local Windows checks: 20 focused tests passed, 21 gate checks passed with ADR index LF. Full suite 1618 passed, 33 failed including Windows permissions, receipt hashes and certification drift. Check GitHub CI before rollout.
