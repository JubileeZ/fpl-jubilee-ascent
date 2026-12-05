# Current Implementation State

Shipped behavior, active constraints, and open gaps. Next work → [Roadmap](../../ROADMAP.md#active-work).

## Active now

- **Priority** — Manual Champion Adoption operator sign-off after sealed `M=1` finalist rollout. [Wayfinder map](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/297) · [Finalist slate](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/302)
- **Season roles** — 2025-26 Development (`S-1`), 2024-25 untuned Historical Filter (`S-2`), 2026-27 sealed Active Validation (`S`). Frozen live confirmation under ADR 0069/0070. [Season lifecycle](../../config/season_lifecycle.json) · [Operator workflow](../testing/operator-workflow.md)
- **Model selection** — Confirmed Champion `def_xg_shrink_challenger`. Sole Provisional Active `bundle_292_minutes_goals`, sealed for `2026-27`. Exact projection parity with pinned issue-292 prototype. Explorer serves Provisional Active. Weekly Transfer Planner uses verified settled-points leader when available, else Confirmed Champion. [Selection config](../../config/model_selection.json) · [Finalist model](../../models/bundle_292_minutes_goals.py)
- **Champion adoption** — Gate 9 pilot attested under ADR 0077. Read-only preflight `10/10` with certified v2.0 protocol, `600s`, gap `0.0`. Production `CHAMPION_ADOPTION_LIVE_ENABLED=false`. [Pilot report](../testing/champion-adoption-pilot-report.md) · [Frozen evidence](https://github.com/JubileeZ/fpl-jubilee-ascent/tree/validation-evidence)

## Open gaps

- **Checkpoint replay evidence.** Frozen registry and protocol retained. Producer-ready `2025-26` Development admissions and trace unavailable in freeze; admissible `2026-27` common checkpoint prefix required separately. `bootstrap-s1-baseline` permitted for `2027-28` transition only. [Operator workflow](../testing/operator-workflow.md)
- **Operator sign-off.** Confirm season, finalist, protocol and certification digests, and checkpoint cadence before explicit live activation. [Finalist slate](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/302)
- **Checkpoint scheduling.** Collector supports scheduled collection when enabled. Replay and adoption requests remain manual. [Collector workflow](../../.github/workflows/validation-collector.yml) · [Request workflow](../../.github/workflows/champion-adoption-request.yml)
- **Rollover.** GW38 carryover rule for an ahead but unconfirmed finalist undecided. 2027-28 native SeasonRules alignment and protocol hash pending official rules. [Season rollover decision](../adr/0069-annual-rolling-validation-and-dual-tier-promotion.md)
- **Availability calibration.** Snapshot-backed nonzero-chance Feature Contract calibration pending. Opt-in operational hard DNP applies next-GW 0% chance. [ADR 0056](../adr/0056-operational-zero-availability-hard-dnp.md)

## What exists

- **Data and projections.** Official-only Live Season Pin, processed-table self-heal, Club Fixture shrinkage, and Trailing Start Window. Calibrated Matchup Share → Club Strength → neutral for fixture scaling. Modified FDR used for difficulty. [Data dictionary](../data_dictionary.md) · [Pin recovery](../adr/0036-operational-pin-heal.md) · [Minutes model](../adr/0035-trailing-start-window.md) · [Matchup Share](../adr/0040-calibrated-matchup-share-shrinkage.md)
- **Minutes Cascade.** Dashboard/CLI parity for `SP_Soft_Shield_M1`, Causal Availability History, and sparse availability overrides. E1 `ADR 0074` re-evaluation verified Layer 2 Buckets A/B/D-lite fail gated `S-2` paired (opt-in flags stay `False`); `hdecay_070`, `xmins_robust_med`, `m1_gkp_soft_w50` entered `S-1` Bundle Pool. Oracle Participation State reserved for diagnostic backtests. [ADR 0072](../adr/0072-dashboard-minutes-cascade-and-split-backtesting.md) · [ADR 0073](../adr/0073-internal-minutes-baseline-v2-and-causal-availability-history.md) · [Layer 2](../research/internal-minutes-baseline/internal-minutes-baseline.md) · [Layer 1](../research/candidate-ideation/e1-layer1-minutes-screen.md)
- **Dashboard.** Native Streamlit Transfer Planner, Explorer, Research, and Model Methodology at `http://127.0.0.1:8000`. Persistent draft and job recovery, shared heavy-job queue, separate Explorer What-If. Legacy HTTP compatibility helpers retained. [Dashboard guide](../product/dashboard-usage.md) · [ADR 0060](../adr/0060-one-streamlit-dashboard.md)
- **Transfer solver.** HiGHS zero-gap default and deterministic caching. Strategic, Unconstrained, and No Hit arms. Capped xMins Risk Ramp, horizon-scaled Free Transfer Value, and multi-set chip planning. Plan scenarios stored separately from Dashboard Data Contract. [Solver decision](../adr/0057-zero-gap-digest-caching-3-arm-transfer-plan.md) · [Strategic Free Transfer calibration](../research/strategic-ft-calibration/strategic-ft-calibration.md) · [Planner guide](../product/streamlit-transfer-planner.md)
- **Weekly minutes review.** Club scan and ranked leads, full User Squad audit for unflagged risks, one-fixture outfield or goalkeeper overrides before solve. [Planner workflow](../../.agents/skills/transfer-planner/SKILL.md) · [Outfield evidence](../research/outfield-return-minutes/outfield-return-minutes.md) · [Goalkeeper evidence](../research/first-choice-minutes-override/first-choice-minutes-override.md)
- **Backtesting and evidence.** Causal forecasts, empirical admission, independent rolling live-confirmation replay, and operator-run checkpoint reconstruction. Historical qualification uses Common-State Paired Decision Value, Multi-Calendar Rolling Guardrail, and Projection Guard Tiers. [Foundation verification](../testing/foundation-delivery.md) · [Operator workflow](../testing/operator-workflow.md) · [Historical evaluation canon](../research/INDEX.md#eval-canon-session-durable)

## Evidence and operating references

- **Completed work** — [Roadmap evidence](../../ROADMAP.md#completed-milestones-and-evidence) · [Historical session logs](../archive/2026-11-18-session-history.md)
- **Candidate outcomes** — [Current ledger dispositions](../research/candidate-ledger/candidate_ledger.csv) · [Pre-slate search](../research/candidate-ideation/pre-slate-search-2026-11-21.md) · [Learned score](../research/candidate-ideation/component-score-head.md) · [Static attack](../research/candidate-ideation/static-attack-qualification.md) · [EXT-38](../research/candidate-ideation/ext38-deadline-backtest.md) · [EXT-39](../research/candidate-ideation/ideas/EXT-39-lagged-bps-and-ict-signal-check.md)
- **Commands and verification** — [README](../../README.md) · [Agent commands](../../AGENTS.md) · [Testing guide](../testing/README.md) · [Model catalog](../model_name.md) · [Documentation map](../README.md)

Windows stdout — use `configure_utf8_stdio()` for non-ASCII CLI text. Test subprocesses — use `sys.executable`; preserve pytest `pythonpath = ["."]`.
