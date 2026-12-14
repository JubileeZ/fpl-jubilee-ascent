# Phase 3: FT Valuation & Transfer-Penalty Sensitivity Grid

**Updated**: 2026-12-14T16:01:09Z  
**Data stamp**: `2024-25` & `2025-26` causal H=10 Champion (`glm_def_l10_sup_k8`) snapshots (`2026-27` sealed, untouched)  
**Season**: `2024-25` (`historical_filter`), `2025-26` (`S-1` development)  
**Status**: Active (Phase 3 complete; live `solver/live_ft_policy.py`, `ADR 0065`, and Glossary untouched pending Phase 4 review)  
**Purpose**: Separate FT tail valuation `(3rd–5th FT)` vs. per-transfer use fee (`c_use`) vs. objective mode (`legacy_diff` vs. `terminal_v2`) across entering bank states `b_1 ∈ {1..5}` and all three solver arms.  
**Scope**: 8 configs × 5 deadlines × 5 banks × 3 arms (`600` solves) across `2025-26 GW04` (pre_wc5, `early_wildcard`), `2025-26 GW11` (pre_fh12, `early_wildcard`), `2025-26 GW20` (mid_norm, `early_wildcard`), `2024-25 GW16` (pre_fh17, `mid_wildcard`), `2024-25 GW27` (late_norm, `mid_wildcard`).  
**Related**: [[Phase 3] FT Valuation & Transfer-Penalty Sensitivity Grid](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/331) · [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) · [Phase 2 Note](phase2-counterfactual-diagnostic.md)  
**Artifact**: [phase3_sensitivity_raw.csv](phase3_sensitivity_raw.csv) · [phase3_sensitivity_summary.csv](phase3_sensitivity_summary.csv) · [phase3_contrasts.csv](phase3_contrasts.csv)

## Sources

- **Code**: [common.py](common.py), [phase3_sensitivity.py](phase3_sensitivity.py), [solver/solver.py](../../../solver/solver.py)
- **Archives**: `2024-25` & `2025-26` empirical mirror manifests + processed archives (`2026-27` sealed, untouched).

## Agent Prompt

```text
Full redo docs/research/ft-policy-validation/phase3-sensitivity-grid.md

1. Run `uv run python docs/research/ft-policy-validation/phase3_sensitivity.py --workers 11`.
2. Inspect `phase3_sensitivity_summary.csv` (`roll_rate`, `mean_u_1`, `mean_b_11`, `selected_for_phase4_leaner`) and `phase3_contrasts.csv` (`contrast_id`, `delta_roll_rate`, `delta_u_1`, `delta_b_11`, `delta_total_xp_weighted`).
3. Run `uv run pytest tests/test_ft_policy_validation_phase3.py`.
```

## Method

- **8 targeted policies**: `LEGACY_S0` (`legacy_diff`, `c_use=0.40`, `c_waste=0.40`), `S0_legacy_{u00,u15,u40}`, `S1_cap_at_3_u15`, `S3_2ft_only_u15`, `S_new_default_{u00,u15}` (`terminal_v2`, `c_waste=0.50`).
- **Deterministic pool filter**: Same H=10 filter documented in [Phase 2 Note](phase2-counterfactual-diagnostic.md) (`xmin_lb=45*H`, `keep_top_ev_percent=8`, `ev_per_price_cutoff=80`, 2 cheapest eligible fodder/pos).

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **GW1 Roll Rate** | `roll_rate` | `mean(u_1 == 0)` over feasible cells | Context | `phase3_sensitivity_summary.csv` | Frequency of rolling 1+ FTs at GW1 |
| **GW1 & 10-GW Transfers** | `mean_u_1`, `mean_u_total` | `mean(u_1)`, `mean(sum_{t=1}^{10} u_t)` | Context | `phase3_sensitivity_summary.csv` | Immediate vs. cumulative transfer activity |
| **Terminal Bank State** | `mean_b_11` | `mean(b_11)` after week 10 | Context | `phase3_sensitivity_summary.csv` | Residual FT balance reaching horizon end |
| **GW1 Hit Count** | `mean_h_1` | `mean(h_1)` paid hits taken at GW1 | Lower $\downarrow$ | `0.0` | Average paid transfer hits induced at GW1 |
| **Expected Points Net** | `mean_gw1_xp_net`, `mean_total_xp_weighted` | Mean GW1 net xP, discounted 10-GW xP | Higher $\uparrow$ | `phase3_sensitivity_summary.csv` | Portfolio expected-points quality |
| **Certification & Pairing Counts** | `n_certified`, `n_time_capped`, `n_paired_cells` | Certified solves, 60s time caps, matched cell count | Higher cert $\uparrow$ | `phase3_sensitivity_summary.csv` | Solver bound proof coverage & sample size |
| **Contrast Deltas** | `delta_roll_rate`, `delta_u_1`, `delta_b_11`, `delta_h_1`, `delta_total_xp_weighted` | Mean `(policy_a - policy_b)` on matched cells | Context | `phase3_contrasts.csv` | Paired causal effect of tail / fee / mode / schedule |
| **Reconciliation Abs Error** | `reconciliation_abs_err` | `abs(reconciled - solver_incumbent)` | Lower $\downarrow$ | `<= 1e-6` | Exact unrounded objective accounting check |

## Findings

- **Coverage & certification**: `600/600` feasible cells; `364/600` certified at `mip_rel_gap=0.0, actual_abs_gap<=0.01`; `236` `time_capped_uncertified` at 60s; max reconciliation error = `4.30e-07` (`<= 1e-6`).
- **Mechanism drivers (`phase3_contrasts.csv`)**: (1) **Objective mode** (`S0_legacy_u40` vs `LEGACY_S0`, fixed `c_use=0.40`): switching to `terminal_v2` cuts `roll_rate` by `-0.08` and lifts `mean_u_1` by `+0.76` overall (`+1.07` at `b_1 ∈ 3..5`); (2) **Use fee** (`c_use` `0.00 -> 0.40`): raises `b_11` by `+1.61` (`S0_legacy`) and `0.00 -> 0.15` raises `b_11` by `+0.91` (`S_new_default`) while reducing 10-GW xP (`-0.85` / `-0.16`); (3) **Tail schedule**: capping at 3 FTs (`S1_cap_at_3_u15`) or 2 FTs (`S3_2ft_only_u15`) trims `b_11` by `-0.51` and `-1.00`.
- **Selected Phase 4 leaner alternative (`S_leaner_p3`)**: **`S_new_default_u00`** (flagged `selected_for_phase4_leaner=True` in `phase3_sensitivity_summary.csv`).

### Overall Summary by Arm & Policy (`scope == "all_b1"`)

| arm           | policy_id         |   n_certified |   n_time_capped |   roll_rate |   mean_u_1 |   mean_u_total |   mean_h_1 |   mean_b_11 |   mean_gw1_xp_net |   mean_total_xp_weighted |
|:--------------|:------------------|--------------:|----------------:|------------:|-----------:|---------------:|-----------:|------------:|------------------:|-------------------------:|
| no_hit        | LEGACY_S0         |            14 |              11 |        0.16 |       1.84 |           7.48 |       0    |        4.12 |           63.769  |                  364.971 |
| no_hit        | S0_legacy_u00     |            15 |              10 |        0.04 |       2.56 |           8.64 |       0    |        2.96 |           63.8002 |                  364.911 |
| no_hit        | S0_legacy_u15     |            18 |               7 |        0    |       2.6  |           8    |       0    |        3.6  |           64.1076 |                  366.058 |
| no_hit        | S0_legacy_u40     |            18 |               7 |        0.04 |       2.68 |           6.28 |       0    |        4.6  |           64.1214 |                  364.799 |
| no_hit        | S1_cap_at_3_u15   |            17 |               8 |        0.04 |       2.6  |           8.36 |       0    |        3.24 |           64.0567 |                  366.29  |
| no_hit        | S3_2ft_only_u15   |            16 |               9 |        0.04 |       2.52 |           9.04 |       0    |        2.56 |           64.0929 |                  366.395 |
| no_hit        | S_new_default_u00 |            14 |              11 |        0.04 |       2.52 |           9.24 |       0    |        2.36 |           64.0467 |                  366.347 |
| no_hit        | S_new_default_u15 |            14 |              11 |        0.04 |       2.68 |           8.4  |       0    |        3.2  |           64.1671 |                  366.359 |
| strategic     | LEGACY_S0         |            18 |               7 |        0.08 |       1.88 |           7    |       0    |        4.6  |           63.6847 |                  364.668 |
| strategic     | S0_legacy_u00     |            14 |              11 |        0    |       2.72 |           8.32 |       0    |        3.28 |           64.0682 |                  365.413 |
| strategic     | S0_legacy_u15     |            15 |              10 |        0.04 |       2.6  |           7.56 |       0    |        4.04 |           64.0237 |                  365.524 |
| strategic     | S0_legacy_u40     |            18 |               7 |        0.08 |       2.4  |           6.64 |       0    |        4.6  |           64.0016 |                  364.979 |
| strategic     | S1_cap_at_3_u15   |            13 |              12 |        0.08 |       2.56 |           8.24 |       0    |        3.4  |           63.9537 |                  365.538 |
| strategic     | S3_2ft_only_u15   |            11 |              14 |        0    |       2.72 |           8.52 |       0    |        3.2  |           64.0253 |                  365.245 |
| strategic     | S_new_default_u00 |            14 |              11 |        0.04 |       2.52 |           9.16 |       0    |        2.44 |           63.977  |                  365.838 |
| strategic     | S_new_default_u15 |            13 |              12 |        0.04 |       2.48 |           8.2  |       0    |        3.4  |           64.1059 |                  365.48  |
| unconstrained | LEGACY_S0         |            12 |              13 |        0.12 |       1.8  |           7.24 |       0    |        4.24 |           63.7261 |                  365.14  |
| unconstrained | S0_legacy_u00     |            15 |              10 |        0    |       2.64 |           8.6  |       0    |        3.04 |           64.0827 |                  366.293 |
| unconstrained | S0_legacy_u15     |            17 |               8 |        0.04 |       2.56 |           7.96 |       0    |        3.68 |           64.0522 |                  366.268 |
| unconstrained | S0_legacy_u40     |            18 |               7 |        0    |       2.72 |           6.08 |       0.04 |        4.92 |           64.0103 |                  364.28  |
| unconstrained | S1_cap_at_3_u15   |            16 |               9 |        0    |       2.6  |           8.52 |       0    |        3.16 |           64.0935 |                  366.228 |
| unconstrained | S3_2ft_only_u15   |            12 |              13 |        0.04 |       2.68 |           9.04 |       0    |        2.56 |           64.0496 |                  366.168 |
| unconstrained | S_new_default_u00 |            15 |              10 |        0    |       2.68 |           9.32 |       0    |        2.32 |           64.0806 |                  366.473 |
| unconstrained | S_new_default_u15 |            17 |               8 |        0    |       2.68 |           8.4  |       0    |        3.24 |           64.1768 |                  366.325 |

### Strategic Arm Breakdown by Entering `b_1`

| policy_id         |   b_1 |   roll_rate |   mean_u_1 |   mean_u_total |   mean_b_11 |   mean_h_1 |
|:------------------|------:|------------:|-----------:|---------------:|------------:|-----------:|
| LEGACY_S0         |     1 |         0.4 |        0.6 |            5.4 |         4.2 |          0 |
| LEGACY_S0         |     2 |         0   |        1.6 |            6.2 |         4.4 |          0 |
| LEGACY_S0         |     3 |         0   |        2   |            7   |         4.6 |          0 |
| LEGACY_S0         |     4 |         0   |        2.2 |            7.6 |         5   |          0 |
| LEGACY_S0         |     5 |         0   |        3   |            8.8 |         4.8 |          0 |
| S0_legacy_u00     |     1 |         0   |        1   |            6.2 |         3.4 |          0 |
| S0_legacy_u00     |     2 |         0   |        1.8 |            7.4 |         3.2 |          0 |
| S0_legacy_u00     |     3 |         0   |        2.6 |            8.2 |         3.4 |          0 |
| S0_legacy_u00     |     4 |         0   |        3.6 |            9.4 |         3.2 |          0 |
| S0_legacy_u00     |     5 |         0   |        4.6 |           10.4 |         3.2 |          0 |
| S0_legacy_u15     |     1 |         0.2 |        0.8 |            5.8 |         3.8 |          0 |
| S0_legacy_u15     |     2 |         0   |        1.8 |            6.4 |         4.2 |          0 |
| S0_legacy_u15     |     3 |         0   |        2.6 |            7.6 |         4   |          0 |
| S0_legacy_u15     |     4 |         0   |        3.2 |            8.6 |         4   |          0 |
| S0_legacy_u15     |     5 |         0   |        4.6 |            9.4 |         4.2 |          0 |
| S0_legacy_u40     |     1 |         0.2 |        0.8 |            5   |         4.4 |          0 |
| S0_legacy_u40     |     2 |         0.2 |        1.4 |            6   |         4.2 |          0 |
| S0_legacy_u40     |     3 |         0   |        2.4 |            6.4 |         4.8 |          0 |
| S0_legacy_u40     |     4 |         0   |        3.2 |            7.4 |         4.8 |          0 |
| S0_legacy_u40     |     5 |         0   |        4.2 |            8.4 |         4.8 |          0 |
| S1_cap_at_3_u15   |     1 |         0.2 |        0.8 |            6.6 |         3   |          0 |
| S1_cap_at_3_u15   |     2 |         0.2 |        1.4 |            7.4 |         3.2 |          0 |
| S1_cap_at_3_u15   |     3 |         0   |        2.6 |            8.2 |         3.4 |          0 |
| S1_cap_at_3_u15   |     4 |         0   |        3.4 |            9   |         3.8 |          0 |
| S1_cap_at_3_u15   |     5 |         0   |        4.6 |           10   |         3.6 |          0 |
| S3_2ft_only_u15   |     1 |         0   |        1   |            6.8 |         3   |          0 |
| S3_2ft_only_u15   |     2 |         0   |        1.8 |            7.8 |         2.8 |          0 |
| S3_2ft_only_u15   |     3 |         0   |        2.4 |            8.2 |         3.4 |          0 |
| S3_2ft_only_u15   |     4 |         0   |        3.6 |            9.2 |         3.6 |          0 |
| S3_2ft_only_u15   |     5 |         0   |        4.8 |           10.6 |         3.2 |          0 |
| S_new_default_u00 |     1 |         0.2 |        0.8 |            7.2 |         2.4 |          0 |
| S_new_default_u00 |     2 |         0   |        1.8 |            8   |         2.6 |          0 |
| S_new_default_u00 |     3 |         0   |        2.6 |            9   |         2.6 |          0 |
| S_new_default_u00 |     4 |         0   |        3.4 |           10.2 |         2.4 |          0 |
| S_new_default_u00 |     5 |         0   |        4   |           11.4 |         2.2 |          0 |
| S_new_default_u15 |     1 |         0   |        1   |            6.4 |         3.2 |          0 |
| S_new_default_u15 |     2 |         0   |        1.8 |            7.2 |         3.4 |          0 |
| S_new_default_u15 |     3 |         0.2 |        2   |            8.2 |         3.4 |          0 |
| S_new_default_u15 |     4 |         0   |        3.2 |            9   |         3.6 |          0 |
| S_new_default_u15 |     5 |         0   |        4.4 |           10.2 |         3.4 |          0 |

### Key Paired Contrasts (`phase3_contrasts.csv`)

| contrast_group   | contrast_id                         | scope          |   n_paired_cells |   delta_roll_rate |   delta_u_1 |   delta_b_11 |   delta_h_1 |   delta_total_xp_weighted |
|:-----------------|:------------------------------------|:---------------|-----------------:|------------------:|------------:|-------------:|------------:|--------------------------:|
| tail             | tail_cap3_vs_s0_u15                 | all            |               75 |            0.0133 |      0      |      -0.5067 |      0      |                    0.0687 |
| tail             | tail_cap3_vs_s0_u15                 | b3_to_5        |               45 |            0      |      0.0444 |      -0.4222 |      0      |                   -0.1115 |
| tail             | tail_cap3_vs_s0_u15                 | strategic      |               25 |            0.04   |     -0.04   |      -0.64   |      0      |                    0.0145 |
| tail             | tail_cap3_vs_s0_u15                 | strategic_b3_5 |               15 |            0      |      0.0667 |      -0.4667 |      0      |                   -0.0668 |
| tail             | tail_2ft_only_vs_s0_u15             | all            |               75 |            0      |      0.0533 |      -1      |      0      |                   -0.0135 |
| tail             | tail_2ft_only_vs_s0_u15             | b3_to_5        |               45 |            0      |      0.0889 |      -0.9111 |      0      |                   -0.0326 |
| tail             | tail_2ft_only_vs_s0_u15             | strategic      |               25 |           -0.04   |      0.12   |      -0.84   |      0      |                   -0.2781 |
| tail             | tail_2ft_only_vs_s0_u15             | strategic_b3_5 |               15 |            0      |      0.1333 |      -0.6667 |      0      |                   -0.1836 |
| tail             | tail_2ft_only_vs_cap3_u15           | all            |               75 |           -0.0133 |      0.0533 |      -0.4933 |      0      |                   -0.0822 |
| tail             | tail_2ft_only_vs_cap3_u15           | b3_to_5        |               45 |            0      |      0.0444 |      -0.4889 |      0      |                    0.0789 |
| tail             | tail_2ft_only_vs_cap3_u15           | strategic      |               25 |           -0.08   |      0.16   |      -0.2    |      0      |                   -0.2926 |
| tail             | tail_2ft_only_vs_cap3_u15           | strategic_b3_5 |               15 |            0      |      0.0667 |      -0.2    |      0      |                   -0.1167 |
| use_fee          | use_fee_s0_u15_vs_u00               | all            |               75 |            0.0133 |     -0.0533 |       0.68   |      0      |                    0.4109 |
| use_fee          | use_fee_s0_u15_vs_u00               | b3_to_5        |               45 |            0      |     -0.0667 |       0.7111 |      0      |                    0.7849 |
| use_fee          | use_fee_s0_u15_vs_u00               | strategic      |               25 |            0.04   |     -0.12   |       0.76   |      0      |                    0.1102 |
| use_fee          | use_fee_s0_u15_vs_u00               | strategic_b3_5 |               15 |            0      |     -0.1333 |       0.8    |      0      |                    0.1083 |
| use_fee          | use_fee_s0_u40_vs_u00               | all            |               75 |            0.0267 |     -0.04   |       1.6133 |      0.0133 |                   -0.8532 |
| use_fee          | use_fee_s0_u40_vs_u00               | b3_to_5        |               45 |            0      |      0      |       1.7333 |      0.0222 |                   -0.4293 |
| use_fee          | use_fee_s0_u40_vs_u00               | strategic      |               25 |            0.08   |     -0.32   |       1.32   |      0      |                   -0.4347 |
| use_fee          | use_fee_s0_u40_vs_u00               | strategic_b3_5 |               15 |            0      |     -0.3333 |       1.5333 |      0      |                   -0.6752 |
| use_fee          | use_fee_s0_u40_vs_u15               | all            |               75 |            0.0133 |      0.0133 |       0.9333 |      0.0133 |                   -1.2641 |
| use_fee          | use_fee_s0_u40_vs_u15               | b3_to_5        |               45 |            0      |      0.0667 |       1.0222 |      0.0222 |                   -1.2142 |
| use_fee          | use_fee_s0_u40_vs_u15               | strategic      |               25 |            0.04   |     -0.2    |       0.56   |      0      |                   -0.5449 |
| use_fee          | use_fee_s0_u40_vs_u15               | strategic_b3_5 |               15 |            0      |     -0.2    |       0.7333 |      0      |                   -0.7835 |
| use_fee          | use_fee_snew_u15_vs_u00             | all            |               75 |            0      |      0.04   |       0.9067 |      0      |                   -0.1647 |
| use_fee          | use_fee_snew_u15_vs_u00             | b3_to_5        |               45 |            0.0222 |      0.0444 |       0.9333 |      0      |                   -0.1078 |
| use_fee          | use_fee_snew_u15_vs_u00             | strategic      |               25 |            0      |     -0.04   |       0.96   |      0      |                   -0.3579 |
| use_fee          | use_fee_snew_u15_vs_u00             | strategic_b3_5 |               15 |            0.0667 |     -0.1333 |       1.0667 |      0      |                   -0.2321 |
| objective_mode   | mode_terminal_v2_vs_legacy_diff_u40 | all            |               75 |           -0.08   |      0.76   |       0.3867 |      0.0133 |                   -0.2404 |
| objective_mode   | mode_terminal_v2_vs_legacy_diff_u40 | b3_to_5        |               45 |            0      |      1.0667 |       0.3556 |      0.0222 |                    0.0397 |
| objective_mode   | mode_terminal_v2_vs_legacy_diff_u40 | strategic      |               25 |            0      |      0.52   |       0      |      0      |                    0.3106 |
| objective_mode   | mode_terminal_v2_vs_legacy_diff_u40 | strategic_b3_5 |               15 |            0      |      0.8667 |       0      |      0      |                    0.4017 |
| objective_mode   | mode_terminal_v2_vs_legacy_diff_u15 | all            |               75 |           -0.0933 |      0.7467 |      -0.5467 |      0      |                    1.0237 |
| objective_mode   | mode_terminal_v2_vs_legacy_diff_u15 | b3_to_5        |               45 |            0      |      1      |      -0.6667 |      0      |                    1.2539 |
| objective_mode   | mode_terminal_v2_vs_legacy_diff_u15 | strategic      |               25 |           -0.04   |      0.72   |      -0.56   |      0      |                    0.8555 |
| objective_mode   | mode_terminal_v2_vs_legacy_diff_u15 | strategic_b3_5 |               15 |            0      |      1.0667 |      -0.7333 |      0      |                    1.1852 |
| schedule_shift   | schedule_snew_vs_s0_u00             | all            |               75 |            0.0133 |     -0.0667 |      -0.72   |      0      |                    0.6801 |
| schedule_shift   | schedule_snew_vs_s0_u00             | b3_to_5        |               45 |            0      |     -0.0889 |      -0.6222 |      0      |                    0.9061 |
| schedule_shift   | schedule_snew_vs_s0_u00             | strategic      |               25 |            0.04   |     -0.2    |      -0.84   |      0      |                    0.4243 |
| schedule_shift   | schedule_snew_vs_s0_u00             | strategic_b3_5 |               15 |            0      |     -0.2667 |      -0.8667 |      0      |                    0.2379 |
| schedule_shift   | schedule_snew_vs_s0_u15             | all            |               75 |            0      |      0.0267 |      -0.4933 |      0      |                    0.1046 |
| schedule_shift   | schedule_snew_vs_s0_u15             | b3_to_5        |               45 |            0.0222 |      0.0222 |      -0.4    |      0      |                    0.0133 |
| schedule_shift   | schedule_snew_vs_s0_u15             | strategic      |               25 |            0      |     -0.12   |      -0.64   |      0      |                   -0.0438 |
| schedule_shift   | schedule_snew_vs_s0_u15             | strategic_b3_5 |               15 |            0.0667 |     -0.2667 |      -0.6    |      0      |                   -0.1025 |

## Decision

- Advance **`LEGACY_S0`**, **`S_new_default_u15`**, and **`S_new_default_u00`** into Phase 4 Stage 4A (`strategic` 20-trajectory GW1–38 replay, [[Phase 4] Zero-Lookahead Rolling Backtest, Episode Attribution & Decision Rule](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/333)).

## Risks and unknowns

- Single-deadline sensitivity snapshots measure ex-ante 10-GW plans; realized full-season performance under forecast updates is tested in Phase 4.
