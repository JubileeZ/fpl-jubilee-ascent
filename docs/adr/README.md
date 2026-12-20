# Governing Architecture Decision Records

Active architectural ADRs by subsystem. Full archive in `docs/adr/`.

Evaluation rules → [Eval Canon](../research/EVAL-CANON.md) · System truth → [Current State](../agents/current-state.md).

## Modeling & Projections

- [ADR 0080](0080-champion-glm-def-l10-sup-k8.md) — Active Champion `glm_def_l10_sup_k8` (support-weighted schedule-adjusted Defence GLM).
- [ADR 0040](0040-calibrated-matchup-share-shrinkage.md) — Calibrated Matchup Share & neutral peripherals (amends [ADR 0037](0037-fdr-fallback-multiplier-neutral.md)).
- [ADR 0035](0035-trailing-start-window.md) — Trailing Start Window participation blend.
- [ADR 0026](0026-completed-club-fixtures-state-shrink.md) — Completed Club Fixtures & decoupled prior-season seed.
- [ADR 0024](0024-this-season-evidence-shrinkage.md) — This-Season Evidence ends Cold-Start.
- [ADR 0006](0006-fixture-first-projection-contract.md) — Fixture-first `(player_id, gameweek_id, fixture_id)` contract.
- [ADR 0003](0003-reconstruct-points-from-event-components.md) — Bottom-up Event Component scoring reconstruction.

## Optimization & Solver

- [ADR 0081](0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md) — Live Strategic `F3` outfield cover, GK risk, hit limit & chip waivers.
- [ADR 0067](0067-planning-horizon-architecture.md) — Planning Horizon (10-GW default, 12-GW limit, 19-GW hard cap).
- [ADR 0065](0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md) — Strategic FT schedule & penalty scaling (amended by [ADR 0074](0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md)).
- [ADR 0061](0061-strategic-variance-scenario-and-unconstrained-rename.md) — Strategic, Unconstrained & No-Hit arms (amends [ADR 0042](0042-must-arms-optimal-vs-no-hit.md)).
- [ADR 0057](0057-zero-gap-digest-caching-3-arm-transfer-plan.md) — HiGHS 0.0% gap & SHA-256 solve caching.
- [ADR 0030](0030-vendor-open-fpl-solver-highspy.md) — Vendored HiGHS MILP core.

## Dashboard & Data Pipeline

- [ADR 0084](0084-private-chatgpt-sites-dashboard.md) — Private dashboard on Sites, extends [ADR 0060](0060-one-streamlit-dashboard.md).
- [ADR 0052](0052-projection-parity-cli-dashboard.md) — CLI/Dashboard parity ([ADR 0072](0072-dashboard-minutes-cascade-and-split-backtesting.md)).
- [ADR 0032](0032-live-season-pin-official-only.md) — Official-only Live Season Pin + self-heal ([ADR 0036](0036-operational-pin-heal.md)).
- [ADR 0004](0004-cross-season-player-code-mapping.md) — Cross-season identity via permanent `code`.

## Evaluation, Minutes & Promotion

- [ADR 0083](0083-deterministic-minutes-compiler.md) — Deterministic Minutes Compiler & Layer 2/3a boundary.
- [ADR 0082](0082-planner-availability-evidence.md) — Planner availability evidence & hard DNP exceptions.
- [ADR 0078](0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md) — 2026-27 transitional PR gate & live capture.
- [ADR 0076](0076-s2-two-path-non-inferiority-and-forecast-fidelity-gate.md) — Layer 1 `S-2` two-path Historical Filter.
- [ADR 0075](0075-bundle-pool-admission-and-subset-selection.md) — Bundle Pool admission & subset selection.
- [ADR 0074](0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md) — Evaluation reform, `[35m, 65m]` Risk Ramp & guards.
- [ADR 0073](0073-internal-minutes-baseline-v2-and-causal-availability-history.md) — Internal Minutes Baseline v2 & Causal Availability History.
- [ADR 0071](0071-certified-solver-budget-and-milp-qualification-calibration.md) — Certified `600s` solver budget.
- [ADR 0070](0070-weekly-planner-selection-and-champion-adoption.md) — Weekly planner selection & adoption ([ADR 0077](0077-champion-adoption-gate9-pilot-attestation.md)).
- [ADR 0069](0069-annual-rolling-validation-and-dual-tier-promotion.md) — Annual rolling validation & Dual-Tier promotion.
- [ADR 0068](0068-two-axis-pre-execution-candidate-review.md) — Two-axis pre-execution candidate review.
- [ADR 0066](0066-backtesting-and-promotion-foundation.md) — Backtesting & promotion foundation.
