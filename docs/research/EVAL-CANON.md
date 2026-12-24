# Evaluation Canon (Session-Durable)

Agents starting any model, Candidate, or Champion work read this first. Topic notes hold evidence; this canon defines which metric governs each job.

## Data feasibility gate

Mandatory for every forecasting experiment. Before candidate code, define hypothesis, intended decision, development window, eligible population, forecast horizons, required inputs and outcomes, comparison metrics and minimum support. Check [Candidate Ledger](candidate-ledger/candidate-ledger.md) locks first. Use development data only for feasibility.

| Gate | Evidence required to pass |
|---|---|
| 1. Data availability | Open actual historical inputs and outcomes. Verify accessible files, schemas, identities and join keys. Inventory usable deadlines with all required sources together. |
| 2. Data quality | Measure eligible, matched, missing, duplicate, inconsistent and excluded rows by deadline and relevant cohort. Reconcile counts and document exclusions. |
| 3. Historical causality | Verify each input available by forecast issuance using dated sources, publication times and as-of joins. Separate settled targets from inputs. Exclude hindsight reconstructions and unsupported origins. |
| 4. Baseline replay | Reproduce current Champion on eligible origins with pinned model, settings and inputs. Check forecast parity against reference outputs or independent standard replay using predeclared tolerances. |
| 5. Experimental feasibility | Compare usable paired observations, distinct players, independent events and Gameweek coverage against predeclared support and precision requirements. Account for repeated forecasts and overlapping horizons. |
| 6. Prototype | Run smallest isolated candidate on matched development inputs. Show intended forecast changes above numerical tolerance, changed-row counts and preserved invariants. Stop inert variants. |
| 7. Full implementation | Proceed only after documented Gates 1–6 pass. Freeze comparison rules, variants, safeguards and stopping criteria before scoring. Verify implementation reproduces prototype behavior. |
| 8. Qualification | Apply applicable forecast accuracy, paired decision value, rolling, projection, historical filter and confirmation requirements below. Record verdict in research note and evaluation in ledger. Adoption requires separate explicit approval. |

Record each gate in topic note or linked companion with status (`PASS`, `FAIL`, `BLOCKED`, `PENDING`), dated input identities, reproduction command, measured result, threshold and evidence path. Cite shared evidence across variants only where assumptions and inputs match. Recheck affected gates when scope, data or baseline changes.

Stop at first failed, blocked or unevidenced prerequisite. Report missing evidence and recovery action. Permit data audits, collection, repair and baseline replay to clear blockers. Require Gates 1–5 before prototype. Synthetic tests, design approval and file presence alone cannot establish feasibility. Keep Active Validation sealed and preserve Historical Filter looks.

## Leakage & Annual Rolling Firewall

`ADR 0046`, `0047`, `0064`, `0066`, `0069`, `0071`, `0074`, `0076` · [Season Lifecycle](../../config/season_lifecycle.json):
- `2025-26` (`S-1`, seed `2024-25`): `development`.
- `2024-25` (`S-2`, seed `2023-24`, `position_id==5` excluded): untuned `historical_filter`.
- `2026-27` (`S`, seed `2025-26`): `active_validation` — zero training, tuning, or ideation; one-shot frozen finalists via `Randdalf/fplcache` `<= 24h` pre-deadline + `+24h` settled outcomes at `GW15`/`GW30`/`GW38`.
- **Historical `S-1`/`S-2` qualification (`ADR 0074`, `ADR 0076`):** **1-GW Common-State Paired Decision Value** (`50/50 Blended` primary + `Realized >= 0` co-check on `S-1`; `S-1` Standalone MPES `>= +10.0`, `>= 6` active GWs, `p_sup <= 0.10`; 1 variant per family on `S-2` clearing either superiority `blend50 > 0` & `realized >= 0` OR non-inferiority `t >= -1.50` on both + `S-2` `points_mse` 95% `ci_upper < 0.0`), mandatory **`K=3` Multi-Calendar Rolling Guardrail**, and **10/5 Projection Guard Tiers** under the `[35m, 65m]` **Capped xMins Risk Ramp** (`ADR 0074` also amends `ADR 0073` Layer 2 Stage 1 & Stage 2).
- **Dual-Tier & `S` confirmation:** Qualified finalists (`<= 2`, batch-before-freeze & `M=1` default, ranked `0.3*S1_paired_blend50 + 0.7*S2_paired_blend50`) elevate `#1` to `Provisional Active`; permanent Champion adoption on `S` requires independent rolling **Realized** net points with calibrated `kendall_pw_hac_t` `FWER <= 0.05` (`ADR 0070`), all 15 mandatory projection guards, and manual `adopt_champion`. Backtest features without snapshot stay point-in-time (`price`/`club` pre-target; `TERMINAL_PLAYER_COLUMNS` dropped).
- **Candidate Ledger:** [Screen before proposing, revisiting, or bundling a lever and record each evaluation](candidate-ledger/candidate-ledger.md).
- **Complementary Bundles:** [ADR 0075](../adr/0075-bundle-pool-admission-and-subset-selection.md) governs pool admission, predeclared subset comparisons, and selection before Historical Filter.

## Promotion & Model Selection (Production Gate)

| Job | Primary | Guardrails & Diagnostics | Authority |
|-----|---------|--------------------------|-----------|
| Historical Qualification (`S-1` Dev + untuned `S-2` Filter) | **1-GW Common-State Paired Decision Value** (`50/50 Blended` primary from Champion's verified `pre_state` bank under `[35m, 65m]` Capped xMins Risk Ramp; `S-1` MPES `>= +10.0`, `>= 6` active GWs, `p_sup <= 0.10`; 1-per-family `S-2` superiority `> 0` OR non-inferiority `t >= -1.50` + `points_mse` `ci_upper < 0.0`; `0.3*S1 + 0.7*S2` rank, `M=1` default) | **`Realized >= 0.0` co-check** (`S-1`) + triple-report (`realized \| process \| blend`); **mandatory `K=3` Multi-Calendar Rolling Guardrail** (rule-versioned non-GW4-WC calendars; `t_season < -1.50` / `-2.5 SE` `cold_start` / `-2.0 SE` `early_mid`/`late`); **10 Hard Core** (`PASS`) / **5 Micro-Event Tail** (`FAIL`-only) Projection Guards; fixed-`W_H = 4.1523` `hgw_decayed` diagnostic | [ADR 0076](../adr/0076-s2-two-path-non-inferiority-and-forecast-fidelity-gate.md) · [ADR 0074](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md) · [ADR 0073](../adr/0073-internal-minutes-baseline-v2-and-causal-availability-history.md) · [ADR 0071](../adr/0071-certified-solver-budget-and-milp-qualification-calibration.md) · [ADR 0066](../adr/0066-backtesting-and-promotion-foundation.md) |
| Active-Season `S` Confirmation / Candidate vs Champion | **Actual Native-Season Net FPL Points** (gross points minus official hit deductions) under independent 6-GW rolling Strategic transfer plan replay (`600s` certified `gap=0.0` cap, ADR 0071) from neutral GW1 ownership anchor; calibrated `kendall_pw_hac_t` with $\text{FWER} \le 0.05$ (`ADR 0070`) at `GW15`/`GW30`/`GW38` (`ADR 0069`) | All 15 `MANDATORY_GUARDS` (`backtesting/projection_guards.py`); Invariant Common Population Masks; Ledger Reconciliation; Early-Harm Fallback (`#186`/`#201` advisory); Supporting Diagnostics: Constrained Formation XI Regret, Squad Churn, Blended Eval Target, Process Points | [ADR 0070](../adr/0070-weekly-planner-selection-and-champion-adoption.md) · [ADR 0069](../adr/0069-annual-rolling-validation-and-dual-tier-promotion.md) · [ADR 0071](../adr/0071-certified-solver-budget-and-milp-qualification-calibration.md) · [ADR 0066](../adr/0066-backtesting-and-promotion-foundation.md) |
| Champion Signed Bias gate (Hits / no mean calibrate) | Realized `signed_bias` | `mae`, `minutes_bias` | [ADR 0033](../adr/0033-transfer-plan-hits-until-champion-bias.md) · [champion-signed-bias](champion-signed-bias-2025-26/champion_bias_summary.csv) `signed_bias` |
| Supporting totals diagnostics in research companions | Triple-report `realized` \| `process` \| `blend` | Formation XI Regret, Squad Churn | ADR 0044 · ADR 0054 · ADR 0066 |

## Verdicts vs Ledger Statuses & Adoption Authority

- **Four-way scientific verdicts (`ADR 0066`) vs Six-status Candidate Ledger (`[G2] #266`):** Scientific verdicts (`pass`, `fail`, `inconclusive`, `invalid`) remain distinct from ledger statuses (`open`, `historically_qualified`, `shipped`, `dead`, `inconclusive`, `invalid`). A valid test demonstrating regression or breaching an applicable calibrated material-harm floor earns a 1-year `dead` lock (`revisit_after = evidence_date + 1 year`; `never` for prediction-time-unavailable leakage). Negative point estimate, missed superiority bar, tie, or inconclusive guard alone never earns `dead`, though Hard Core `INCONCLUSIVE` still blocks qualification. `invalid` covers fixable contract/execution/inert defects without lock. `historically_qualified` = passed complete applicable historical evaluation (`S-1` + untuned `S-2` + guards, or Layer 2 two-stage gate); `shipped` = Champion adoption or production use only.
- **Manual Adoption Authority (`ADR 0066`):** Evaluation CLI and CI read-only. Legacy smoke/blended-XI comparisons diagnostic only; their `pass` fields cannot authorize promotion or new Dead Lever locks. Shared evaluator reconstructs candidate-bound replay evidence with complete guards and registered confirmation. Production adoption requires empirical admission, finalized registry, explicit approval reference, exact approved bundle hash, and expected current Champion; [operator workflow](../testing/operator-workflow.md). Bonferroni budget supported; chronological Holm rejected; FWER target requires valid calibrated inference.
- **Rejected as promotion primary:** Process-only; Blended without Realized/Process guardrails; single-gameweek unconstrained regret; component MAE; FPL `ep_*`.

## Event Component Gap Diagnosis

| Job | Primary | Diagnostics | Authority |
|-----|---------|-------------|-----------|
| Rank gap Event Component | **Realized** `mse_share` = $\mathrm{mean}(e_c\cdot e)/\mathrm{mean}(e^2)$ | Process G/A twins; Poisson-xGC CS/GC twins; `demotion_label` ∈ {`structural`,`variance`,`link-bias`,`no_twin`} | [champion-component-gap](champion-component-gap/champion-component-gap.md) · `component_gap_summary.csv` `mse_share` |
| Demotion thresholds | θ twin shrink ≥ **0.50**; τ \|signed_bias\| ≤ **0.05** | CS/GC shrink + large Realized bias → `link-bias` | Same note Method |
| Pools | `all` primary crown; `mins_60` rate check | Position `ALL` + GKP/DEF/MID/FWD secondary | Grill 2026-09-25 |

- **Rejected for component ranking:** component MAE; raw \|bias\| alone; relative bias; Blended/Process as component ledger primary; Extended Process Points (deferred).
- **Historical diagnosis:** [D2 report](champion-component-gap/d2-component-gap.md) (`def_xg_shrink_challenger`, native `2025-26`/`2024-25`, Oracle Participation State); [legacy full-forecast note](champion-component-gap/champion-component-gap.md).

## Glossary & Directory Pointers

- [Domain Glossary Map](../../CONTEXT-MAP.md) · [Evaluation & Research Glossary](../glossary/evaluation-and-research.md) (Rolling Replay Net Score, Neutral GW1 Ownership Anchor, Provisional Active, Blended Eval Target, Poisson-xGC Twin, Four-Way Scientific Verdicts, Immutable Attempt Registry, Model Champion / Candidate / Comparison Slate).
- [Research Directory & Topic Index](INDEX.md) · [Candidate Ledger](candidate-ledger/candidate_ledger.csv).
