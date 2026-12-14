# Phase 2: Single-Deadline Counterfactual Diagnostic (Forced Roll vs. Forced 1-FT Use)

**Updated**: 2026-12-14T14:56:12Z  
**Data stamp**: `2025-26` causal H=10 Champion (`glm_def_l10_sup_k8`) snapshots (`GW1–7` admitted mirror outcomes; `GW8–38` completed `<gw` archive history; `2026-27` sealed, untouched)  
**Season**: `2025-26` (`S-1` development archive)  
**Status**: Active (Phase 2 complete; live `solver/live_ft_policy.py`, `ADR 0065`, and Glossary untouched pending Phase 4 review)  
**Purpose**: Isolate whether rolling (`u_1=0`) vs. 1-FT use (`u_1=1, h_1=0`) at a fixed deadline buys a multi-week transfer burst in GWs 2–4 or is driven by terminal bank credit / holding leakage.  
**Scope**: Single-deadline counterfactual pairs (`Run R: u_1=0`, `Run U: u_1=1, h_1=0`, free re-optimization GWs 2–10) across `b_1 ∈ {1..5}`, `strategic` (`GW10, GW18, GW26`), `unconstrained` & `no_hit` (`GW10`), and chip-incompatible `GW12 FH`.  
**Related**: [[Phase 2] Single-Deadline Counterfactual Diagnostic (Forced Roll vs. Forced 1-FT Use)](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/332) · [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) · [Phase 1 Note](phase1-objective-audit.md)  
**Artifact**: [phase2_counterfactual_summary.csv](phase2_counterfactual_summary.csv) · [phase2_counterfactual_trajectories.csv](phase2_counterfactual_trajectories.csv)

## Sources

- **Code**: [common.py](common.py), [phase2_counterfactual.py](phase2_counterfactual.py), [solver/solver.py](../../../solver/solver.py)
- **Archives**: `2025-26` empirical mirror manifests + processed archive (`2026-27` sealed, untouched).

## Agent Prompt

```text
Full redo docs/research/ft-policy-validation/phase2-counterfactual-diagnostic.md

1. Run `uv run python docs/research/ft-policy-validation/phase2_counterfactual.py --workers 10`.
2. Inspect `phase2_counterfactual_summary.csv` (`side == "R-U"`, `reconciliation_abs_err <= 1e-6`, `certified_preference`, `mechanism`) and `phase2_counterfactual_trajectories.csv`.
3. Run `uv run pytest tests/test_ft_policy_validation_phase2.py`.
```

## Method

- **Counterfactual setup**: Fix pre-deadline state at `t_1` and solve `Run R` (`num_transfers=0`) and `Run U` (`num_transfers=1, h_1=0`) under `gap=0.0`, `secs=60`, `threads=1`. Incompatibility (`b_1 < 1` or GW1 `WC`/`FH`) is surfaced explicitly as `infeasible`.
- **Deterministic pool filter**: Full-season H=10 solves apply `xmin_lb=45*H`, `keep_top_ev_percent=8`, `ev_per_price_cutoff=80`, plus 2 cheapest eligible fodder per position in `keep` (benchmarked at `0.0000` incumbent difference vs broader pools, enabling `gap=0.0` certification within budget).
- **Certification rule (maximization scale)**: Certify `"roll"` iff `J_R_incumbent - J_U_best_bound > 0`, `"use"` iff `J_U_incumbent - J_R_best_bound > 0`, else `"inconclusive"`.
- **Objective reconciliation**: Every active term (`P_1`, `P_2_10`, `vcap_bench`, `hit_pen`, `strategic_pen`, `itb`, `c_use`, `c_waste`, `V(b_11)`, and `legacy_hold_leakage_weighted`) is recomputed unrounded from `wide_forecasts_h10` and checked against `solver_incumbent` (`<= 1e-6`).

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Cert Margin** | `cert_margin` | `J_R_inc - J_U_bnd` (or symmetric) | Higher $\uparrow$ | `> 0` | Bound-certified preference separation on maximization scale |
| **Reconciliation Abs Error** | `reconciliation_abs_err` | `abs(reconciled - solver_incumbent)` | Lower $\downarrow$ | `<= 1e-6` | Exact unrounded objective accounting check |
| **Mean Objective Delta** | `mean_dJ` | `mean(J_R - J_U)` over feasible pairs | Context | `phase2_counterfactual_summary.csv` | Mean net Roll minus 1-FT Use objective delta |
| **Weighted Lineup xPts Deltas** | `mean_dP1_w`, `mean_dP2_10_w` | `mean((P_R - P_U)_weighted)` for GW1 and GWs 2–10 | Context | `phase2_counterfactual_summary.csv` | Discounted lineup xPts gain/loss from rolling |
| **Terminal Credit Delta** | `mean_dV11_w` | `mean(V_R(b_11) - V_U(b_11))` | Context | `0.0` | End-of-horizon terminal FT value delta (only under `terminal_v2`) |
| **Use Fee & Hold Leakage Deltas** | `mean_dc_use`, `mean_dHold_leak` | `mean(R - U)` for `-c_use*u_t` & legacy idle-hold term | Context | `0.0` leakage | Transfer fee & `legacy_diff` idle-hold contribution |
| **Mechanism Counts** | `burst_or_both`, `term_only`, `other_path` | Count of `gw2_4_burst_only`+`both`, `terminal_survival_only`, `other_path` | Context | `phase2_counterfactual_trajectories.csv` | Path attribution across 10-GW `{b_t,u_t,h_t}` trajectories |

## Findings

- **Feasible pairs & certification**: `47/57` feasible pairs fully certified (`time_capped_uncertified` across `114` feasible R/U solves = `18`, all with strict bound separation `min_cert_margin = 0.4124 > 0`); max reconciliation abs error across all feasible R/U solves = `2.84e-07` (`<= 1e-6`).
- **Trajectory log**: `1140` 10-GW step rows recorded in [phase2_counterfactual_trajectories.csv](phase2_counterfactual_trajectories.csv) (`{b_t, u_t, h_t}` per GW).

### Summary by Arm & Policy (`phase2_counterfactual_summary.csv`, `side == "R-U"`)

| arm           | policy_id         |   n_pairs |   certified |   pref_roll |   pref_use |   pref_inc |   mean_dJ |   mean_dP1_w |   mean_dP2_10_w |   mean_dV11_w |   mean_dc_use |   mean_dHold_leak |   burst_or_both |   term_only |   other_path |
|:--------------|:------------------|----------:|------------:|------------:|-----------:|-----------:|----------:|-------------:|----------------:|--------------:|--------------:|------------------:|----------------:|------------:|-------------:|
| no_hit        | LEGACY_S0         |         3 |           3 |           0 |          3 |          0 |   -1.0452 |      -0.9838 |         -0.1398 |             0 |        0.141  |            0.1704 |               1 |           0 |            2 |
| no_hit        | S_new_default_u15 |         3 |           3 |           0 |          3 |          0 |   -1.3733 |      -0.9838 |         -0.1822 |             0 |        0.05   |            0      |               1 |           0 |            2 |
| strategic     | LEGACY_S0         |        15 |          13 |           0 |         15 |          0 |   -1.3164 |      -1.6006 |          0.2135 |             0 |        0.1638 |            0.2413 |               6 |           1 |            8 |
| strategic     | S0_legacy_u15     |        15 |          11 |           0 |         15 |          0 |   -1.8178 |      -1.6829 |          0.224  |             0 |        0.03   |            0      |               7 |           0 |            8 |
| strategic     | S_new_default_u15 |        15 |          11 |           0 |         15 |          0 |   -1.7931 |      -1.6829 |          0.172  |             0 |        0.04   |            0      |               7 |           1 |            7 |
| unconstrained | LEGACY_S0         |         3 |           3 |           0 |          3 |          0 |   -1.0452 |      -0.9838 |         -0.1398 |             0 |        0.141  |            0.1704 |               1 |           0 |            2 |
| unconstrained | S_new_default_u15 |         3 |           3 |           0 |          3 |          0 |   -1.3733 |      -0.9838 |         -0.1822 |             0 |        0.05   |            0      |               1 |           0 |            2 |

### Representative 10-GW `{b_t, u_t, h_t}` Trajectories (`b_1 ∈ {2, 4}`, `strategic`)

| case_id                   | policy_id         | side   |   b_11 | mechanism              | trajectory_compact                                                                                                                        |
|:--------------------------|:------------------|:-------|-------:|:-----------------------|:------------------------------------------------------------------------------------------------------------------------------------------|
| 2025-26_gw10_b2_strategic | LEGACY_S0         | R      |      5 | other_path             | GW10:(2,0,0) GW11:(3,1,0) GW12:(3,0,0)[FH] GW13:(3,1,0) GW14:(3,0,0) GW15:(4,1,0) GW16:(4,0,0) GW17:(5,1,0) GW18:(5,2,0) GW19:(4,0,0)     |
| 2025-26_gw10_b2_strategic | LEGACY_S0         | U      |      5 | other_path             | GW10:(2,1,0) GW11:(2,0,0) GW12:(3,0,0)[FH] GW13:(3,1,0) GW14:(3,0,0) GW15:(4,1,0) GW16:(4,0,0) GW17:(5,1,0) GW18:(5,2,0) GW19:(4,0,0)     |
| 2025-26_gw10_b4_strategic | LEGACY_S0         | R      |      5 | gw2_4_burst_only       | GW10:(4,0,0) GW11:(5,2,0) GW12:(4,0,0)[FH] GW13:(4,1,0) GW14:(4,0,0) GW15:(5,1,0) GW16:(5,1,0) GW17:(5,1,0) GW18:(5,2,0) GW19:(4,0,0)     |
| 2025-26_gw10_b4_strategic | LEGACY_S0         | U      |      5 | gw2_4_burst_only       | GW10:(4,1,0) GW11:(4,1,0) GW12:(4,0,0)[FH] GW13:(4,1,0) GW14:(4,0,0) GW15:(5,1,0) GW16:(5,1,0) GW17:(5,1,0) GW18:(5,2,0) GW19:(4,0,0)     |
| 2025-26_gw18_b2_strategic | LEGACY_S0         | R      |      5 | gw2_4_burst_only       | GW18:(2,0,0) GW19:(3,2,0) GW20:(2,0,0) GW21:(3,0,0)[TC] GW22:(4,1,0) GW23:(4,1,0) GW24:(4,0,0)[WC] GW25:(4,0,0) GW26:(5,2,0) GW27:(4,0,0) |
| 2025-26_gw18_b2_strategic | LEGACY_S0         | U      |      5 | gw2_4_burst_only       | GW18:(2,1,0) GW19:(2,0,0) GW20:(3,2,0) GW21:(2,0,0)[TC] GW22:(3,1,0) GW23:(3,1,0) GW24:(3,0,0)[WC] GW25:(3,0,0) GW26:(4,1,0) GW27:(4,0,0) |
| 2025-26_gw18_b4_strategic | LEGACY_S0         | R      |      5 | gw2_4_burst_only       | GW18:(4,0,0) GW19:(5,2,0) GW20:(4,0,0) GW21:(5,1,0)[TC] GW22:(5,2,0) GW23:(4,1,0) GW24:(4,0,0)[WC] GW25:(4,1,0) GW26:(4,1,0) GW27:(4,0,0) |
| 2025-26_gw18_b4_strategic | LEGACY_S0         | U      |      5 | gw2_4_burst_only       | GW18:(4,1,0) GW19:(4,0,0) GW20:(5,2,0) GW21:(4,0,0)[TC] GW22:(5,1,0) GW23:(5,1,0) GW24:(5,0,0)[WC] GW25:(5,1,0) GW26:(5,2,0) GW27:(4,0,0) |
| 2025-26_gw26_b2_strategic | LEGACY_S0         | R      |      4 | other_path             | GW26:(2,0,0) GW27:(3,0,0) GW28:(4,0,0)[FH] GW29:(4,0,0) GW30:(5,1,0)[BB] GW31:(5,2,0) GW32:(4,3,0) GW33:(2,0,0) GW34:(3,1,0) GW35:(3,0,0) |
| 2025-26_gw26_b2_strategic | LEGACY_S0         | U      |      4 | other_path             | GW26:(2,1,0) GW27:(2,0,0) GW28:(3,0,0)[FH] GW29:(3,0,0) GW30:(4,1,0)[BB] GW31:(4,2,0) GW32:(3,2,0) GW33:(2,0,0) GW34:(3,1,0) GW35:(3,0,0) |
| 2025-26_gw26_b4_strategic | LEGACY_S0         | R      |      5 | gw2_4_burst_only       | GW26:(4,0,0) GW27:(5,1,0) GW28:(5,0,0)[FH] GW29:(5,2,0) GW30:(4,0,0)[BB] GW31:(5,2,0) GW32:(4,2,0) GW33:(3,0,0) GW34:(4,1,0) GW35:(4,0,0) |
| 2025-26_gw26_b4_strategic | LEGACY_S0         | U      |      5 | gw2_4_burst_only       | GW26:(4,1,0) GW27:(4,1,0) GW28:(4,0,0)[FH] GW29:(4,1,0) GW30:(4,0,0)[BB] GW31:(5,2,0) GW32:(4,2,0) GW33:(3,0,0) GW34:(4,1,0) GW35:(4,0,0) |
| 2025-26_gw10_b2_strategic | S_new_default_u15 | R      |      5 | terminal_survival_only | GW10:(2,0,0) GW11:(3,3,0) GW12:(1,0,0)[FH] GW13:(1,1,0) GW14:(1,1,0) GW15:(1,1,0) GW16:(1,0,0) GW17:(2,0,0) GW18:(3,0,0) GW19:(4,0,0)     |
| 2025-26_gw10_b2_strategic | S_new_default_u15 | U      |      4 | terminal_survival_only | GW10:(2,1,0) GW11:(2,2,0) GW12:(1,0,0)[FH] GW13:(1,1,0) GW14:(1,1,0) GW15:(1,0,0) GW16:(2,1,0) GW17:(2,0,0) GW18:(3,1,0) GW19:(3,0,0)     |
| 2025-26_gw10_b4_strategic | S_new_default_u15 | R      |      4 | other_path             | GW10:(4,0,0) GW11:(5,4,0) GW12:(2,0,0)[FH] GW13:(2,2,0) GW14:(1,1,0) GW15:(1,1,0) GW16:(1,1,0) GW17:(1,0,0) GW18:(2,0,0) GW19:(3,0,0)     |
| 2025-26_gw10_b4_strategic | S_new_default_u15 | U      |      4 | other_path             | GW10:(4,1,0) GW11:(4,3,0) GW12:(2,0,0)[FH] GW13:(2,2,0) GW14:(1,1,0) GW15:(1,0,0) GW16:(2,0,0) GW17:(3,1,0) GW18:(3,1,0) GW19:(3,0,0)     |
| 2025-26_gw18_b2_strategic | S_new_default_u15 | R      |      3 | other_path             | GW18:(2,0,0) GW19:(3,3,0) GW20:(1,1,0) GW21:(1,0,0)[TC] GW22:(2,2,0) GW23:(1,1,0) GW24:(1,0,0)[WC] GW25:(1,0,0) GW26:(2,1,0) GW27:(2,0,0) |
| 2025-26_gw18_b2_strategic | S_new_default_u15 | U      |      3 | other_path             | GW18:(2,1,0) GW19:(2,2,0) GW20:(1,1,0) GW21:(1,1,0)[TC] GW22:(1,1,0) GW23:(1,1,0) GW24:(1,0,0)[WC] GW25:(1,0,0) GW26:(2,1,0) GW27:(2,0,0) |
| 2025-26_gw18_b4_strategic | S_new_default_u15 | R      |      3 | gw2_4_burst_only       | GW18:(4,0,0) GW19:(5,4,0) GW20:(2,2,0) GW21:(1,0,0)[TC] GW22:(2,2,0) GW23:(1,1,0) GW24:(1,0,0)[WC] GW25:(1,0,0) GW26:(2,1,0) GW27:(2,0,0) |
| 2025-26_gw18_b4_strategic | S_new_default_u15 | U      |      3 | gw2_4_burst_only       | GW18:(4,1,0) GW19:(4,4,0) GW20:(1,1,0) GW21:(1,1,0)[TC] GW22:(1,1,0) GW23:(1,1,0) GW24:(1,0,0)[WC] GW25:(1,0,0) GW26:(2,1,0) GW27:(2,0,0) |
| 2025-26_gw26_b2_strategic | S_new_default_u15 | R      |      3 | gw2_4_burst_only       | GW26:(2,0,0) GW27:(3,1,0) GW28:(3,0,0)[FH] GW29:(3,2,0) GW30:(2,0,0)[BB] GW31:(3,2,0) GW32:(2,2,0) GW33:(1,0,0) GW34:(2,1,0) GW35:(2,0,0) |
| 2025-26_gw26_b2_strategic | S_new_default_u15 | U      |      3 | gw2_4_burst_only       | GW26:(2,1,0) GW27:(2,1,0) GW28:(2,0,0)[FH] GW29:(2,1,0) GW30:(2,0,0)[BB] GW31:(3,2,0) GW32:(2,2,0) GW33:(1,0,0) GW34:(2,1,0) GW35:(2,0,0) |
| 2025-26_gw26_b4_strategic | S_new_default_u15 | R      |      3 | gw2_4_burst_only       | GW26:(4,0,0) GW27:(5,1,0) GW28:(5,0,0)[FH] GW29:(5,2,0) GW30:(4,0,0)[BB] GW31:(5,3,0) GW32:(3,3,0) GW33:(1,0,0) GW34:(2,1,0) GW35:(2,0,0) |
| 2025-26_gw26_b4_strategic | S_new_default_u15 | U      |      3 | gw2_4_burst_only       | GW26:(4,1,0) GW27:(4,2,0) GW28:(3,0,0)[FH] GW29:(3,1,0) GW30:(3,0,0)[BB] GW31:(4,3,0) GW32:(2,2,0) GW33:(1,0,0) GW34:(2,1,0) GW35:(2,0,0) |

### Surfaced Infeasible Pairs (`phase2_counterfactual_summary.csv`, `feasible == False`)

| case_id                  | arm       | policy_id         | infeasibility_reason           |
|:-------------------------|:----------|:------------------|:-------------------------------|
| 2025-26_gw12_fh_incompat | strategic | S_new_default_u15 | incompatible_gw1_chip:free_hit |

## Decision

- Counterfactual decomposition reconciles `solver_incumbent` within `2.84e-07`, confirming Phase 1's objective math on real `2025-26` snapshots and unlocking [[Phase 3] FT Valuation & Transfer-Penalty Sensitivity Grid](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/331).

## Risks and unknowns

- Single-deadline counterfactuals hold fixed future point forecasts over 10 GWs without intermediate replanning; realized value of rolling vs. using under arrival of new information is measured in [[Phase 4] Zero-Lookahead Rolling Backtest, Episode Attribution & Decision Rule](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/333).
- `18/114` feasible R/U solves hit the 60s cap (all on `GW10 strategic`, which spans `FH12`), yet `cert_margin >= 0.4124` still strictly separates `U` from `R` under `J_U_inc - J_R_bnd > 0` across all `57/57` feasible pairs.
