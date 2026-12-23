# Active Task: transfer-planner-v2-phase-2

- **Status:** In Progress
- **Objective:** Resolve Phase 2 shared refresh and live review decisions.
- **Acceptance:** Linked resolutions for ingestion, sync, blind review, compiler, audit and rollback.
- **Issue/Ticket:** [Phase 2 live review](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/423) · [Decision index](../../docs/product/transfer-planner-v2.md#wayfinder-decision-index)

## Work Packet (SFDBN)

- **Status:** Shadow implementation complete. Live validation pending.
- **Files:** ROADMAP.md, docs/product/transfer-planner-v2.md, docs/research/transfer-planner-v2/
- **Decisions:** Keep three responsibilities. Retain production queue pending live evidence.
- **Blocked:** None for planning.
- **Next:** Use Wayfinder for [shared fetch timing](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/427). Check status and claim before work. Coordinate with [Champion adoption and season rollover](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/416) A1–A2.

- 2A shared official ingestion on personal main. Separate Site and planner consumers. Preserve independent half-hourly evidence checks.
- 2B plan `live-football-data` sync, freshness, retention and recovery. Keep historical availability and protected validation separate.
- 2C blinded live review, calibration, audit and rollback. No automatic adoption or scheduled LLM.

All five maps exist. Resolve one decision per session. Check “Blocked by” links. Keep later delivery gated on evidence.

- Read [product handoff](../../docs/product/transfer-planner-v2.md), [refresh and storage](../../docs/research/transfer-planner-v2/transfer-planner-v2.md#shared-refresh-and-data-storage), [replay](../../docs/research/transfer-planner-v2/discovery-replay.md), [review criteria](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/413).
- Phase 1 implemented in 29530ce7. Comparison source `docs/research/transfer-planner-v2/discovery_summary.csv`, lag 4, shadow30 vs production, columns `recall`, `hit_gains`, `hit_losses`. Check lag 0 loss regression. Retrospective proxy only.
- Start with blinded review per [.agents/skills/transfer-planner/minutes-review.md](../skills/transfer-planner/minutes-review.md). Keep shadow opt-in. Unknown fitness → review both rivals, leave minutes unchanged. Measure workload where available. No scheduled Codex research.
- Personal GitHub only. One official fetch on main, independent Site and planner consumers. Keep private squad, credentials and overrides local. No publication to Agoda.
- Phase 1 merged via [PR 415](https://github.com/JubileeZ/fpl-jubilee-ascent/pull/415). GitHub full suite passed. Windows run had 33 failures including permissions, receipt hashes and certification drift.
