# Dated injury continuity in Broad Pool Shield

2026-12-16 · [Diagnose and backtest Layer 2 Broad Pool Shield continuity fixes on S-1 and untuned S-2](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/355) · [ADR 0074 §3](../../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md)

**Decision** — Keep `SP_Soft_Shield_M1` unchanged. Route fringe caps and tenured recovery curves to Layer 3a with Availability Evidence Receipt. All three S-1 variants miss required immediate active MAE improvement. No S-2 filter look, K=3 guardrail, production change or inference about unknown-return / doubtful curves.

## Reproduction

From repo root with empirical mirrors and archived seed present, use fresh `.tmp/agent/shield-continuity/`. Staging checks pinned fixture hashes and retrieves missing historical fixture files. No live news. Offline unit test requires no archive.

```sh
uv run pytest -q tests/test_shield_continuity_research.py tests/test_historical_qualification.py
uv run python docs/research/internal-minutes-baseline/continuity_runner.py
```

- [Runner](continuity_runner.py) · 2025–26 GW1–38, six-week horizon truncated at GW38. Pinned [fixture captures](../candidate-ideation/s1_historical_fixture_sources.csv) and pre-deadline bootstrap per origin. Prior completed matches and availability history strictly before origin. 2024–25 only as prior-season seed, managers excluded. No 2026–27 inputs.
- Hold `glm_def_l10_sup_k8`, M1 allocation, seed, fixtures, market, untimed flags and suspensions fixed. Assert baseline sparse-map equality with production at each deadline. Rerun full model after overrides. Host probe 4 performance cores, 16 GiB, serial-safe, one replay at a time, up to four workers.
- Closest [prior tests](internal-minutes-baseline.md) — Track A C2 changed depression threshold. Track B / [ledger](../candidate-ledger/candidate_ledger.csv) targeted cleared or healthy players. Here only current `i` with dated return inside forecast window. No Bucket A/B/D-lite or unflagged restoration.

## How to diagnose

Inspect [curve counts](continuity_diagnosis.csv). Unit = (forecast origin, player, target GW), repeated forecasts included. Compare minutes **per fixture** after M1, before prediction. Skip blanks, divide doubles by fixture count. Retain production return GW and following calendar GW for ramp. Count changes in final GW totals separately (`t05_changed_xmins`, `t0_changed_xmins`, `t0_changed_xp`).

1. **Fringe spike** — Production applies 20/65 even without tenure. `above_native` counts non-tenured ramp estimates above native minutes. `fringe_cap` takes minimum of original ramp and native total. No external CSV in historical replay. Spikes fall from 283/312 to 0/312.
2. **Post-return drop** — Production restores full fit below 45 native minutes per fixture, otherwise hands back to native. `below_ramp` counts later tenured estimates below same forecast’s observed ramp peak. `tenure_floor` bounds ramp by `S = min(89, fit_mins × healthy start_rate)`, preserves zero-chance lock, then uses `min(89, max(S, previous per-fixture minutes, native per-fixture minutes))`. Drops fall from 116/779 to 0/779.
3. **Starter restriction** — `starter_floor` applies same rule only at healthy start rate ≥ 0.65. Starter drops fall from 93/401 to 0/401. Remaining 23 drops outside restriction. Both floors allow stronger native forecasts to persist. 14/401 starter estimates exceed S, so exact convergence remains separate compiler decision.

Lower defect counts ↓, ideal zero. Changed counts and exposure counts descriptive. Counts cover six-week replay only. Ten-week compiler invariants require separate verification.

## Stage 1

[Minutes and guards](continuity_stage1.csv) · All 18 same-week dated returns stay at zero. No next-week xMins or xP changes across 38 deadlines. Immediate active MAE 17.0511 minutes, false starts 15.990%, Brier 0.23410, xP RMSE 1.9261 in every arm. Clustered points MSE guard passes throughout.

| Arm | Active MAE t=0..5 ↓ | False starts t=0..5 ↓ | Changed xMins | Failed checks |
|---|---:|---:|---:|---|
| `shield` | 20.4913 | 27.100% | 0 | Reference |
| `fringe_cap` | 20.4231 | 26.891% | 283 | Immediate MAE tie |
| `tenure_floor` | 20.3835 | 26.703% | 985 | Immediate MAE tie |
| `starter_floor` | 20.4641 | 27.101% | 374 | Immediate MAE tie, horizon false starts |

[Scoring implementation](../../../commands/evaluate_minutes.py) · Player-fixture active MAE = mean absolute error where predicted or actual minutes > 0. False starts = percentage of predicted starters (normalized start probability ≥ 0.5) who did not start. Brier = mean summed squared probability error across start/sub/DNP. xP MAE and RMSE = mean absolute and root mean squared points errors for active clubs. All lower ↓, ideal zero. Require strict active MAE improvement at both horizons, immediate Brier non-degradation, immediate points MSE non-inferiority, immediate false starts within +0.25 percentage points and no horizon increase. Immediate xP MAE diagnostic only.

## Paired Strategic MILP

[Season deltas](continuity_paired.csv) · [Deadline audit](continuity_deadlines.csv) · Diagnostic only after Stage 1. Baseline rolls from neutral opening ownership. At each deadline both solvers receive identical pre-state and fixed chip calendar. Certified Strategic H=6, 600 s limit, one thread, target gap zero. Evaluate first decision only, including hits. No cumulative candidate squad divergence.

Delta = sum of candidate minus baseline net points over deadlines. Realized = actual FPL points, Process = event-based process points, blend50 = equal-weight mean. Higher ↑, ideal positive. Require blend50 > 0 and Realized ≥ 0. Nonzero GW count, transfers, XI overlap and captain agreement descriptive. Fixed-denominator decayed rollout (`W_H=4.1523`, truncated before future Wildcard) supporting diagnostic only, higher ↑, ideal positive.

| Arm | Realized Δ | Process Δ | Blend50 Δ | Nonzero blend GWs | Decayed blend Δ | Harm p |
|---|---:|---:|---:|---:|---:|---:|
| `fringe_cap` | 0 | 0 | 0 | 0 | 0 | 1.000 |
| `tenure_floor` | −10 | −2.470 | −6.235 | 3 | +6.748 | 0.172 |
| `starter_floor` | 0 | −0.030 | −0.015 | 1 | −0.760 | 0.154 |

All 114 pairs OPTIMAL. Same baseline state hash across arms per deadline. Fringe cap retained all transfers and captains. Both floors changed GW5 decisions with identical realized points and −0.015 blend50. Broader floor also changed scores at GW16 (89 → 88, +1.465 blended) and GW17 (92 → 83, −7.685 blended). Positive decayed result cannot substitute for first-week value.

**Scientific verdict and ledger** — Inconclusive for all three. Qualification failed. Too few changed scores to establish harm. `p_harm_blend50` = one-sided lower-tail Student-t probability from [Kendall PW-HAC](../../../backtesting/evidence_statistics.py) on weekly blended deltas. Lower ↓ strengthens evidence of regression, ideal near zero for detecting harm. No Dead Lever lock. No joint arm tested.
