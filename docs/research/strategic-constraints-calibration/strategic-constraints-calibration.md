# Strategic Arm Constraints Calibration & #345 Outfield Cover

**Updated**: 2026-12-13T09:30:00+00:00  
**Data stamp**: `2025-26` (`S-1`, seed `2024-25`) and `2024-25` (`S-2`, seed `2023-24`) Season Archives (GW1–38); `2026-27` strictly sealed  
**Season**: Multi-season (`2025-26`, `2024-25`)  
**Status**: Active (`F3_F2_plus_gk_risk` adopted for live Strategic arm in [ADR 0081](../../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md); promotion replay unchanged)  
**Purpose**: Diagnose baseline Strategic constraint gaps including [Issue #345](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/345) (GKP loophole + missing positional `min+1` outfield cover), calibrate starter/hit/GK/chip-aware levers, and select the live Strategic policy for operator approval without touching the frozen promotion replay pipeline.  
**Scope**: Pruning parity verification, Stage 0 76-GW baseline audit, Stage 1A 76-GW direct `#345` comparison, Stage 1B 24-lever + BB/FH chip audit across 16 stratified GWs (`S-1` + `S-2`), and Stage 2 5-way 76-GW rolling confirmation on `early_wildcard`. Excluded: frozen promotion replay (`backtesting/native_transfer_solver.py`), FT schedule tuning (`ADR 0065`), and sealed `2026-27`.  
**Related**: [Issue #345](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/345) · [ADR 0061](../../adr/0061-strategic-variance-scenario-and-unconstrained-rename.md) · [ADR 0065](../../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md) · [ADR 0074](../../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md) · [ADR 0081](../../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md)  
**Artifact**: [pruning_parity.csv](pruning_parity.csv) · [stage0_baseline_audit.csv](stage0_baseline_audit.csv) · [stage0_baseline_weekly.csv](stage0_baseline_weekly.csv) · [stage1_rolling_345.csv](stage1_rolling_345.csv) · [stage1_panel_gws.csv](stage1_panel_gws.csv) · [stage1_lever_sweep.csv](stage1_lever_sweep.csv) · [stage1_chip_audit.csv](stage1_chip_audit.csv) · [stage2_rolling_finalists.csv](stage2_rolling_finalists.csv) · [stage2_rolling_finalists_weekly.csv](stage2_rolling_finalists_weekly.csv) · [runner.py](runner.py)

## Sources

- **Primary (Repo Code & Governance)**: [solver/scenarios.py](../../../solver/scenarios.py), [solver/solver.py](../../../solver/solver.py), [solver/xmins_risk.py](../../../solver/xmins_risk.py), [backtesting/native_transfer_solver.py](../../../backtesting/native_transfer_solver.py), [backtesting/rolling_replay.py](../../../backtesting/rolling_replay.py), [ADR 0061](../../adr/0061-strategic-variance-scenario-and-unconstrained-rename.md), [ADR 0065](../../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md), [ADR 0074](../../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md).
- **Repository data**: `2025-26` Season Archive + causal forecast cache and `2024-25` Season Archive + causal forecast cache (`position_id != 5`) generated with Champion `glm_def_l10_sup_k8` and `ADR 0074` `early_wildcard` shared chip calendar (`GW1–38`).
- **Issue scope**: [Issue #345](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/345) operator grilling session locking `1+1` GKP budget preservation (`1` nailed GK + `1` £4.0m non-playing GK = `0` bench-cover penalty), BB/FH chip-aware waivers, and empirical multi-season operator-decision governance outside promotion gates.

**Source boundary**: All backtest numbers come from unsealed `2025-26` (`S-1`) and `2024-25` (`S-2`) empirical rolling replays inside [runner.py](runner.py). `2026-27` realized outcomes were never accessed.

## Agent Prompt

```text
Full redo docs/research/strategic-constraints-calibration/strategic-constraints-calibration.md

1. Inspect solver/scenarios.py, solver/solver.py, and docs/research/strategic-constraints-calibration/runner.py.
2. Verify pruning parity: `uv run python docs/research/strategic-constraints-calibration/runner.py --phase parity --workers 2 --max-minutes 7` and confirm pruning_parity.csv column `abs_obj_diff` <= 1e-5 with `parity_pass` == True.
3. Run Stage 0 (`--phase stage0`), Stage 1A (`--phase rolling-345`), Stage 1B (`--phase stage1-paired`), and Stage 2 rolling confirmation (`--phase stage2-rolling`) in chunked <=7-minute passes on `2025-26` and `2024-25` only (keep `2026-27` sealed).
4. Refresh all findings strictly from companion CSV cells (`stage0_baseline_audit.csv`, `stage1_rolling_345.csv`, `stage1_lever_sweep.csv`, `stage1_chip_audit.csv`, `stage2_rolling_finalists.csv`, `stage2_rolling_finalists_weekly.csv`).
5. Delete `.tmp/agent/strategic-constraints-calibration/` scratch before finishing.
```

## Method

**Method type**: Multi-stage empirical calibration (exact pruning parity, failure-mode rolling audit, 24-lever common-state paired sweep, and 76-GW multi-season rolling confirmation).

**Inputs**:
- `2025-26` (`S-1`) and `2024-25` (`S-2`) Season Archives with causal issue-time `6`-GW forecasts under `early_wildcard` calendar (`GW1–38`, `H=6` lookahead, `decay_base = 0.85`).
- `B0_current` live pre-#345 Strategic baseline (`starter_xmins_floor=65.0`, `starter_xmins_penalty=10.0`, `xmins_ramp_width=30.0`, `bench_cover_min=12`, `bench_cover_xmins=65.0`, `bench_cover_penalty=1.5`, `def_stack_cap=2`, `def_stack_penalty=1.2`, `gk_transfer_friction=1.5`, `hit_friction=1.8`, `weekly_hit_limit=1`, `DEFAULT_LIVE_FT_OPTIONS`).

**Procedure**:
1. **Pruning Parity (`--phase parity`)**: Verify `_exact_k_domination_prune` parity against full unpruned solves at `target_gap = 0.0` across normal, BB, and FH deadlines (`stress_unified_gk_cap_bb_fh` & `C7_additive_1p5_1p5`) inside `pruning_parity.csv`.
2. **Stage 0 Failure Audit (`--phase stage0`)**: Replay `B0_current` across all `76` GWs (`target_gap = 0.005`, `90s` cap) to count GKP bench-cover loopholes, positional cover gaps, unfilled `0`-pt autosubs, and zero-min GK starts (`stage0_baseline_audit.csv`, `stage0_baseline_weekly.csv`).
3. **Stage 1A Direct `#345` Rolling (`--phase rolling-345`)**: Compare `B0_current` vs `C4_unified_1p5` (`bench_cover_mode="outfield_unified"`, `bench_cover_min=11`, positional `DEF>=4, MID>=3, FWD>=2`, GKP excluded) across `76` GWs (`stage1_rolling_345.csv`).
4. **Stage 1B 24-Lever + Chip Sweep (`--phase stage1-paired`)**: Replay `24` single-lever variants on a `16`-GW stratified panel (`stage1_panel_gws.csv`, paired from `B0_current` states across stress, chip, and random GWs) scoring both realized `1`-GW net pts and `6`-GW decayed realized horizon pts (`stage1_lever_sweep.csv`, `stage1_chip_audit.csv`).
5. **Stage 2 Rolling Confirmation (`--phase stage2-rolling`)**: Evaluate operator-selected finalist bundles (`F2_unified_starter4_hits`, `F3_F2_plus_gk_risk`, and operator follow-up `F2_hit0p8`) vs `B0_current` and `C4_unified_1p5` across all `76` GWs (`stage2_rolling_finalists.csv`, `stage2_rolling_finalists_weekly.csv`).

**Definitions and assumptions**:
- **Unified Outfield Cover (`outfield_unified`)**: Continuous slack $bc_s \ge 11 - \sum_{p \in \text{out}} c_p \text{act}_p$ AND $bc_s \ge s_{\text{DEF}} + s_{\text{MID}} + s_{\text{FWD}}$ where $s_k \ge \text{target}_k - \sum_{p \in k} c_p \text{act}_p$ with $(\text{DEF} \ge 4, \text{MID} \ge 3, \text{FWD} \ge 2)$ (`min_play + 1`), excluding GKP so `1` nailed GK + `1` £4.0m non-playing GK incurs `0` penalty.
- **Started-GK Starter Risk (`include_gk_starter_risk=True`)**: Applies starter `[35m, 65m]` xMins risk ramp on `lineup[p, w]` to starting GKs (and both scoring GKs on BB weeks) while keeping `0` penalty on an unused £4.0m bench GK in regular weeks.

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Total Net Points** | `total_net_points` | $\sum_{t=1}^{38} (\text{gross}_t + \text{cap\_inc}_t - 4\cdot\text{hits}_t)$ | Higher is better $\uparrow$ | Beat `B0_current` (`2,240` S-1 / `2,181` S-2) | Realized 38-GW Official FPL rolling score after paid hits. |
| **Season Delta vs Baseline** | `delta_vs_b0` | $\text{net}(\text{cfg}) - \text{net}(\text{B0\_current})$ | Higher is better $\uparrow$ | Positive across both seasons | Cumulative rolling improvement over pre-#345 baseline. |
| **1-GW Panel Net Sum** | `sum_1gw_net` | $\sum_{g \in \text{panel}} \text{net}_{1\text{GW}}(g)$ | Higher is better $\uparrow$ | Beat `B0_current` (`906`) | Common-state next-GW realized net points across `16` stratified GWs. |
| **6-GW Decayed Panel Mean** | `mean_hgw_decayed` | $\frac{1}{16}\sum_{g \in \text{panel}} \frac{\sum_{k=0}^{H-1} 0.85^k (\text{gross}_{g+k} - 4\cdot\text{hits}_{g+k})}{\sum_{k=0}^{H-1} 0.85^k}$ | Higher is better $\uparrow$ | Beat `B0_current` (`55.33`) | Fixed-denominator realized forward quality metric across `6`-GW horizon. |
| **GKP Loophole GWs** | `gkp_loophole_gws` | GWs with 2 nailed GKs ($\ge 65$m) masking $\le 10$ nailed outfield | Lower is better $\downarrow$ | Reduced (`10` baseline across `76` GWs) | Measures how often `bench_cover_min=12` passes despite $<11$ outfield cover. |
| **Positional Cover Gap GWs** | `pos_cover_gap_gws` | GWs with nailed $\text{DEF}<4$, $\text{MID}<3$, or $\text{FWD}<2$ | Lower is better $\downarrow$ | Reduced (`17` baseline across `76` GWs) | Counts dead-bench weeks where positional autosub cover fails (`#345`). |
| **Unfilled 0-pt Autosubs** | `autosub_unfilled_0pt` | Starters scoring $0$m forced to take $0$ pts when bench fails legal/minutes sub | Lower is better $\downarrow$ | `<=` baseline (`4` across `76` GWs) | Realized unbacked non-appearance losses after official FPL autosubs. |
| **Zero-Min GK GWs** | `zero_min_gk_gws` | Scoring GKs playing $0$ minutes (`normal` or `BB`) with no sub | Lower is better $\downarrow$ | `0` | Catastrophic zero-minute goalkeeper starts avoided by `include_gk_starter_risk`. |

**Validation boundary**: Stage 1B paired deltas (`stage1_lever_sweep.csv`) isolate immediate solver-objective trade-offs across `16` stratified GWs, while cumulative trajectory adaptation requires full `76`-GW Stage 2 rolling confirmation (`stage2_rolling_finalists.csv`) under `target_gap = 0.005` (`90s` timeout).

## Findings

### Evidence

1. **Exact Pruning Parity (`pruning_parity.csv`):** All `8/8` checks (`stress_unified_gk_cap_bb_fh` and `C7_additive_1p5_1p5` across `2025-26` GW1, GW8 BB, GW10, GW12 FH) achieved `abs_obj_diff = 0.0` (`<= 1e-5`) and `parity_pass = True`.
2. **Stage 0 Failure Audit (`stage0_baseline_audit.csv`):** Across `76` GWs on `B0_current` (`4,421` combined net pts: `2,240` `2025-26`, `2,181` `2024-25`), `10` GWs exhibited the GKP loophole (`5` per season), `17` GWs breached positional `min+1` cover (`8` in `2025-26`, `9` in `2024-25`), `4` starters suffered unfilled `0`-pt autosubs (`2025-26`), and `2` scoring GKs registered `0` minutes (`1` per season).
3. **Stage 1A `#345` Direct Rolling (`stage1_rolling_345.csv`):** Switching to `C4_unified_1p5` gained **`+65` combined net pts** (`4,486` vs `4,421`: `-10` in `2025-26` with floor lifted `27 -> 33` and unfilled autosubs halved `4 -> 2`; `+75` in `2024-25` with floor lifted `23 -> 32` and `p10_gw_score` lifted `35.4 -> 42.0`).
4. **Stage 1B Lever & Chip Screening (`stage1_lever_sweep.csv`, `stage1_chip_audit.csv`):**
   - `C4_unified_1p5` achieved highest `6`-GW panel score (`+0.85` `delta_hgw_vs_b0`) among `#345` variants while `C6_additive_1p0_1p0` (`-12` 1-GW / `-0.55` 6-GW) suffered double-counting drag.
   - `S1_pen_4` (`starter_xmins_penalty = 4.0`) gained `+8` 1-GW / `+1.24` 6-GW (`56.57`), removing over-conservatism on `50–64m` starters without collapsing floor risk (`S7_starter_off` lost `-0.24` 6-GW).
   - `S5_gk_starter_risk` (`include_gk_starter_risk = True`) gained **`+15` 1-GW** (`921`) and **`+0.63` 6-GW** (`55.96`), positive on both seasons (`+0.26` `S-1`, `+1.00` `S-2`).
   - `H5_hit_lim2` (`weekly_hit_limit = 2`) gained `+6` 1-GW / `+1.15` 6-GW (`56.48`); `K4_fh_cover_light_def_off` gained `+7` 1-GW / `+0.44` 6-GW while cutting FH solve wall time (`5.60s`).
   - Waiving starter risk on BB (`K1`, `K2`) lost `-5` / `-2` 1-GW and `-0.37` / `-0.26` 6-GW (specifically losing `-5` to `-7` pts in `2024-25 GW31 BB` via `11` playing assets vs `12` in `stage1_chip_audit.csv`); disabling defensive stack (`D1`, `-11` 1-GW), disabling GK friction (`G1`, `-10` 1-GW), and doubling captain risk (`S6`, `-16` 1-GW) all regressed on 1-GW net points.

5. **Stage 2 5-Way 76-GW Rolling Confirmation (`stage2_rolling_finalists.csv`, `stage2_rolling_finalists_weekly.csv`):**

| Config ID | 2025-26 Net ($\Delta$) | 2024-25 Net ($\Delta$) | Combined Net ($\Delta$) | Paid Hits (76 GW) | Min GW Score | Unfilled 0-pt | Zero-Min GKs | Verdict |
|---|---|---|---|---|---|---|---|---|
| `B0_current` | `2,240` (`0`) | `2,181` (`0`) | `4,421` (`0`) | `9` | `23` | `4` | `2` | Baseline |
| `C4_unified_1p5` | `2,230` (`-10`) | `2,256` (`+75`) | `4,486` (`+65`) | `10` | `32` | `3` | `1` | `#345` Only |
| `F2_unified_starter4_hits` | `2,232` (`-8`) | `2,260` (`+79`) | `4,492` (`+71`) | `12` | `29` | `3` | `1` | Superseded by `F3` |
| **`F3_F2_plus_gk_risk`** | **`2,249` (`+9`)** | **`2,260` (`+79`)** | **`4,509` (`+88`)** | `14` | **`32`** | `5` | **`0`** | **Adopted (`ADR 0081`)** |
| `F2_hit0p8` | `2,212` (`-28`) | `2,278` (`+97`) | `4,490` (`+69`) | `14` | `27` | `4` | `1` | Rejected (`S-1` over-hit loss) |

### Alternatives

- **`F2_unified_starter4_hits` (`+71` combined):** Left `include_gk_starter_risk=False`, costing `-17` pts vs `F3` in `2025-26` (kept an injured/0-min GK on `GW30 BB`, whereas `F3` moved to a 2nd nailed GK and fielded `15/15` playing BB starters).
- **`F2_hit0p8` (`+69` combined):** Lowering `hit_friction` from `1.8` to `0.8` induced `-28` over-hitting regression in `2025-26` (`2,212`) and lowered minimum GW score (`27` vs `32`).

## Decision

**Verdict**: Adopt **`F3_F2_plus_gk_risk`** as the live Strategic arm policy ([ADR 0081](../../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md), `Closes #345`) while leaving frozen promotion replay (`backtesting/native_transfer_solver.py`, `backtesting/rolling_replay.py::get_strategic_replay_options()`, `solver/xmins_risk.py` defaults) untouched.

**Recommended action**:
- Original rollout plan: ship `F3` defaults in `solver/scenarios.py`, `solver/solver.py`, `solver/transfer_plan.py`, `commands/solve.py`, `dashboard/planner.py`, and `dashboard/streamlit_planner.py`.
- Keep `hit_friction = 1.8`, `gk_transfer_friction = 1.5`, `def_stack_cap = 2`, and `DEFAULT_LIVE_FT_OPTIONS`.

**Trigger / kill switch**:
- Revert or re-calibrate if `2026-27`+ live Strategic Transfer Plan Scenarios show systematic hit over-spend or exact `_exact_k_domination_prune` parity fails (`> 1e-6` objective delta).

## Risks and unknowns

- Multi-calendar (`mid_wildcard` / `late_wildcard`) rolling sensitivity of `F3` beyond `early_wildcard` was not sweep-tested across `3` calendars; mitigation: Stage 1B paired `16`-GW common-state sweep already controlled calendar anchoring across stratified stress and chip weeks, and Unconstrained/No-Hit sibling arms remain available side-by-side on Transfer Plan Surface.
- Unintentional coupling between live defaults and promotion replay is blocked by keeping `get_strategic_replay_options()` and `backtesting/native_transfer_solver.py` completely isolated and covered by unit tests.

## Refresh checklist

- [x] `Updated` uses ISO 8601 timestamp with timezone.
- [x] `Data stamp` identifies current evidence cutoff (`2025-26` & `2024-25` only; `2026-27` sealed).
- [x] `Season` and scope remain accurate.
- [x] Source URLs, publication dates, and access dates checked.
- [x] Source synthesis and Project interpretation remain separate.
- [x] Unvalidated claims labeled.
- [x] Agent Prompt remains runnable and points to stable slug.
- [x] Scratch files removed from `.tmp/agent/` before PR creation.
