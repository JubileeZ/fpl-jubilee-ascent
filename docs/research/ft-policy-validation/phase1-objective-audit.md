# Phase 1: 10-GW FT Objective Mechanics, Boundaries & Solver Gaps Audit

**Updated**: 2026-12-13T23:05:00+07:00  
**Data stamp**: Synthetic deterministic hand-calculated MILP fixtures (`GW1–GW38` boundary specs; `2026-27` sealed, untouched)  
**Season**: Synthetic (`H=1`, `H=2`, `H=4`, `H=6`, `H=9`, `H=10` boundaries)  
**Status**: Active (Phase 1 complete on `ft-policy-validation`; live `solver/live_ft_policy.py`, frozen promotion replay, `docs/glossary/solver-and-dashboard.md`, and `ADR 0065` intentionally unchanged pending Phases 2–4)  
**Purpose**: Audit 10-GW MILP FT objective terms, discounting exponents, GW38 terminal/waste boundaries, WC/FH bank preservation, 50% sell-on budget haircut, and gap certification (`mip_rel_gap=0.0`, `mip_abs_gap<=0.01`) before running Phases 2–4 of [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329).  
**Scope**: `solve_multi_period_fpl` FT objective mechanics (`"legacy_diff"` vs. opt-in `"terminal_v2"`), `serialize_transfer_plan` certification metadata, and unit/CSV hand-calculation verification. Excluded: live policy parameter changes, projection model tuning, and historical season backtests (Phases 2–4).  
**Related**: [Issue #330](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/330) · [Issue #329](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) · [ADR 0065](../../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md) · [ADR 0081](../../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md)  
**Artifact**: [phase1_objective_audit.csv](phase1_objective_audit.csv) · [phase1_audit.py](phase1_audit.py)

## Sources

- **Primary (Repo Code & Governance)**: [solver/solver.py](../../../solver/solver.py), [solver/transfer_plan.py](../../../solver/transfer_plan.py), [solver/live_ft_policy.py](../../../solver/live_ft_policy.py), [backtesting/native_transfer_solver.py](../../../backtesting/native_transfer_solver.py), [tests/test_ft_objective_audit.py](../../../tests/test_ft_objective_audit.py), [ADR 0065](../../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md), [Eval Canon](../EVAL-CANON.md), [Archive Testing](../../testing/archive-testing.md).
- **Repository data**: Self-contained deterministic 15-player + candidate fixtures generated inside [phase1_audit.py](phase1_audit.py) and [tests/test_ft_objective_audit.py](../../../tests/test_ft_objective_audit.py).

**Source boundary**: Zero live or sealed `2026-27` data accessed. All numeric assertions in [phase1_objective_audit.csv](phase1_objective_audit.csv) derive from independent closed-form hand math compared against HiGHS MILP solutions.

## Agent Prompt

```text
Full redo docs/research/ft-policy-validation/phase1-objective-audit.md

1. Inspect solver/solver.py (`FT_OBJECTIVE_MODES`, `_normalize_terminal_ft_values`, `build_solver_certification_metadata`), solver/transfer_plan.py, and tests/test_ft_objective_audit.py.
2. Run `uv run python docs/research/ft-policy-validation/phase1_audit.py` and confirm all rows in `phase1_objective_audit.csv` report `audit_pass == True` and `abs_err <= 1e-6`.
3. Run `uv run pytest tests/test_ft_objective_audit.py tests/test_strategic_solver.py tests/test_solver_tightening.py tests/test_transfer_plan_scenarios.py tests/test_solve.py`.
4. Confirm `solver/live_ft_policy.py`, `backtesting/native_transfer_solver.py`, `docs/glossary/solver-and-dashboard.md`, and `docs/adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md` remain unchanged until Phase 4 decision.
```

## Method

**Method type**: White-box algebraic audit + independent closed-form MILP fixture verification.

**Inputs**:
- `S_new_default` FT schedule `(1.60, 0.70, 0.20, 0.00)` (`V(1..5) = (0.00, 1.60, 2.30, 2.50, 2.50)`), `decay_base = 0.85`, `c_use = 0.15`, `c_waste = 0.50`, `hit_cost = 4.0`.
- `ft_objective_mode` switch in [solver/solver.py](../../../solver/solver.py): `"legacy_diff"` (default) vs. `"terminal_v2"` (audited target).

**Procedure**:
1. Audit `gw_ft_gain`, `ft_penalty`, `last_gw` clipping, `ft_base` WC/FH preservation, 50% sell-on haircut, and HiGHS gap/bound attributes.
2. Implement opt-in `ft_objective_mode="terminal_v2"`, `mip_abs_gap`, and `build_solver_certification_metadata` without modifying `"legacy_diff"` behavior.
3. Run 20 closed-form hand-calculated audit scenarios in [phase1_audit.py](phase1_audit.py) -> [phase1_objective_audit.csv](phase1_objective_audit.csv) plus 26 unit tests in [tests/test_ft_objective_audit.py](../../../tests/test_ft_objective_audit.py).

**Definitions and assumptions**:
- **Discount convention (`"terminal_v2"`)**: Lineup xPts, official `-4` hits, Strategic penalties, and `c_waste` in gameweek `w` are discounted by $\gamma^{w - t_0}$ ($\gamma = 1$ under `objective="regular"`). Terminal bank value $V(b_{t+H})$ is credited once at $\gamma^H$ (`0` if `last_gw == 38`). Transfer-use fee `c_use` is **undiscounted** ($\gamma^0 = 1$) and charged **only on free transfers used** ($\min(u_w, b_w)$), never stacking on paid `-4` hits.
- **Waste convention (`"terminal_v2"`)**: 5-FT cap overflow (`b_w - u_w + 1 > 5` on non-WC/non-FH weeks) incurs `c_waste` discounted at $\gamma^{w - t_0}$, except `w = 38` where `c_waste(38) = 0` and `V(b_39) = 0`.
- **Sell-on haircut**: `selling_price = purchase_price + (now_cost - purchase_price) // 2` constrains `in_the_bank` on `transfer_out_first[p, w]` and FH `fh_sell_price[p]`, strictly independent of `c_use`.

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Objective Abs Error** | `abs_err` | $\lvert J_{\text{actual}} - J_{\text{expected}} \rvert$ | Lower $\downarrow$ | `<= 1e-6` (`0.0` achieved) | Absolute discrepancy between HiGHS objective and closed-form hand math. |
| **Actual Absolute Gap** | `actual_abs_gap` | $\max(0, \text{best\_bound} - \text{incumbent})$ | Lower $\downarrow$ | `<= 0.01` | Certified optimality tolerance at `mip_rel_gap = 0.0`, `mip_abs_gap = 0.01`. |

**Validation boundary**: Findings apply directly to [solver/solver.py](../../../solver/solver.py) (`solve_multi_period_fpl`). Live `solver/live_ft_policy.py` remains on `"legacy_diff"` until Phase 4 evidence determines whether to switch and which schedule/penalties to adopt.

## Findings

### Evidence

All `20/20` scenarios in [phase1_objective_audit.csv](phase1_objective_audit.csv) (`audit_pass = True`, `abs_err = 0.0`, `actual_abs_gap = 0.0`, `certified = True`) confirm four legacy discrepancies and verify `"terminal_v2"` fixes:

1. **Discounted weekly FT differences (`legacy_diff_h10_roll` vs. `terminal_v2_h10`):** `"legacy_diff"` sums $\gamma^k (V(b_{t+k+1}) - V(b_{t+k}))$ inside `gw_total`, leaving a $(1-\gamma)=15\%$/wk intermediate holding bonus and weighting $V(b_{t+10})$ at $\gamma^9$ instead of $\gamma^{10}$ (`323.58973826` vs. `321.74242427`, exact `+1.847314` residual). `"terminal_v2"` matches $\sum_{k=0}^{H-1}\gamma^k P_k + \gamma^H V(b_{t+H})$ across `H=1`, `H=6`, `H=10`, and `objective="regular"` (`H=4`).
2. **Transfer-use fee `c_use` & paid-hit separation (`c_use_undiscounted_*`, `paid_hit_*`):** `"terminal_v2"` charges `c_use = 0.15` identically (`192.35251562`) for GW1 vs. GW3 transfers and applies `c_use` only to the 1 FT used on a 2-transfer hit week (`55.85` non-strategic; `55.3646` with scaled Strategic `hit_friction`), whereas `"legacy_diff"` discounts `c_use` by $\gamma^k$ and stacks it on the paid hit (`55.70`).
3. **Overflow & GW38 boundaries (`c_waste_discounted_h2`, `boundary_gw28`–`boundary_gw38`):** `"terminal_v2"` discounts `c_waste = 0.50` at $\gamma^k$ (`111.88125`), transitions cleanly from `GW28` (`H=10`, terminal $\gamma^{10} V(5)$) to `GW29` (`H=10`, `V(b_39)=0`) and `GW30` (`H=9`), and zeroes both `V(b_39)=0` and `c_waste(38)=0` at `GW38` (`60.0`).
4. **WC/FH preservation, 50% sell-on haircut, & gap certification (`bank_preserve_*`, `sell_on_50pct_haircut`):** WC and FH preserve `5 -> 5` and `3 -> 3 -> 4` FT banks with `c_use = 0`, `c_waste = 0` (also fixed `ft_base` fallback when omitted by direct callers). The 50% sell-on haircut (`5.0 -> 5.5 => 5.2`) blocks a `5.3` target and permits `5.2` (`63.85`) without altering `c_use = 0.15`. All solves expose `solver_incumbent`, `solver_best_bound`, `solver_actual_abs_gap`, `solver_certified`, and `solver_certification_label`.

### Alternatives

- Switching live defaults in `solver/live_ft_policy.py` immediately in Phase 1 was rejected per grilling agreement so `"legacy_diff"` vs. `"terminal_v2"` can be evaluated cleanly in Phases 2–4 without premature production drift.

## Decision

**Verdict**: Opt-in `ft_objective_mode="terminal_v2"` and gap/bound certification in [solver/solver.py](../../../solver/solver.py) pass all `20/20` Phase 1 hand-calculated checks (`phase1_objective_audit.csv` `audit_pass = True`) and unlock Phases 2–4 while keeping live defaults on `"legacy_diff"` until Phase 4 review.

**Recommended action**:
- Proceed remotely with Phases 2–4 using `ft_objective_mode="terminal_v2"` for candidate policies and `ft_objective_mode="legacy_diff"` for `LEGACY_S0`.
- Keep `solver/live_ft_policy.py`, `docs/glossary/solver-and-dashboard.md`, and `ADR 0065` untouched until Phase 4 results are reviewed.

**Trigger / kill switch**:
- Re-open Phase 1 if any Phase 2 counterfactual reconciliation fails to close within `1e-6` of `solver_incumbent`.

## Risks and unknowns

- Gurobi external CLI mode (`solver == "gurobi"`) does not populate HiGHS `mip_dual_bound` certification fields; all local/remote validation runs use HiGHS (`solver == "highs"`).

## Refresh checklist

- [x] `Updated` uses ISO 8601 timestamp with timezone.
- [x] `Data stamp` identifies current evidence cutoff (`2026-27` sealed, untouched).
- [x] `Season` and scope remain accurate.
- [x] Source URLs, publication dates, and access dates checked.
- [x] Source synthesis and Project interpretation remain separate.
- [x] Unvalidated claims labeled.
- [x] Agent Prompt remains runnable and points to stable slug.
- [x] Scratch files removed from `.tmp/agent/`.
