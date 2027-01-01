# Live Strategic Solver Start-Risk Calibration (`starter_dnp_penalty`, Track 2.2)

**Updated**: 2027-01-01T07:08:00+07:00  
**Data stamp**: `2025-26` (`S-1`, seed `2024-25`) and `2024-25` (`S-2`, seed `2023-24`) Season Archives (GW1–38); `2026-27` strictly sealed  
**Season**: Multi-season (`2025-26`, `2024-25`)  
**Status**: Complete (`starter_dnp_penalty = 2.0` adopted as live Strategic default in Track 2.3 / [ADR 0081](../../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md); frozen promotion replay unchanged)  
**Purpose**: Benchmark an additive start-probability / DNP variance penalty (`starter_dnp_penalty * clip(p_dnp, 0, 1)`) on top of `ADR 0081` F3 (`starter_xmins_penalty=4.0`, `outfield_unified`, `include_gk_starter_risk=True`) and `ADR 0065` Policy G neutral defaults across 76 certified rolling GWs (`S-1` + `S-2`).  
**Scope**: Included: pruning parity verification across normal/BB/FH deadlines, predeclared 6-weight grid `[0.0, 1.0, 2.0, 3.0, 4.0, 6.0]` on `early_wildcard` calendar (`456/456 OPTIMAL`, `gap=0.0`, `threads=1`, `600s` cap). Excluded: frozen promotion replay (`backtesting/native_transfer_solver.py`, `get_strategic_replay_options()`), `projections/exporter.py`, `models/`, `features/`, and sealed `2026-27`.  
**Related**: [Issue #481](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/481) · [Issue #482](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/482) · [Issue #483](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/483) · [Issue #484](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/484) · [ADR 0065](../../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md) · [ADR 0074](../../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md) · [ADR 0081](../../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md)  
**Artifact**: [Pruning Parity](pruning_parity.csv) `abs_obj_diff` · [Summary CSV](start_risk_grid_summary.csv) `total_net_points` / `delta_vs_f3` / `min_gw_score` / `zero_min_starters` / `total_hits` · [Weekly CSV](start_risk_grid_weekly.csv) · [Runner](runner.py)

## Sources

- **Repository data**: `data/archive/2025-26/processed/` (`S-1`, seed `2024-25`), `data/archive/2024-25/processed/` (`S-2`, seed `2023-24`), and SHA-256-verified empirical mirrors (`data/reports/empirical_mirrors/2025-26/` and `2024-25/`).
- **Forecast generator**: Serving Champion `glm_def_l10_sup_k8` via `run_s1_replay.forecast()`, attaching `{w}_p_dnp` via the exact `projections/exporter.py` product rule (`groupby(["player_id", "gameweek_id"])["p_dnp"].prod(min_count=1)`).
- **Governance**: [ADR 0065](../../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md), [ADR 0074](../../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md), [ADR 0081](../../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md).

**Source boundary**: Deterministic historical replays on unsealed `2025-26` (`S-1`) and `2024-25` (`S-2`) only. Zero `2026-27` (`S`) reads.

## Agent Prompt

```text
Full redo docs/research/strategic-start-risk-calibration/strategic-start-risk-calibration.md

1. Verify pruning parity: uv run python docs/research/strategic-start-risk-calibration/runner.py --phase parity
   Confirm pruning_parity.csv abs_obj_diff <= 1e-5 and parity_pass == True on GW1, GW8 (BB), GW10, GW12 (FH).
2. Run certified 76-GW sweep: uv run python docs/research/strategic-start-risk-calibration/runner.py --phase sweep
   Confirm start_risk_grid_summary.csv has optimal_gws == 76 for every combined row across [0.0, 1.0, 2.0, 3.0, 4.0, 6.0].
3. Refresh findings strictly from start_risk_grid_summary.csv and delete .tmp/agent/strategic-start-risk-calibration/.
```

## Method

**Method type**: Certified multi-season rolling MILP parameter sweep (`gap=0.0`, `threads=1`, `time_limit=600s`, `require_optimal=True`).

**Inputs**:
- Host compute scaling ([compute-scaling.md](../../agents/compute-scaling.md)): 8 logical / 4 physical cores, 16 GiB RAM, 0 swap → `serial-safe` (`max_concurrent_runs = 1`, `workers = 4` for forecast caching only).
- Baseline (`0.0`): exact live `ADR 0081` F3 (`starter_xmins_floor=65.0`, `starter_xmins_penalty=4.0`, `xmins_ramp_width=30.0`, `include_gk_starter_risk=True`, `bench_cover_mode="outfield_unified"`, `bench_cover_min=11`, `bench_cover_penalty=1.5`, `def_stack_cap=2`, `def_stack_penalty=1.2`, `hit_friction=1.8` horizon-scaled, `weekly_hit_limit=2`, `bb_waive_bench_cover=True`, `fh_bench_cover_mode="light_outfield"`, `fh_bench_cover_penalty=0.5`, `fh_waive_def_stack=True`) + `ADR 0065` Policy G neutral defaults (`gk_transfer_friction=0.0`, `itb_value=0.0`, `ft_use_penalty=0.0`, `ft_overflow_penalty=0.0`, `spare_ft_hold_weight=0.0`).
- Predeclared grid: `starter_dnp_penalty` ∈ `[0.0, 1.0, 2.0, 3.0, 4.0, 6.0]` applied additively on top of F3 starter risk to `scoring_lineup` (all outfield starters + starting GK; all 15 scoring spots on Bench Boost).
- Chip calendar: `early_wildcard` (`ADR 0074` predeclared calendar) across both `2025-26` (8 chips) and `2024-25` (5 chips).

### Metric Definitions & Direction

| Metric | Column | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Total Net Points** | `total_net_points` | $\sum (\text{gross}_t + \text{cap\_inc}_t - 4\cdot\text{hits}_t)$ | Higher $\uparrow$ | `> 4,505` (combined F3) | Realized net FPL points after paid transfer hits |
| **Delta vs F3** | `delta_vs_f3` | `total_net_points(w) - total_net_points(0.0)` | Higher $\uparrow$ | `> 0` combined; `>= -2` (pref `>= 0`) per season | Net points gain/loss vs `ADR 0081` F3 baseline |
| **Min GW Score** | `min_gw_score` | $\min_t \text{net}_t$ | Higher $\uparrow$ | `>= 25` (combined F3) | Worst single-GW realized net score floor |
| **P10 GW Score** | `p10_gw_score` | 10th percentile of weekly net scores | Higher $\uparrow$ | `>= 37.0` (combined F3) | Lower-tail weekly net score resilience |
| **Zero-Min Starters** | `zero_min_starters` | Count of `scoring_lineup` players with `actual_minutes == 0` | Lower $\downarrow$ | `<= 35` (combined F3) | Total 0-minute appearances among starting XI (15 on BB) |
| **Unfilled 0-pt Autosubs** | `autosub_unfilled_0pt` | Outfield scoring slots ending with `0` mins after official autosubs | Lower $\downarrow$ | `<= 2` (combined F3) | Unbacked non-appearances causing 0-point slots |
| **Total Hits** | `total_hits` | Sum of paid transfers (`max(nt - ft, 0)` on non-chip GWs) | Context | `13` (combined F3) | Transfer hit volume across rolling horizon |

**Validation boundary**: Single-calendar (`early_wildcard`) rolling evaluation on unsealed `S-1` (`2025-26`) and `S-2` (`2024-25`). Frozen promotion replay (`backtesting/native_transfer_solver.py`, `get_strategic_replay_options()`) was not modified.

## Data Feasibility Gates (`EVAL-CANON.md`)

| Gate / Check | Status | Measured Result | Evidence |
|---|---|---|---|
| Historical season firewall | `PASS` | Only `2025-26` (`S-1`) and `2024-25` (`S-2`); `2026-27` sealed | `runner.py` |
| Mirror integrity | `PASS` | `74` `2024-25` mirror files hydrated & SHA-256 verified | `hydrate_mirrors()` |
| `{w}_p_dnp` completeness | `PASS` | All GW1–38 forecasts verified finite & in `[0.0, 1.0]` | `runner.py::_attach_p_dnp_to_wide` |
| Exact `k`-domination parity (`w=3.0`) | `PASS` | GW1 `1.76e-12`, GW8 BB `7.96e-13`, GW10 `6.25e-13`, GW12 FH `2.39e-12` (`<= 1e-5`) | `pruning_parity.csv` |
| Certified optimality | `PASS` | `456/456` solves `OPTIMAL` (`gap <= 1e-8`, `threads=1`, `600s` cap) | `start_risk_grid_summary.csv` |

## Findings

All values read directly from [start_risk_grid_summary.csv](start_risk_grid_summary.csv):

| `starter_dnp_penalty` | `2025-26` Net ($\Delta$) | `2024-25` Net ($\Delta$) | Combined Net ($\Delta$) | `min_gw_score` | `p10_gw_score` | `zero_min_starters` | `zero_min_out` / `gk` | `autosub_unfilled_0pt` | `total_hits` | Wall (s) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `0.0` (`f3_dnp_0p0`) | `2,260` (`0`) | `2,245` (`0`) | `4,505` (`0`) | `25` | `37.0` | `35` | `33` / `2` | `2` | `13` | `2,894.36` |
| `1.0` (`f3_dnp_1p0`) | `2,207` (`-53`) | `2,295` (`+50`) | `4,502` (`-3`) | `22` | `36.5` | `32` | `30` / `2` | `2` | `15` | `2,785.65` |
| **`2.0` (`f3_dnp_2p0`)** | **`2,296` (`+36`)** | **`2,255` (`+10`)** | **`4,551` (`+46`)** | **`32`** | **`41.5`** | **`25`** | **`23` / `2`** | **`0`** | `14` | `2,551.03` |
| `3.0` (`f3_dnp_3p0`) | `2,246` (`-14`) | `2,191` (`-54`) | `4,437` (`-68`) | `23` | `38.0` | `24` | `22` / `2` | `1` | `13` | `2,202.85` |
| `4.0` (`f3_dnp_4p0`) | `2,230` (`-30`) | `2,190` (`-55`) | `4,420` (`-85`) | `28` | `37.5` | `26` | `24` / `2` | `0` | `14` | `2,488.71` |
| `6.0` (`f3_dnp_6p0`) | `2,284` (`+24`) | `2,138` (`-107`) | `4,422` (`-83`) | `28` | `37.5` | `34` | `31` / `3` | `4` | `17` | `3,279.74` |

**Key observations:**
- **Clear inverted-U response peaking at `starter_dnp_penalty = 2.0`:** Moderate DNP penalty (`2.0`) avoids marginal high-DNP starters and rotates into reliable minutes-earners, cutting `zero_min_starters` from `35 -> 25` (`-28.6%`), eliminating `autosub_unfilled_0pt` (`2 -> 0`), raising `min_gw_score` (`25 -> 32`) and `p10_gw_score` (`37.0 -> 41.5`), and gaining `+46` net pts combined (`+36` `2025-26`, `+10` `2024-25`).
- **Over-penalization at `>= 3.0`:** Weights `3.0`, `4.0`, and `6.0` lose `-68` to `-85` combined net pts as excessive DNP aversion forces premature transfers away from high-ceiling starters (and `6.0` triggers `17` hits and `4` unfilled 0-pt autosubs in `2024-25`).
- **Under-penalization at `1.0`:** Weight `1.0` is effectively neutral-negative combined (`-3`) with season divergence (`-53` `S-1`, `+50` `S-2`) and a lower floor (`min_gw_score = 22`).

## Decision

**Verdict**: Under the locked Track 2.3 adoption bar (`#484`):
1. Strictly beats `0.0` combined: **`2.0`** (`4,551 > 4,505`, `+46`). No other non-zero weight beats `4,505`.
2. Individual season floor `>= -2` (preferring `>= 0`): **`2.0`** scores **`+36` (`2025-26`)** and **`+10` (`2024-25`)** — both strictly positive.
3. Maintains/improves `min_gw_score` and `zero_min_starters`: **`2.0`** lifts `min_gw_score` (`25 -> 32`) and cuts `zero_min_starters` (`35 -> 25`) — plus `p10_gw_score` (`37.0 -> 41.5`) and `autosub_unfilled_0pt` (`2 -> 0`).

**Action**: Adopt `starter_dnp_penalty = 2.0` into live `DEFAULT_STRATEGIC_OPTIONS` in [ADR 0081](../../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md) (Track 2.3, `#484`). Keep `DEFAULT_STARTER_DNP_PENALTY = 0.0` neutral inside `solver/xmins_risk.py` and keep frozen promotion replay untouched.

## Risks and unknowns

- Evaluated on `early_wildcard` calendar only; sensitivity across `mid_wildcard` / `late_wildcard` calendars is unmeasured.
- Additive penalty relies on calibrated `{w}_p_dnp` (falling back to `1 - xMins/90` when absent); Layer 1 `p_dnp` calibration changes in future Champions should re-check `starter_dnp_penalty`.
- `2026-27` (`S`) live outcomes were never accessed.

## Refresh checklist

- [x] `Updated` uses ISO 8601 timestamp with timezone.
- [x] `Data stamp` identifies current evidence cutoff (`2025-26` & `2024-25` only; `2026-27` sealed).
- [x] `Season` and scope remain accurate.
- [x] Companion CSV citations match exact verified outputs.
- [x] Agent Prompt remains runnable and points to stable slug.
- [x] Scratch files removed from `.tmp/agent/` before PR creation.
