# Goalkeeper Rare-Event & Save-Rate Shrinkage (`S-1` Paired Evaluation)

**Updated**: 2026-12-21T20:47:00+07:00
**Data stamp**: `2025-26` (`S-1`) certified replay through GW38 (`protocol_hash=7bc8557e2483...`, `2026-27` sealed, `0` `S-2` looks)
**Season**: `2025-26` (`S-1` Dev Season only)
**Status**: Active (`A2` Bundle Pool open; `A1` inconclusive; `0/4` standalone `S-1` pass; `S-2` preserved)
**Purpose**: Evaluate whether shrinking rare events (`penalties_saved`, `own_goals`) and GKP `saves` toward as-of position means inside an isolated `GlmDefL10SupK8Model` subclass eliminates illusory GKP transfer churn and improves `ADR 0074` 1-GW Common-State Paired Decision Value for the `2027-28 GW1` Champion slate.
**Scope**: Isolated candidate evaluation only (`docs/research/gk-rare-event-save-shrinkage/candidate_model.py`, `SHA256: 07fe59e512fcc3329cf895dec9b573afce1de0396049d3800116c4434b6bd561`). Zero edits to `features/builder.py`, `models/`, `config/model_selection.json`, or live `2026-27` Champion. Locked Candidate Ledger Rows 72 (`def_08_*`) and 108 (`ext_19_*`) untouched; explicit operator override applied to Row 69 (`Rare-event pooled rates bundle`, extended to GKP own goals).
**Related**: [Wayfinder Map #393](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/393) · [#397](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/397) · [#398](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/398) · [#399](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/399) · [ADR 0065](../../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md) · [ADR 0074](../../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md) · [ADR 0075](../../adr/0075-bundle-pool-admission-and-subset-selection.md) · [ADR 0076](../../adr/0076-s2-two-path-non-inferiority-and-forecast-fidelity-gate.md)
**Artifacts**: [s1_standalone_summary.csv](s1_standalone_summary.csv) · [s1_decision_diffs.csv](s1_decision_diffs.csv) · [candidate_model.py](candidate_model.py) · [run_s1_screen.py](run_s1_screen.py)

## Sources

- **Repository data**: `data/archive/2025-26/processed/*.parquet` via `docs/research/candidate-ideation/run_s1_replay.py` (Champion rolling bank `glm_def_l10_sup_k8`, `protocol_hash=7bc8557e2483...`).
- **Evaluation canon**: [EVAL-CANON.md](../EVAL-CANON.md), [candidate-ledger.md](../candidate-ledger/candidate-ledger.md), [compute-scaling.md](../../agents/compute-scaling.md).

**Source boundary**: All metrics derived exclusively from causal `2025-26` (`S-1`) replay outputs. `2024-25` (`S-2`) was not read or spent; `2026-27` (`S`) remains strictly sealed.

## Agent Prompt

```text
Full redo docs/research/gk-rare-event-save-shrinkage/gk-rare-event-save-shrinkage.md

1. Re-read EVAL-CANON.md, candidate-ledger.md, and ADR 0074/0075/0076.
2. Verify SHA256 of docs/research/gk-rare-event-save-shrinkage/candidate_model.py matches s1_standalone_summary.csv source_sha256.
3. Re-run `uv run python -u docs/research/gk-rare-event-save-shrinkage/run_s1_screen.py --workers 1` if evidence needs regeneration.
4. Preserve S-2 (2024-25) look unless a standalone or cross-family bundle clears S-1 Dev Gate PASS.
5. Regenerate companion tables from `s1_standalone_summary.csv` (`variant`, `family`, `sum_delta_blend50`, `sum_delta_realized`, `sum_delta_process`, `sum_delta_hgw_decayed_blend50`, `nonzero_delta_gws_blend50`, `hac_p_sup_blend50`, `guards_passed_count`, `prefix_rows_ok`, `points_mse_delta`, `s1_dev_gate_status`, `bundle_pool_eligible`) and `s1_decision_diffs.csv` (`variant`, `gameweek`, `chip`, `delta_blend50`, `delta_realized`, `transfers_diff`, `xi_added`, `xi_removed`); keep `candidate_ledger.csv` synchronized.
6. Remove temporary dirs under .tmp/agent/ before finishing.
```

## Method

**Method type**: Causal `ADR 0074` 1-GW Common-State Paired Decision Value screen & conditional `ADR 0075` cross-family bundle check (`H=6`, `target_gap=0.0`, `600s` certified cap, `[35m, 65m]` Capped xMins Risk Ramp).

**Inputs**:
- Baseline Champion: `glm_def_l10_sup_k8` (`config/model_selection.json`), rolling bank `GW1–GW38`.
- Predeclared Candidate families in [candidate_model.py](candidate_model.py):
  - **Family A1 (rare-event shrinkage, Row 69 operator override):** Direct shrunk-rate replacement of GKP `per90_penalties_saved` and all-position `per90_own_goals` (incl. GKP) toward as-of position mean with `0.95` decay and $K \in \{3600, \infty\}$ pseudo-minutes (`a1_rare_k3600`, `a1_rare_kinf`).
  - **Family A2 (pure player-level GKP save shrinkage, distinct from locked Rows 72 & 108):** Ratio scaling `(rate_K / rate_360).clip(0.2, 5.0)` on GKP `per90_saves` toward as-of GKP mean with `0.95` decay and $K \in \{1080, 1800\}$ pseudo-minutes (`a2_saves_k1080`, `a2_saves_k1800`).

**Procedure**:
1. Built Champion `glm_def_l10_sup_k8` rolling `pre_state` bank across `2025-26` `GW1–GW38`.
2. Evaluated all 4 standalone variants on identical causal `pre_state` bank via `run_s1_screen.py`. Initial 4-way concurrent run oversubscribed HiGHS (`4 × 11 = 44` processes on 12 physical cores) causing `TIME_LIMIT` on GW3/GW4; re-ran sequentially (`--workers 1`) reusing cached Champion bank and projections.
3. Audited 14-row prefix parity (`audit_historical_prefix.py`), projection non-inertness (`audit_projection_effects.py`), 10/5 tiered projection guards (`compare_historical_replays.py`), and weekly scores (`export_development_weekly_scores.py`).
4. Applied `ADR 0075` cross-family bundle check: requires `>= 1` Bundle-Pool-eligible variant from **both** `A1` and `A2`.

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **50/50 Blended Delta** | `sum_delta_blend50` | $\sum_{g=1}^{38} (0.5 \Delta\text{Realized}_g + 0.5 \Delta\text{Process}_g)$ | Higher $\uparrow$ | $\ge +10.0$ (`MPES`) | Primary `ADR 0074` 1-GW paired decision value |
| **Realized Delta** | `sum_delta_realized` | $\sum_{g=1}^{38} (\text{Realized}_{\text{cand},g} - \text{Realized}_{\text{champ},g})$ | Higher $\uparrow$ | $\ge 0.0$ | Mandatory co-check against realized score harm |
| **Process Delta** | `sum_delta_process` | $\sum_{g=1}^{38} (\text{Process}_{\text{cand},g} - \text{Process}_{\text{champ},g})$ | Higher $\uparrow$ | $> 0.0$ | Process-twin component of 50/50 blended delta |
| **Horizon-Decayed Blended Delta** | `sum_delta_hgw_decayed_blend50` | Sum of discounted 6-GW planned blended score deltas | Higher $\uparrow$ | $> 0.0$ | Secondary horizon-weighted value diagnostic |
| **Nonzero Active GWs** | `nonzero_delta_gws_blend50` | Count of GWs with $\|\Delta\text{Blend50}_g\| > 10^{-9}$ | Higher $\uparrow$ | $\ge 6$ | Support breadth across season |
| **HAC Superiority p-value** | `hac_p_sup_blend50` | One-sided HAC test of $H_0: \mu_{\Delta\text{Blend50}} \le 0$ | Lower $\downarrow$ | $\le 0.10$ | Statistical significance gate (`ADR 0074`) |
| **HAC Harm p-value** | `p_harm` | $1 - \text{hac\_p\_sup\_blend50}$ (one-sided test of $H_0: \mu_{\Delta\text{Blend50}} \ge 0$) | Higher $\uparrow$ | $> 0.05$ | Harm check distinguishing `dead` vs `inconclusive` |
| **Points MSE Delta** | `points_mse_delta` | $\text{MSE}_{\text{cand}} - \text{MSE}_{\text{champ}}$ on settled players | Lower $\downarrow$ | $< 0.0$ (95% CI $< 0$) | Overall point-forecast accuracy change |
| **Tiered Guards** | `tiered_projection_guards_ok` | 10 Hard Core `PASS` and 0 Micro-Event Tail `FAIL` | True | `True` (`15/15`) | Projection fidelity & non-regression check |
| **Prefix Parity** | `prefix_rows_ok` | Exact hash/outcome parity rows over `GW1–7` (2 arms) | Exact | `14/14` | Causal leakage & determinism certificate |

Supporting `EVAL-CANON.md` totals diagnostics `Formation XI Regret` and `Squad Churn` are not emitted by the `ADR 0074` `paired_summary.json` harness and remain unreported here.

**Validation boundary**: Strictly `S-1` (`2025-26`). `S-2` (`2024-25`) untouched (`0` looks spent); `2026-27` sealed.

## Project interpretation

### Decision rules

- Standalone `S-1` `PASS` requires `sum_delta_blend50 >= 10.0`, `sum_delta_realized >= 0.0`, `nonzero_delta_gws_blend50 >= 6`, `hac_p_sup_blend50 <= 0.10`, `tiered_projection_guards_ok == True`, and `prefix_rows_ok == 14`.
- `ADR 0075` Bundle Pool admission requires `sum_delta_blend50 > 0.0`, `sum_delta_realized >= 0.0`, `tiered_projection_guards_ok == True`, `prefix_rows_ok == 14`, and `inert == False`.
- Cross-family `A1+A2` bundle test runs only if both families have `>= 1` Bundle-Pool-eligible variant.
- Untuned `S-2` look is spent only when a standalone or bundle clears `S-1` `PASS`.

## Findings

### Evidence (`s1_standalone_summary.csv`, `evidence/standalone/*/projection_guards.csv`)

| Variant | Family | `sum_delta_blend50` | `sum_delta_realized` | `sum_delta_process` | `hgw_decayed_blend50` | Nonzero GWs | `hac_p_sup_blend50` | Guards | Prefix | `points_mse_delta` (95% CI) | Gate Status | Bundle Pool |
|---|---|---:|---:|---:|---:|---:|---:|---|---|---:|---|---|
| `a1_rare_k3600` | A1 | `-10.995` | `-11.0` | `-10.99` | `+1.264` | `3` | `0.918884` | `15/15` | `14/14` | `-0.000249` (`[-0.001045, +0.000546]`) | `reject` | `False` |
| `a1_rare_kinf` | A1 | `-10.995` | `-11.0` | `-10.99` | `+1.072` | `3` | `0.918884` | `15/15` | `14/14` | `-0.000110` (`[-0.001160, +0.000939]`) | `reject` | `False` |
| `a2_saves_k1080` | A2 | `+5.000` | `+5.0` | `+5.00` | `+0.768` | `2` | `0.249750` | `15/15` | `14/14` | `-0.000670` (`[-0.001043, -0.000297]`) | `bundle_pool_eligible` | `True` |
| `a2_saves_k1800` | A2 | `+5.000` | `+5.0` | `+5.00` | `+2.036` | `2` | `0.249750` | `15/15` | `14/14` | `-0.000927` (`[-0.001453, -0.000402]`) | `bundle_pool_eligible` | `True` |

Key component MSE shifts (all 95% CIs strictly `< 0`, proving shrinkage improves statistical calibration):
- **`a1_rare_k3600`:** `penalties_saved_points_mse` `-0.000298` (`[-0.000435, -0.000162]`); `own_goals_points_mse` `-0.000121` (`[-0.000149, -0.000092]`).
- **`a1_rare_kinf`:** `penalties_saved_points_mse` `-0.000305` (`[-0.000490, -0.000119]`); `own_goals_points_mse` `-0.000125` (`[-0.000161, -0.000090]`).
- **`a2_saves_k1080`:** `saves_points_mse` `-0.000098` (`[-0.000176, -0.000020]`); `bonus_points_mse` `-0.000027` (`[-0.000043, -0.000012]`); `points_mse` `-0.000670` (`[-0.001043, -0.000297]`).
- **`a2_saves_k1800`:** `saves_points_mse` `-0.000113` (`[-0.000225, -0.0000003]`); `bonus_points_mse` `-0.000036` (`[-0.000058, -0.000013]`); `points_mse` `-0.000927` (`[-0.001453, -0.000402]`).

Decision-level attribution ([s1_decision_diffs.csv](s1_decision_diffs.csv)):
- **`A1` (`k=3600` and `k=inf` identical 3 GWs):** `GW16` (`-8.050` blend50 / `-9.0` realized; outfield own-goal cascade swapping `Woltemade(714)` vs `Calvert-Lewin(691)` and keeping `Virgil(373)`), `GW24` Wildcard (`-0.900` / `0.0`; `Mukiele(694)` vs `Ballard(531)`), `GW28` Free Hit (`-2.045` / `-2.0`; `Petrović(67)` vs `Kelleher(101)`).
- **`A2` (`k=1080` and `k=1800` identical 2 GWs):** Purely GKP decisions — `GW4` Wildcard (`-2.0` / `-2.0`; `Henderson(253)` vs `Vicario(565)`) and `GW36` (`+7.0` / `+7.0`; starting `Raya(1)` over `Darlow(341)`).

### Alternatives

- **Cross-family `A1+A2` bundle:** Skipped under `ADR 0075` because `A1` produced `0` Bundle-Pool-eligible variants (`0` vs `2` in `A2`).
- **Solver-side opt-in `gk_transfer_friction=1.5`:** Shipped as opt-in in Workstream 1 ([ADR 0065](../../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md), [workstream1_sweep_summary.csv](../ft-policy-validation/workstream1_sweep_summary.csv)): across all 3 discount modes (18 pairs), cut non-chip GK transfers `59%` (`49 -> 20`, mean `-7.61` pts/traj); under `horizon` alone (6 pairs), `15 -> 6` (`-60%`), `min_gw_score 17.0 -> 25.0`, mean `-17.67` pts/traj. Default kept `0.0`.

## Decision

**Verdict**: Do **not** advance any variant to `S-2` (`2024-25`) or promote for `2027-28 GW1`: `0/4` cleared standalone `S-1` Dev Gate `PASS`, and `A1+A2` bundle is ineligible (`0` `A1` qualifiers). Keep live `2026-27` Champion `glm_def_l10_sup_k8` unchanged.

**Recommended action**:
- Record `a2_saves_k1080` and `a2_saves_k1800` as **`open`** (Bundle Pool entries) in `candidate_ledger.csv` — both improved `points_mse`, `saves_points_mse`, and `bonus_points_mse` with 95% CIs strictly `< 0` and delivered `+5.0` blend50 (`+5.0` realized) on pure GKP decisions.
- Record `a1_rare_k3600` and `a1_rare_kinf` as **`inconclusive`** (blank `revisit_after`, no new dead lock) — improved component MSE with `15/15` guards and positive `hgw_decayed_blend50`, but `-10.995` on 3 GWs (`p_sup=0.919`, `p_harm=0.081 > 0.05`).
- Preserve the `2024-25` (`S-2`) look untouched (`0` looks spent).
- When composing future `2027-28 GW1` Champion slate bundles, consider pairing `a2_saves_k1800` (stronger MSE gain `-0.000927` and `hgw_decayed_blend50 +2.036`) with an orthogonal outfield/defence Bundle Pool lever.

**Trigger / kill switch**:
- Re-open standalone GK shrinkage only when paired in a qualifying cross-family bundle or evaluated under a multi-season `S-1` pool once `2026-27` closes.

## Risks and unknowns

- Single-season `S-1` decision value on rare-event and GKP save shrinkage moves only `2–3` GWs (`nonzero_delta_gws_blend50`), so statistical power for `MPES = +10.0` is inherently low standalone even when MSE improves significantly (`p < 0.05`).
- `A1` affected outfield `own_goals` (`GW16`/`GW24`), creating an `-8.050` outfield transfer cascade unrelated to GKP churn; isolating `A1` strictly to GKP `penalties_saved` / `own_goals` was not tested in this predeclared grid.
- Historical `Row 69` (`def_05_06_*`) remains `dead` under its original 2026-09-29 lock; this evaluation ran under explicit operator override for Workstream 2.

## Refresh checklist

- [x] `Updated` uses ISO 8601 timestamp with timezone.
- [x] `Data stamp` identifies current evidence cutoff.
- [x] `Season` and scope remain accurate.
- [x] Sources and validation boundary explicit.
- [x] Source synthesis and Project interpretation separate.
- [x] Unvalidated claims / preserved `S-2` look labeled.
- [x] Agent Prompt remains runnable and points to stable slug.
- [x] Scratch files removed from `.tmp/agent/`.
