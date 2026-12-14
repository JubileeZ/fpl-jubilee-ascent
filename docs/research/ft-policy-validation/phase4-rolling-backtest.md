# Phase 4: Zero-Lookahead Rolling Backtest, Episode Attribution & Decision Rule

**Updated**: 2026-12-14T21:44:22Z  
**Data stamp**: `2024-25` & `2025-26` causal H=10 Champion (`glm_def_l10_sup_k8`) snapshots + native `player_performances.parquet` (`2026-27` sealed, untouched)  
**Season**: `2024-25` (`historical_filter`), `2025-26` (`S-1` development)  
**Status**: Active (Phase 4 complete; **MANDATORY HITL STOP** — `solver/live_ft_policy.py`, `ADR 0065`, and Glossary untouched)  
**Purpose**: Evaluate provisional defaults and Phase 3 leaner winner against exact `LEGACY_S0` on 20 zero-lookahead GW1–38 paired trajectories (`10 seeds × 2 seasons`) with common-state episode attribution and two-level paired block+cluster bootstrap CIs.  
**Related**: [[Phase 4] Zero-Lookahead Rolling Backtest, Episode Attribution & Decision Rule](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/333) · [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) · [Phase 3 Note](phase3-sensitivity-grid.md)  
**Artifact**: [phase4_verdict_summary.csv](phase4_verdict_summary.csv) · [phase4_trajectory_summary.csv](phase4_trajectory_summary.csv) · [phase4_episodes.csv](phase4_episodes.csv) · [phase4_weekly_log.csv](phase4_weekly_log.csv)

## Sources

- **Code**: [common.py](common.py), [phase4_backtest.py](phase4_backtest.py), [backtesting/replay_state.py](../../../backtesting/replay_state.py), [models/scoring_matrix.py](../../../models/scoring_matrix.py)
- **Archives**: `2024-25` & `2025-26` empirical mirror manifests + processed archives (`2026-27` sealed, untouched).

## Agent Prompt

```text
Full redo docs/research/ft-policy-validation/phase4-rolling-backtest.md

1. Run `uv run python docs/research/ft-policy-validation/phase4_backtest.py --workers 11`.
2. Inspect `phase4_verdict_summary.csv` (`verdict`, `mean_delta_pm_net`), `phase4_trajectory_summary.csv` (`pm_net_total`, `realized_net_total`), and `phase4_episodes.csv` (`C_wait_plus_G_burst`).
3. Run `uv run pytest tests/test_ft_policy_validation_phase4.py`.
```

## Method

- **Two-stage replay**: Stage 4A runs `strategic` across 20 paired trajectories (`10` distinct £100m causal GW1 squads × `2` seasons, paired `4 early / 3 mid / 3 late` K=3 calendars) for `LEGACY_S0`, `S_new_default_u15`, and Phase 3 leaner winner. Stage 4B advances `LEGACY_S0` vs. Stage 4A leader (`S_new_default_u00`) across `unconstrained` and `no_hit`.
- **Post-match xPts**: Replaces realized goals/assists/CS/GC at fixture grain using native season rules and Poisson `xGC` expectations while preserving realized minutes, bonus, saves, defcon, cards, pens, and OG; scored via exact autosub/captain failover.
- **Common-state divergence episodes**: Branches from exact legacy pre-state `S_t0^leg` when legacy rolls (`u_t0=0`, non-WC/FH) and alt spends `>= 1` FT through `tau = min(first t > t0 with legacy b_t <= 2, t0 + 6, 38)`, decomposing net deltas `leg - alt` into `C_wait` (`u_leg <= 1`) and `G_burst` (`u_leg >= 2`).
- **Bootstrap**: Two-level paired moving-block (`L=5` GWs shared across seeds per season) + paired seed cluster bootstrap (`B=10,000`, 90% CI `[p05, p95]`), plus secondary 20-trajectory paired seed bootstrap.

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Post-Match xPts Net** | `pm_net_total`, `mean_delta_pm_net` | `sum(pm_gross + pm_cap - hit_pts)` GW1–38 & delta `alt - leg` | Higher $\uparrow$ | `>= +3.0` delta & `CI90_low > 0` | Low-variance realized-minutes xG/xA/xGC trajectory score |
| **Bootstrap 90% CIs** | `ci90_low_primary`, `ci90_high_primary`, `ci90_low_traj20`, `ci90_high_traj20` | `[p05, p95]` from L=5 block+cluster (`B=10k`) & 20-traj seed bootstrap | Higher `low` $\uparrow$ | `ci90_low_primary > 0` | Paired uncertainty intervals on season post-match xPts gain |
| **Realized Net & Hits** | `realized_net_total`, `mean_hits`, `mean_delta_realized_net`, `mean_delta_hits` | Actual FPL points net & transfer hit points GW1–38 | Higher net $\uparrow$ / Lower hits $\downarrow$ | `>= -2.0` net delta & hits `< 50%` lineup gain | Actual FPL points & hit cost incurred |
| **Ex-Ante GW1 Net** | `exante_gw1_net_total` | `sum(P_1_raw - hit_pts)` at decision time | Context | `phase4_trajectory_summary.csv` | Issue-time expected GW1 points net |
| **Episode Net Attribution** | `n_primary`, `C_wait`, `G_burst`, `C_wait_plus_G_burst` | `sum(pm_net_leg - pm_net_alt)` over `t0..tau` (wait `u<=1`, burst `u>=2`) | Lower $\downarrow$ (`< 0`) | `< 0` on primary `b_t0>=2` | Legacy wait cost vs. burst gain; negative = legacy lost EV |
| **Bank & Burst Diagnostics** | `ft_wasted_cap`, `unspent_ft_gt1_gw38`, `share_gws_enter_ge4_ft`, `conv_ge3_transfers` | Overflow at 5-FT cap, GW38 FT>1, high-bank share, `u>=3` rate | Context | `phase4_trajectory_summary.csv` | FT accumulation & conversion behavior |
| **Team & Sell Value** | `mean_gw19_val`, `mean_gw19_sell`, `mean_gw30_val`, `mean_gw30_sell` | Pre-deadline `bank + sum(market or sell)` at GW19 & GW30 (tenths £0.1m) | Higher $\uparrow$ | `phase4_trajectory_summary.csv` | Squad valuation checkpoints |
| **Solver Certification Coverage** | `cert_solves`, `time_capped`, `alt_cert_rate`, `leg_cert_rate` | Count/rate of `gap=0.0, actual_abs_gap<=0.01` vs. 60s time caps | Higher cert $\uparrow$ | `phase4_verdict_summary.csv` | Proof coverage per arm & policy |

## Findings

### Joint Verdict & Evidence Coverage by Arm (`phase4_verdict_summary.csv`)

| arm           | alt_policy        | legacy_policy   |   n_trajectories |   mean_delta_pm_net |   ci90_low_primary |   ci90_high_primary |   ci90_low_traj20 |   ci90_high_traj20 |   mean_delta_realized_net |   mean_delta_lineup_xpts |   mean_delta_hits |   n_primary_episodes_b2 |   mean_episode_diff_b2 | crit1_pass   | crit2_real_pass   | crit2_hit_eff_pass   | crit2_pass   | crit3_pass   | verdict      |   alt_cert_rate |   leg_cert_rate |
|:--------------|:------------------|:----------------|-----------------:|--------------------:|-------------------:|--------------------:|------------------:|-------------------:|--------------------------:|-------------------------:|------------------:|------------------------:|-----------------------:|:-------------|:------------------|:---------------------|:-------------|:-------------|:-------------|----------------:|----------------:|
| strategic     | S_new_default_u15 | LEGACY_S0       |               20 |              3.7518 |           -15.8791 |             23.0291 |           -8.4802 |            15.4808 |                      25.1 |                   5.1518 |               1.4 |                      14 |                -0.3294 | False        | True              | True                 | True         | True         | INCONCLUSIVE |          0.7184 |          0.7855 |
| strategic     | S_new_default_u00 | LEGACY_S0       |               20 |             14.4914 |            -7.1203 |             36.2898 |            4.7278 |            23.3488 |                      31.2 |                  15.6914 |               1.2 |                      15 |                -0.4609 | False        | True              | True                 | True         | True         | INCONCLUSIVE |          0.6789 |          0.7855 |
| unconstrained | S_new_default_u00 | LEGACY_S0       |               20 |             -8.0697 |           -28.8311 |             13.4643 |          -22.3122 |             5.8095 |                     -13.5 |                  -0.6697 |               7.4 |                      20 |                -3.2047 | False        | False             | False                | False        | True         | FAIL         |          0.7026 |          0.7803 |
| no_hit        | S_new_default_u00 | LEGACY_S0       |               20 |            -11.1075 |           -30.6403 |              8.3568 |          -21.6264 |            -0.6831 |                     -22.1 |                 -11.1075 |               0   |                      17 |                 1.2656 | False        | False             | True                 | False        | False        | FAIL         |          0.7118 |          0.8026 |

### Trajectory Averages by Arm & Policy (`phase4_trajectory_summary.csv`)

| arm           | policy_id         |   n_traj |   mean_realized |   mean_pm_net |   mean_exante |   mean_hits |   mean_wasted |   mean_gw38_gt1 |   mean_ge4_share |   mean_conv_ge3 |   mean_gw19_val |   mean_gw19_sell |   mean_gw30_val |   mean_gw30_sell |   cert_solves |   time_capped |
|:--------------|:------------------|---------:|----------------:|--------------:|--------------:|------------:|--------------:|----------------:|-----------------:|----------------:|----------------:|-----------------:|----------------:|-----------------:|--------------:|--------------:|
| no_hit        | LEGACY_S0         |       20 |         2264.85 |       2207.42 |       2392.14 |         0   |             0 |            0.9  |            0.046 |           0.294 |         1012.2  |           994.85 |         1013.35 |           995.35 |           610 |           150 |
| no_hit        | S_new_default_u00 |       20 |         2242.75 |       2196.31 |       2385.7  |         0   |             0 |            0    |            0.019 |           0.592 |         1008.3  |           992.75 |         1012.25 |           994    |           541 |           219 |
| strategic     | LEGACY_S0         |       20 |         2270.35 |       2214.59 |       2410.24 |        20.4 |             0 |            0.45 |            0.048 |           0.308 |         1016.55 |           998.75 |         1015.9  |           998    |           597 |           163 |
| strategic     | S_new_default_u00 |       20 |         2301.55 |       2229.08 |       2412.42 |        21.6 |             0 |            0    |            0.022 |           0.55  |         1017.4  |          1000.15 |         1021.3  |          1002.55 |           516 |           244 |
| strategic     | S_new_default_u15 |       20 |         2295.45 |       2218.34 |       2412.16 |        21.8 |             0 |            0    |            0.017 |           0.55  |         1018.3  |          1000.25 |         1021.6  |          1001.8  |           546 |           214 |
| unconstrained | LEGACY_S0         |       20 |         2271.3  |       2217.43 |       2421.11 |        19.4 |             0 |            0.8  |            0.034 |           0.417 |         1016.8  |           998.8  |         1019.8  |          1000.4  |           593 |           167 |
| unconstrained | S_new_default_u00 |       20 |         2257.8  |       2209.36 |       2411.16 |        26.8 |             0 |            0    |            0.017 |           0.425 |         1015.3  |           997.85 |         1018.55 |           999.7  |           534 |           226 |

### Primary Non-Overlapping Divergence Episodes (`phase4_episodes.csv`, `is_primary == True`)

| arm           | alt_policy        |   n_primary |   mean_C_wait |   mean_G_burst |   mean_total |
|:--------------|:------------------|------------:|--------------:|---------------:|-------------:|
| no_hit        | S_new_default_u00 |          99 |        -0.456 |          0.865 |        0.409 |
| strategic     | S_new_default_u00 |          85 |        -0.948 |          0.178 |       -0.771 |
| strategic     | S_new_default_u15 |          79 |        -0.732 |          0.099 |       -0.633 |
| unconstrained | S_new_default_u00 |          92 |        -1.224 |          0.443 |       -0.781 |

### Primary Divergence Episodes at `b_t0 >= 2` (Criterion 3 Subset, `phase4_episodes.csv`)

| arm           | alt_policy        |   n_primary_b2 |   mean_C_wait |   mean_G_burst |   mean_total |
|:--------------|:------------------|---------------:|--------------:|---------------:|-------------:|
| no_hit        | S_new_default_u00 |             17 |        -0.44  |          1.706 |        1.266 |
| strategic     | S_new_default_u00 |             15 |        -2.224 |          1.763 |       -0.461 |
| strategic     | S_new_default_u15 |             14 |        -1.058 |          0.729 |       -0.329 |
| unconstrained | S_new_default_u00 |             20 |        -2.721 |         -0.483 |       -3.205 |

### Per-Season Paired Deltas vs. `LEGACY_S0` (`2024-25` vs. `2025-26`, `phase4_trajectory_summary.csv`)

| arm           | alt_policy        | season   |   mean_delta_pm_net |   mean_delta_realized_net |   mean_delta_hits |
|:--------------|:------------------|:---------|--------------------:|--------------------------:|------------------:|
| no_hit        | S_new_default_u00 | 2024-25  |              -9.218 |                     -13.1 |               0   |
| no_hit        | S_new_default_u00 | 2025-26  |             -12.997 |                     -31.1 |               0   |
| strategic     | S_new_default_u00 | 2024-25  |              17.331 |                      24.2 |               3.2 |
| strategic     | S_new_default_u00 | 2025-26  |              11.651 |                      38.2 |              -0.8 |
| strategic     | S_new_default_u15 | 2024-25  |               3.6   |                      22.3 |               4.4 |
| strategic     | S_new_default_u15 | 2025-26  |               3.903 |                      27.9 |              -1.6 |
| unconstrained | S_new_default_u00 | 2024-25  |             -22.045 |                     -24.8 |               8.8 |
| unconstrained | S_new_default_u00 | 2025-26  |               5.906 |                      -2.2 |               6   |

## Decision

- Phase 4 backtest, bootstrap uncertainty intervals, and episode attribution complete (mandatory HITL stop). Per [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) HITL gate, **no edits were made to `solver/live_ft_policy.py`, `ADR 0065`, or Glossary**. Human operator selects final all-arm parameters from [phase4_verdict_summary.csv](phase4_verdict_summary.csv) and [phase3_contrasts.csv](phase3_contrasts.csv).

## Risks and unknowns

- Chip-adjacent `H=10` horizons with `gap=0.0` at `60s` log uncertified solves transparently via `n_time_capped_solves` and `alt_cert_rate`/`leg_cert_rate`.
- `2026-27` remains strictly sealed (`ADMISSIBLE_SEASONS = {"2024-25", "2025-26"}`).
