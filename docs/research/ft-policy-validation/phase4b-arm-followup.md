# Phase 4B Follow-Up: Unconstrained & No Hit on Moderate `terminal_v2` Policies

**Updated**: 2026-12-15T03:03:28Z  
**Data stamp**: `2024-25` & `2025-26` causal H=10 Champion (`glm_def_l10_sup_k8`) snapshots + native `player_performances.parquet` (`2026-27` sealed, untouched)  
**Season**: `2024-25` (`historical_filter`), `2025-26` (`S-1` development)  
**Status**: Active (Phase 4B follow-up complete; **MANDATORY HITL STOP** — `solver/live_ft_policy.py`, `ADR 0065`, and Glossary untouched)  
**Purpose**: Test `S_new_default_u15` (`c_use=0.15`) and `S0_legacy_u15` (`c_use=0.15` on legacy FT values) on `"terminal_v2"` against exact `LEGACY_S0` across `unconstrained` and `no_hit`, completing the all-arm matrix for #329.  
**Related**: [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) · [Phase 4 Note](phase4-rolling-backtest.md) · [Phase 3 Note](phase3-sensitivity-grid.md)  
**Artifact**: [phase4b_followup_verdict_summary.csv](phase4b_followup_verdict_summary.csv) · [phase4b_followup_trajectory_summary.csv](phase4b_followup_trajectory_summary.csv) · [phase4b_followup_episodes.csv](phase4b_followup_episodes.csv) · [phase4b_followup_weekly_log.csv](phase4b_followup_weekly_log.csv)

## Sources

- **Code**: [common.py](common.py), [phase4_backtest.py](phase4_backtest.py), [phase4b_followup.py](phase4b_followup.py)
- **Prior Baseline**: [phase4_verdict_summary.csv](phase4_verdict_summary.csv), cached `LEGACY_S0` `unconstrained`/`no_hit` trajectories (`PHASE4_CKPT_DIR`), `2024-25` & `2025-26` archives (`2026-27` sealed).

## Agent Prompt

```text
Full redo docs/research/ft-policy-validation/phase4b-arm-followup.md

1. Run `uv run python docs/research/ft-policy-validation/phase4b_followup.py --workers 11`.
2. Inspect `phase4b_followup_verdict_summary.csv` (`verdict`, `mean_delta_pm_net`), `phase4b_followup_trajectory_summary.csv` (`pm_net_total`, `realized_net_total`), and `phase4b_followup_episodes.csv` (`C_wait_plus_G_burst`).
3. Run `uv run pytest tests/test_ft_policy_validation_phase4b_followup.py`.
```

## Method

- **Follow-up grid**: Runs `unconstrained` and `no_hit` across all `20` paired GW1–38 trajectories (`10` causal seeds × `2` seasons, exact `K=3` calendars) on `S_new_default_u15` and `S0_legacy_u15` (`ft_objective_mode="terminal_v2"`), paired identically against the bit-for-bit Phase 4 `LEGACY_S0` trajectories and H=10 caches.
- **Episodes & Bootstrap**: Identical `phase4_backtest` episode trigger (`C_wait + G_burst` from legacy perspective, non-overlapping primary `is_primary=True`), two-level paired block (`L=5` GWs) + cluster (`B=10,000`) bootstrap CIs, and 3-criterion verdict rules.

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Post-Match xPts Net** | `pm_net_total`, `mean_delta_pm_net` | `sum(pm_gross + pm_cap - hit_pts)` GW1–38 & delta `alt - leg` | Higher $\uparrow$ | `>= +3.0` delta & `CI90_low > 0` | Low-variance realized-minutes xG/xA/xGC trajectory score |
| **Bootstrap 90% CIs** | `ci90_low_primary`, `ci90_high_primary`, `ci90_low_traj20`, `ci90_high_traj20` | `[p05, p95]` from L=5 block+cluster (`B=10k`) & 20-traj seed bootstrap | Higher `low` $\uparrow$ | `ci90_low_primary > 0` | Paired uncertainty intervals on season post-match xPts gain |
| **Realized Net & Hits** | `realized_net_total`, `mean_hits`, `mean_delta_realized_net`, `mean_delta_hits` | Actual FPL points net & transfer hit points GW1–38 | Higher net $\uparrow$ / Lower hits $\downarrow$ | `>= -2.0` net delta & hits `< 50%` lineup gain | Actual FPL points & hit cost incurred |
| **Episode Net Attribution** | `n_primary`, `C_wait`, `G_burst`, `C_wait_plus_G_burst` | `sum(pm_net_leg - pm_net_alt)` over `t0..tau` (wait `u<=1`, burst `u>=2`) | Lower $\downarrow$ (`< 0`) | `< 0` on primary `b_t0>=2` | Legacy wait cost vs. burst gain; negative = legacy lost EV |
| **Solver Certification Coverage** | `cert_solves`, `time_capped`, `alt_cert_rate`, `leg_cert_rate` | Count/rate of `gap=0.0, actual_abs_gap<=0.01` vs. 60s time caps | Higher cert $\uparrow$ | `phase4b_followup_verdict_summary.csv` | Proof coverage per arm & policy |

## Findings

### Stage 4B Follow-Up Verdicts (`phase4b_followup_verdict_summary.csv`)

| arm           | alt_policy        | legacy_policy   |   n_trajectories |   mean_delta_pm_net |   ci90_low_primary |   ci90_high_primary |   ci90_low_traj20 |   ci90_high_traj20 |   mean_delta_realized_net |   mean_delta_lineup_xpts |   mean_delta_hits |   n_primary_episodes_b2 |   mean_episode_diff_b2 | crit1_pass   | crit2_real_pass   | crit2_hit_eff_pass   | crit2_pass   | crit3_pass   | verdict   |   alt_cert_rate |   leg_cert_rate |
|:--------------|:------------------|:----------------|-----------------:|--------------------:|-------------------:|--------------------:|------------------:|-------------------:|--------------------------:|-------------------------:|------------------:|------------------------:|-----------------------:|:-------------|:------------------|:---------------------|:-------------|:-------------|:----------|----------------:|----------------:|
| unconstrained | S_new_default_u15 | LEGACY_S0       |               20 |            -12.6878 |           -35.4819 |             10.9389 |          -26.9177 |             1.7742 |                    -13.9  |                  -7.6878 |               5   |                      20 |                -2.042  | False        | False             | False                | False        | True         | FAIL      |          0.7276 |          0.7803 |
| unconstrained | S0_legacy_u15     | LEGACY_S0       |               20 |            -10.9098 |           -29.5582 |              7.7161 |          -24.3274 |             2.8125 |                    -24.4  |                  -3.3098 |               7.6 |                      21 |                -0.2342 | False        | False             | False                | False        | True         | FAIL      |          0.7671 |          0.7803 |
| no_hit        | S_new_default_u15 | LEGACY_S0       |               20 |             -9.4027 |           -27.1484 |              8.7623 |          -19.6839 |             1.3153 |                    -15.75 |                  -9.4027 |               0   |                      18 |                 0.125  | False        | False             | True                 | False        | False        | FAIL      |          0.7592 |          0.8026 |
| no_hit        | S0_legacy_u15     | LEGACY_S0       |               20 |            -11.1654 |           -30.8671 |              9.3777 |          -22.5962 |            -0.0973 |                    -12.4  |                 -11.1654 |               0   |                      18 |                 1.3589 | False        | False             | True                 | False        | False        | FAIL      |          0.7605 |          0.8026 |

### Combined All-Arm Decision Matrix (`phase4_verdict_summary.csv` + `phase4b_followup_verdict_summary.csv`)

| arm           | alt_policy        | verdict      |   mean_delta_pm_net |   ci90_low_primary |   ci90_high_primary |   mean_delta_realized_net |   mean_delta_hits |   mean_episode_diff_b2 |   alt_cert_rate |   leg_cert_rate |
|:--------------|:------------------|:-------------|--------------------:|-------------------:|--------------------:|--------------------------:|------------------:|-----------------------:|----------------:|----------------:|
| no_hit        | S0_legacy_u15     | FAIL         |            -11.1654 |           -30.8671 |              9.3777 |                    -12.4  |               0   |                 1.3589 |          0.7605 |          0.8026 |
| no_hit        | S_new_default_u00 | FAIL         |            -11.1075 |           -30.6403 |              8.3568 |                    -22.1  |               0   |                 1.2656 |          0.7118 |          0.8026 |
| no_hit        | S_new_default_u15 | FAIL         |             -9.4027 |           -27.1484 |              8.7623 |                    -15.75 |               0   |                 0.125  |          0.7592 |          0.8026 |
| strategic     | S_new_default_u00 | INCONCLUSIVE |             14.4914 |            -7.1203 |             36.2898 |                     31.2  |               1.2 |                -0.4609 |          0.6789 |          0.7855 |
| strategic     | S_new_default_u15 | INCONCLUSIVE |              3.7518 |           -15.8791 |             23.0291 |                     25.1  |               1.4 |                -0.3294 |          0.7184 |          0.7855 |
| unconstrained | S0_legacy_u15     | FAIL         |            -10.9098 |           -29.5582 |              7.7161 |                    -24.4  |               7.6 |                -0.2342 |          0.7671 |          0.7803 |
| unconstrained | S_new_default_u00 | FAIL         |             -8.0697 |           -28.8311 |             13.4643 |                    -13.5  |               7.4 |                -3.2047 |          0.7026 |          0.7803 |
| unconstrained | S_new_default_u15 | FAIL         |            -12.6878 |           -35.4819 |             10.9389 |                    -13.9  |               5   |                -2.042  |          0.7276 |          0.7803 |

### Trajectory Averages by Arm & Policy (`phase4b_followup_trajectory_summary.csv`)

| arm           | policy_id         |   n_traj |   mean_realized |   mean_pm_net |   mean_exante |   mean_hits |   mean_wasted |   mean_gw38_gt1 |   mean_ge4_share |   mean_conv_ge3 |   mean_gw19_val |   mean_gw19_sell |   mean_gw30_val |   mean_gw30_sell |   cert_solves |   time_capped |
|:--------------|:------------------|---------:|----------------:|--------------:|--------------:|------------:|--------------:|----------------:|-----------------:|----------------:|----------------:|-----------------:|----------------:|-----------------:|--------------:|--------------:|
| no_hit        | LEGACY_S0         |       20 |         2264.85 |       2207.42 |       2392.14 |         0   |             0 |             0.9 |            0.046 |           0.294 |         1012.2  |           994.85 |         1013.35 |           995.35 |           610 |           150 |
| no_hit        | S0_legacy_u15     |       20 |         2252.45 |       2196.25 |       2382.74 |         0   |             0 |             0   |            0.017 |           0.625 |         1009.6  |           993.2  |         1011.65 |           993.9  |           578 |           182 |
| no_hit        | S_new_default_u15 |       20 |         2249.1  |       2198.01 |       2382.59 |         0   |             0 |             0   |            0.019 |           0.425 |         1010.1  |           994    |         1009.7  |           992.7  |           577 |           183 |
| unconstrained | LEGACY_S0         |       20 |         2271.3  |       2217.43 |       2421.11 |        19.4 |             0 |             0.8 |            0.034 |           0.417 |         1016.8  |           998.8  |         1019.8  |          1000.4  |           593 |           167 |
| unconstrained | S0_legacy_u15     |       20 |         2246.9  |       2206.52 |       2413.46 |        27   |             0 |             0   |            0.021 |           0.425 |         1017.65 |          1000.25 |         1020.35 |          1001.15 |           583 |           177 |
| unconstrained | S_new_default_u15 |       20 |         2257.4  |       2204.74 |       2415.86 |        24.4 |             0 |             0   |            0.022 |           0.4   |         1019.1  |          1000.05 |         1019.45 |          1000.05 |           553 |           207 |

### Primary Non-Overlapping Divergence Episodes (`phase4b_followup_episodes.csv`, `is_primary == True`)

| arm           | alt_policy        |   n_primary |   mean_C_wait |   mean_G_burst |   mean_total |
|:--------------|:------------------|------------:|--------------:|---------------:|-------------:|
| no_hit        | S0_legacy_u15     |         102 |        -0.587 |          1.264 |        0.678 |
| no_hit        | S_new_default_u15 |         100 |        -1.179 |          0.99  |       -0.19  |
| unconstrained | S0_legacy_u15     |          91 |        -0.517 |          0.47  |       -0.047 |
| unconstrained | S_new_default_u15 |          91 |        -1.252 |          0.457 |       -0.795 |

### Primary Divergence Episodes at `b_t0 >= 2` (Criterion 3 Subset, `phase4b_followup_episodes.csv`)

| arm           | alt_policy        |   n_primary_b2 |   mean_C_wait |   mean_G_burst |   mean_total |
|:--------------|:------------------|---------------:|--------------:|---------------:|-------------:|
| no_hit        | S0_legacy_u15     |             18 |        -0.836 |          2.195 |        1.359 |
| no_hit        | S_new_default_u15 |             18 |        -2.026 |          2.151 |        0.125 |
| unconstrained | S0_legacy_u15     |             21 |         0.281 |         -0.515 |       -0.234 |
| unconstrained | S_new_default_u15 |             20 |        -2.496 |          0.454 |       -2.042 |

### Per-Season Paired Deltas vs. `LEGACY_S0` (`2024-25` vs. `2025-26`, `phase4b_followup_trajectory_summary.csv`)

| arm           | alt_policy        | season   |   mean_delta_pm_net |   mean_delta_realized_net |   mean_delta_hits |
|:--------------|:------------------|:---------|--------------------:|--------------------------:|------------------:|
| no_hit        | S0_legacy_u15     | 2024-25  |              -6.705 |                       3.4 |               0   |
| no_hit        | S0_legacy_u15     | 2025-26  |             -15.625 |                     -28.2 |               0   |
| no_hit        | S_new_default_u15 | 2024-25  |               1.763 |                      12.9 |               0   |
| no_hit        | S_new_default_u15 | 2025-26  |             -20.568 |                     -44.4 |               0   |
| unconstrained | S0_legacy_u15     | 2024-25  |             -24.351 |                     -47.2 |               8.8 |
| unconstrained | S0_legacy_u15     | 2025-26  |               2.532 |                      -1.6 |               6.4 |
| unconstrained | S_new_default_u15 | 2024-25  |             -26.303 |                     -33.6 |               5.6 |
| unconstrained | S_new_default_u15 | 2025-26  |               0.927 |                       5.8 |               4.4 |

## Decision

- Phase 4B follow-up complete (mandatory HITL stop). Per [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329), **no edits were made to `solver/live_ft_policy.py`, `ADR 0065`, or Glossary**. Human operator selects final all-arm parameters using the combined matrix above and [phase4b_followup_verdict_summary.csv](phase4b_followup_verdict_summary.csv).

## Risks and unknowns

- Chip-adjacent `H=10` horizons at `60s` log uncertified solves transparently via `alt_cert_rate` and `leg_cert_rate`.
- `2026-27` remains strictly sealed (`ADMISSIBLE_SEASONS = {"2024-25", "2025-26"}`).
