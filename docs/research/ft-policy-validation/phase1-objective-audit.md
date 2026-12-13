# Phase 1: 10-GW FT Objective Mechanics, Boundaries & Solver Gaps Audit

**Updated**: 2026-12-13T23:20:00+07:00  
**Data stamp**: Synthetic hand-calculated MILP fixtures (`GW1–GW38` boundary specs; `2026-27` sealed, untouched)  
**Season**: Synthetic (`H=1`, `H=2`, `H=4`, `H=6`, `H=9`, `H=10`)  
**Status**: Active (Phase 1 complete; live `solver/live_ft_policy.py`, frozen promotion replay, `docs/glossary/solver-and-dashboard.md`, `ADR 0065` unchanged until Phase 4 decision)  
**Purpose**: Audit 10-GW MILP FT objective terms, discounting exponents, GW38 terminal/waste boundaries, WC/FH bank preservation, 50% sell-on budget haircut, and gap certification (`mip_rel_gap=0.0`, `actual_abs_gap<=0.01`) before Phases 2–4 of [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329).  
**Scope**: `solve_multi_period_fpl` FT objective modes (`"legacy_diff"` vs. opt-in `"terminal_v2"`), `serialize_transfer_plan` certification metadata, closed-form fixture verification. Excluded: live policy parameter edits, projection tuning, historical backtests (Phases 2–4).  
**Related**: [Issue #330](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/330) · [Issue #329](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) · [ADR 0065](../../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md) · [ADR 0081](../../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md)  
**Artifact**: [phase1_objective_audit.csv](phase1_objective_audit.csv) · [phase1_audit.py](phase1_audit.py)

## Sources

- **Primary (Repo Code & Governance)**: [solver/solver.py](../../../solver/solver.py), [solver/transfer_plan.py](../../../solver/transfer_plan.py), [solver/live_ft_policy.py](../../../solver/live_ft_policy.py), [backtesting/native_transfer_solver.py](../../../backtesting/native_transfer_solver.py), [tests/test_ft_objective_audit.py](../../../tests/test_ft_objective_audit.py), [ADR 0065](../../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md), [Eval Canon](../EVAL-CANON.md), [Archive Testing](../../testing/archive-testing.md).
- **Repository data**: Deterministic 15-player + candidate fixtures inside [phase1_audit.py](phase1_audit.py) and [tests/test_ft_objective_audit.py](../../../tests/test_ft_objective_audit.py).

**Source boundary**: Zero live or sealed `2026-27` data accessed. Expected values in [phase1_objective_audit.csv](phase1_objective_audit.csv) come from closed-form hand math vs. HiGHS MILP solutions.

## Agent Prompt

```text
Full redo docs/research/ft-policy-validation/phase1-objective-audit.md

1. Inspect solver/solver.py (`FT_OBJECTIVE_MODES`, `_cumulative_terminal_ft_values`, `build_solver_certification_metadata`, `_build_ft_objective_audit`), solver/transfer_plan.py, and tests/test_ft_objective_audit.py.
2. Run `uv run python docs/research/ft-policy-validation/phase1_audit.py` to regenerate `phase1_objective_audit.csv` and this note's cached table; confirm all rows satisfy `audit_pass == True` and `abs_err <= 1e-6`.
3. Run `uv run pytest tests/test_ft_objective_audit.py tests/test_strategic_solver.py tests/test_solver_tightening.py tests/test_transfer_plan_scenarios.py tests/test_solve.py`.
4. Confirm `solver/live_ft_policy.py`, `backtesting/native_transfer_solver.py`, `docs/glossary/solver-and-dashboard.md`, and `docs/adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md` remain untouched.
```

## Method

**Method type**: White-box algebraic audit + independent closed-form MILP fixture verification.

**Inputs**:
- `S_new_default` schedule `(1.60, 0.70, 0.20, 0.00)` (`V(1..5) = (0.00, 1.60, 2.30, 2.50, 2.50)`), `decay_base = 0.85`, `c_use = 0.15`, `c_waste = 0.50`, `hit_cost = 4.0`.
- `ft_objective_mode` switch in [solver/solver.py](../../../solver/solver.py): `"legacy_diff"` (default) vs. `"terminal_v2"` (audited target).

**Procedure**:
1. Audit `gw_ft_gain`, `ft_penalty`, `last_gw` clipping, `ft_base` WC/FH preservation, 50% sell-on haircut, HiGHS gap/bound attributes.
2. Implement opt-in `ft_objective_mode="terminal_v2"`, `mip_abs_gap`, `build_solver_certification_metadata` preserving `"legacy_diff"` bit-for-bit.
3. Run 23 closed-form scenarios in [phase1_audit.py](phase1_audit.py) -> [phase1_objective_audit.csv](phase1_objective_audit.csv) (regenerating cached table below) + unit tests in [tests/test_ft_objective_audit.py](../../../tests/test_ft_objective_audit.py).

**Definitions and assumptions**:
- **Discount convention (`"terminal_v2"`)**: Lineup xPts, official `-4` hits, Strategic penalties, `c_waste` in GW `w` discounted by $\gamma^{w - t_0}$ ($\gamma = 1$ under `objective="regular"`). Terminal bank $V(b_{t+H})$ credited once at $\gamma^H$ (`0` if `last_gw == 38`). Transfer-use fee `c_use` **undiscounted** ($\gamma^0 = 1$), charged **only on free transfers used** ($\min(u_w, b_w)$), never stacking on paid `-4` hits.
- **Waste convention (`"terminal_v2"`)**: 5-FT overflow (`b_w - u_w + 1 > 5` on non-WC/FH weeks) incurs `c_waste` discounted at $\gamma^{w - t_0}$; at `w = 38`, `c_waste(38) = 0` and `V(b_39) = 0`.
- **Sell-on haircut**: `selling_price = purchase_price + (now_cost - purchase_price) // 2` constrains `in_the_bank` via `transfer_out_first[p, w]` and FH `fh_sell_price[p]`, independent of `c_use`.

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Objective Abs Error** | `abs_err` | $\lvert J_{\text{actual}} - J_{\text{expected}} \rvert$ | Lower $\downarrow$ | `<= 1e-6` | Absolute discrepancy between HiGHS objective and closed-form hand math. |
| **Actual Absolute Gap** | `actual_abs_gap` | $\max(0, \text{best\_bound} - \text{incumbent})$ | Lower $\downarrow$ | `<= 0.01` | Absolute gap vs. dual bound under `mip_rel_gap = 0.0`, `mip_abs_gap = 0.01`. |

**Validation boundary**: Applies to [solver/solver.py](../../../solver/solver.py) (`solve_multi_period_fpl`). Live `solver/live_ft_policy.py` stays on `"legacy_diff"` until Phase 4 verdict determines replacement policy.

## Findings

### Evidence

All rows in [phase1_objective_audit.csv](phase1_objective_audit.csv) pass (`audit_pass`, `certified`, `abs_err <= 1e-6`, `actual_abs_gap <= 0.01`):

1. **Discounted weekly FT differences (`legacy_diff_h10_roll` vs. `terminal_v2_h10`):** `"legacy_diff"` sums $\gamma^k (V(b_{t+k+1}) - V(b_{t+k}))$ inside `gw_total`, leaving $(1-\gamma)=15\%$/wk intermediate holding bonus and $\gamma^9$ terminal weight vs. `"terminal_v2"` single $\gamma^H V(b_{t+H})$ (`terminal_v2_h1`, `terminal_v2_h6`, `terminal_v2_h10`, `terminal_v2_regular_h4` `actual_obj` vs. `expected_obj`).
2. **Transfer-use fee `c_use` & paid-hit separation (`c_use_undiscounted_*`, `paid_hit_*`):** `"terminal_v2"` charges undiscounted `c_use` identically across GW1 vs. GW3 (`c_use_undiscounted_early_gw1` == `c_use_undiscounted_late_gw3` `actual_obj`) and on free transfers only (`paid_hit_terminal_v2`, `paid_hit_gw2_terminal_v2`, `paid_hit_strategic_terminal_v2`), whereas `"legacy_diff"` stacks `c_use` onto paid hits and discounts by $\gamma^k$ (`paid_hit_legacy_diff`, `paid_hit_gw2_legacy_diff`).
3. **Overflow & GW38 boundaries (`c_waste_discounted_h2`, `boundary_gw28`–`boundary_gw38`):** `"terminal_v2"` discounts `c_waste` at $\gamma^k$, transitions `GW28` ($\gamma^{10} V(5)$) to `GW29`/`GW30` (`V(b_39)=0`), and zeroes both `V(b_39)` and `c_waste(38)` at `GW38`.
4. **WC/FH preservation, 50% sell-on haircut, & gap certification (`bank_preserve_*`, `sell_on_50pct_haircut*`):** WC and FH preserve `5 -> 5` and `3 -> 3 -> 4` FT banks (`c_use=0`, `c_waste=0`). 50% sell-on haircut constrains both regular (`sell_on_50pct_haircut`) and FH (`sell_on_50pct_haircut_fh`) budgets independently of `c_use`. Solver exposes `mip_rel_gap`, `incumbent`, `best_bound`, `actual_abs_gap`, `certified`, `certification_label`.

<!-- BEGIN_AUDIT_TABLE -->
| `scenario_id` | `ft_objective_mode` | `horizon` | `expected_obj` | `actual_obj` | `abs_err` | `mip_rel_gap` | `actual_abs_gap` | `certified` | `audit_pass` |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| `terminal_v2_h1` | `terminal_v2` | 1 | `61.36` | `61.36` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `terminal_v2_h6` | `terminal_v2` | 6 | `250.08306754` | `250.08306754` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `terminal_v2_h10` | `terminal_v2` | 10 | `321.74242427` | `321.74242427` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `terminal_v2_regular_h4` | `terminal_v2` | 4 | `242.5` | `242.5` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `legacy_diff_h10_roll` | `legacy_diff` | 10 | `323.58973826` | `323.58973826` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `c_use_undiscounted_early_gw1` | `terminal_v2` | 4 | `192.35251562` | `192.35251562` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `c_use_undiscounted_late_gw3` | `terminal_v2` | 4 | `192.35251562` | `192.35251562` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `paid_hit_terminal_v2` | `terminal_v2` | 1 | `55.85` | `55.85` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `paid_hit_legacy_diff` | `legacy_diff` | 1 | `55.7` | `55.7` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `paid_hit_gw2_legacy_diff` | `legacy_diff` | 2 | `107.4575` | `107.4575` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `paid_hit_gw2_terminal_v2` | `terminal_v2` | 2 | `107.3` | `107.3` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `paid_hit_strategic_terminal_v2` | `terminal_v2` | 1 | `55.3646` | `55.3646` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `c_waste_discounted_h2` | `terminal_v2` | 2 | `111.88125` | `111.88125` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `boundary_gw28` | `terminal_v2` | 10 | `321.74242427` | `321.74242427` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `boundary_gw29` | `terminal_v2` | 10 | `321.25023826` | `321.25023826` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `boundary_gw30` | `terminal_v2` | 9 | `307.35322149` | `307.35322149` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `boundary_gw38` | `terminal_v2` | 1 | `60.0` | `60.0` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `bank_preserve_wc_ft5` | `terminal_v2` | 1 | `66.125` | `66.125` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `bank_preserve_wc_ft3` | `terminal_v2` | 2 | `116.80625` | `116.80625` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `bank_preserve_fh_ft5` | `terminal_v2` | 1 | `66.125` | `66.125` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `bank_preserve_fh_ft3` | `terminal_v2` | 2 | `116.80625` | `116.80625` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `sell_on_50pct_haircut` | `terminal_v2` | 1 | `63.85` | `63.85` | `0.0` | `0.0` | `0.0` | `True` | `True` |
| `sell_on_50pct_haircut_fh` | `terminal_v2` | 1 | `64.0` | `64.0` | `0.0` | `0.0` | `0.0` | `True` | `True` |
<!-- END_AUDIT_TABLE -->

### Alternatives

- Switching `solver/live_ft_policy.py` to `"terminal_v2"` in Phase 1 rejected during grilling to keep live planner untouched until Phases 2–4 evaluate policy outcomes.

## Decision

**Verdict**: Opt-in `ft_objective_mode="terminal_v2"` and gap/bound certification in [solver/solver.py](../../../solver/solver.py) pass all [phase1_objective_audit.csv](phase1_objective_audit.csv) checks and unblock Phases 2–4 while keeping live defaults on `"legacy_diff"`.

**Recommended action**:
- Run Phases 2–4 remotely with `ft_objective_mode="terminal_v2"` for candidate policies and `ft_objective_mode="legacy_diff"` for `LEGACY_S0`.
- Keep `solver/live_ft_policy.py`, `docs/glossary/solver-and-dashboard.md`, and `ADR 0065` unchanged until Phase 4 review.

**Trigger / kill switch**:
- Re-open Phase 1 if any Phase 2 counterfactual fails incumbent reconciliation within `1e-6`.

## Risks and unknowns

- External Gurobi CLI mode (`solver == "gurobi"`) does not emit HiGHS `mip_dual_bound` certification fields; local/remote validation uses HiGHS (`solver == "highs"`).

## Refresh checklist

- [x] `Updated` uses ISO 8601 timestamp with timezone.
- [x] `Data stamp` identifies current evidence cutoff (`2026-27` sealed, untouched).
- [x] `Season` and scope remain accurate.
- [x] Source URLs, publication dates, and access dates checked.
- [x] Source synthesis and Project interpretation remain separate.
- [x] Unvalidated claims labeled.
- [x] Agent Prompt remains runnable and points to stable slug.
- [x] Scratch files removed from `.tmp/agent/`.
