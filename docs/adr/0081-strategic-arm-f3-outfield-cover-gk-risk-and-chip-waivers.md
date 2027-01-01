# ADR 0081: Live Strategic Arm F3 Defaults (Outfield Cover, GK Starter Risk, Hit Limit 2 & Chip Waivers)

**Status:** Accepted (`2026-12-13`, operator decision via [Issue #345](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/345); research note [`strategic-constraints-calibration.md`](../research/strategic-constraints-calibration/strategic-constraints-calibration.md))  
**Amends:** Live Strategic arm defaults in [ADR 0061](0061-strategic-variance-scenario-and-unconstrained-rename.md), [ADR 0065](0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md), and [ADR 0074](0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md) §1 (`solver/scenarios.py`, `solver/solver.py`, `solver/transfer_plan.py`, `commands/solve.py`, `dashboard/planner.py`, `dashboard/streamlit_planner.py`).  
**FT amendment (2026-12-15):** [ADR 0065](0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md) supersedes FT freeze for future solves including promotion. Historical decisions below.

**Preserves:** Frozen promotion replay policy (`backtesting/native_transfer_solver.py`, `backtesting/rolling_replay.py::get_strategic_replay_options()`, `solver/xmins_risk.py` constants/signatures, `EVALUATOR_REVISION_PATHS`), sealed `2026-27` (`S`), `DEFAULT_LIVE_FT_OPTIONS` (`solver/live_ft_policy.py`), Unconstrained (`weekly_hit_limit=1`), and No Hit (`weekly_hit_limit=0`).

---

## Context

`B0_current` (`starter_xmins_penalty=10.0`, `bench_cover_min=12` all-15, `weekly_hit_limit=1`, outfield-only starter risk, uniform chip rules) exhibited four structural defects across `76` rolling GWs (`2025-26` + `2024-25`, `4,421` net pts, [`stage0_baseline_audit.csv`](../research/strategic-constraints-calibration/stage0_baseline_audit.csv)):
1. **GKP bench-cover loophole (`10` GWs) & missing positional `min+1` cover (`17` GWs; `#345`):** Counting two `65m+` GKPs toward `12/15` satisfied cover with only `10` playing outfielders or skewed `5-5-0` positional balance, while leaving positional minimums unbacked against injury.
2. **Over-penalized outfield starters (`10.0` pts) & blind `0m` GKP starts (`2` zero-min GKs):** Penalized `50m–64m` outfield rotations excessively yet ignored `0m` / doubtful starting GKPs and left Bench Boost GKPs unguarded.
3. **Rigid chip handling (`BB` / `FH`):** Enforced full normal bench cover when BB has zero auto-subs and penalized 3-defender FH stacks or full `min+1` cover on 1-GW FH teams.
4. **Hard `weekly_hit_limit=1` cap:** Prevented `2`-hit restructuring when even `-5.8 xP` horizon hurdle clearly justified two moves.

Two-season paired and rolling evaluation ([`stage2_rolling_finalists.csv`](../research/strategic-constraints-calibration/stage2_rolling_finalists.csv)) showed **`F3_F2_plus_gk_risk`** gained **`+88`** combined net pts (`4,509` vs `4,421`: `+9` in `2025-26`, `+79` in `2024-25`), lifted `min_gw_score` (`23 -> 32`), and achieved **`0` zero-min GKs** (`15/15` playing in `2025-26 GW30 BB`).

---

## Decision

Adopt **`F3_F2_plus_gk_risk`** as live `ARM_STRATEGIC` default (`DEFAULT_STRATEGIC_OPTIONS` & `STRATEGIC_WEEKLY_HIT_LIMIT = 2`):

1. **Outfield Unified Cover (`bench_cover_mode="outfield_unified"`, `bench_cover_min=11`, `bench_cover_penalty=1.5`):**
   - Strictly exclude GKPs (`element_type == 1`), preserving `1` nailed GKP + `1` £4.0m non-playing GKP at **`0.0`** penalty.
   - Enforce unified linear slack $bc_{s,w} \ge 0$ (`-1.5` pt/unit) over outfield `[35m, 65m]` cover $c_p$:
     $$bc_{s,w} \ge 11(1 - \text{skip}_w) - \sum_{p \in \text{out}} c_{p,w}\,\text{act}_{p,w}, \qquad bc_{s,w} \ge s_{D,w} + s_{M,w} + s_{F,w}$$
     $$s_{D,w} \ge 4(1 - \text{skip}_w) - \sum_{p \in D} c_{p,w}\,\text{act}_{p,w}, \quad s_{M,w} \ge 3(1 - \text{skip}_w) - \sum_{p \in M} c_{p,w}\,\text{act}_{p,w}, \quad s_{F,w} \ge 2(1 - \text{skip}_w) - \sum_{p \in F} c_{p,w}\,\text{act}_{p,w}$$
2. **Softer Starter Risk + Started-GK Guard (`starter_xmins_penalty=4.0`, `include_gk_starter_risk=True`):**
   - Apply `[35m, 65m]` linear ramp penalty (`4.0` max pts/starter) to `lineup[p, w]` for **all** starters including GKP (both scoring GKPs on BB weeks; `0.0` penalty for unused bench £4.0m GKP on normal weeks).
3. **Hit Limit (`STRATEGIC_WEEKLY_HIT_LIMIT = 2`, `hit_friction = 1.8`):**
   - Raise Strategic arm `weekly_hit_limit` `1 -> 2` while retaining horizon-scaled `hit_friction = 1.8`; keep Unconstrained (`1`) and No Hit (`0`) unchanged.
4. **Injured-GK Transfer Friction Waiver (`gk_transfer_friction=1.5`, `gk_waive_if_injured=True`):**
   - Waive GK transfer friction on `next_gw` when max projected `xMins` among owned GKPs in `initial_squad` is `< starter_xmins_floor` (`65.0`), in addition to WC/FH waivers.
5. **Linear Chip-Aware Waivers (for both fixed chips and variable `enabled_chip_windows`):**
   - **Bench Boost (`bb_waive_bench_cover=True`):** Waive bench cover (`skip = use_bb[w]`), while **retaining `starter_xmins_penalty=4.0`** on all 15 scoring BB spots.
   - **Free Hit (`fh_bench_cover_mode="light_outfield"`, `fh_bench_cover_penalty=0.5`, `fh_waive_def_stack=True`):** Replace full unified cover on FH with soft `outfield >= 11` slack at `0.5` pt/unit (no positional `min+1` slack) and relax `def_stack_cap` (`2`) up to club squad cap on `use_fh[w] = 1`.
6. **Exact `k`-Domination Pruning & Audit:** Update `_exact_k_domination_prune` to include GKP `floor_pen_vec` when `include_gk_starter_risk=True` and zero out GKP `bcover_vec` when `bench_cover_mode != "legacy_15"` (`0.0` optimality loss across normal, BB, and FH weeks).

**Considered & Rejected:** `F2_hit0p8` (`hit_friction=0.8`: `-28` over-hit loss in `2025-26`, `4,490` total); waiving BB starter risk (`K1`/`K2`: `-5` to `-7` pts in `2024-25 GW31 BB`); additive positional cover (`C6`: double-counted gaps, `-12` 1-GW / `-0.55` 6-GW); captain 2x starter risk (`S6`: `-16` 1-GW).

---

## Consequences

- `compute_scenarios_digest` automatically invalidates cached pre-ADR-0081 scenarios (`strategic_weekly_hit_limit` + `DEFAULT_STRATEGIC_OPTIONS`).
- Persisted pre-ADR-0081 Streamlit `Planner` states lacking F3 keys automatically upgrade legacy defaults (`starter_xmins_penalty 10.0 -> 4.0`, `bench_cover_min 12 -> 11`) while preserving custom overrides, and `source_digest` / `strategic_digest` invalidate pre-F3 cached plans.
- `dashboard/planner.py::Planner.weeks()` permits up to `2` paid hits cleanly on `scenario == "strategic"`.
- Frozen `S-1`/`S-2` candidate qualification (`replay_solver_identity`, `backtesting/native_transfer_solver.py`, `get_strategic_replay_options()`) stays untouched.

---

## Amendment: Additive Starter DNP Risk Default (`starter_dnp_penalty = 2.0`, 2027-01-01, `#482`–`#484`)

Adopted `starter_dnp_penalty = 2.0` additively on top of F3 starter risk in live `DEFAULT_STRATEGIC_OPTIONS` (`solver/scenarios.py`, `solver/solver.py`, `commands/solve.py`), using existing `{w}_p_dnp` via `_gameweek_dnp_probabilities()` (with `appearance_probability` fallback when absent) and new neutral helper `starter_dnp_risk_penalty()` (`DEFAULT_STARTER_DNP_PENALTY = 0.0`) in `solver/xmins_risk.py`. Applies to the same starter set as F3 (`include_gk_starter_risk=True`, incl. all 15 Bench Boost spots).

- **Evidence (`456/456` certified `OPTIMAL`, `gap=0.0`, `threads=1`, `600s` cap; [`start_risk_grid_summary.csv`](../research/strategic-start-risk-calibration/start_risk_grid_summary.csv)):** Across predeclared grid `[0.0, 1.0, 2.0, 3.0, 4.0, 6.0]` on `S-1` (`2025-26`) + `S-2` (`2024-25`) `early_wildcard`, **`2.0`** was the sole non-zero weight clearing every locked adoption-bar condition: combined **`4,551` (`+46` vs F3 `4,505`: `+36` `2025-26` `2,296 vs 2,260`, `+10` `2024-25` `2,255 vs 2,245`)**, `min_gw_score` **`25 -> 32`**, `p10_gw_score` **`37.0 -> 41.5`**, `zero_min_starters` **`35 -> 25`**, `autosub_unfilled_0pt` **`2 -> 0`**, `total_hits` `13 -> 14`.
- **Rejected weights:** `1.0` (`4,502`, `-3`, `min=22`), `3.0` (`4,437`, `-68`, `min=23`), `4.0` (`4,420`, `-85`), `6.0` (`4,422`, `-83`, `17` hits, `4` unfilled 0-pt autosubs).
- **Pruning & cache:** `_exact_k_domination_prune` dominates strictly on combined starter risk coefficients (`<= 2.39e-12` parity across normal/BB/FH in [`pruning_parity.csv`](../research/strategic-start-risk-calibration/pruning_parity.csv)). `compute_scenarios_digest` automatically invalidates pre-amendment cached scenarios.
- **Firewalls preserved:** `backtesting/native_transfer_solver.py`, `get_strategic_replay_options()`, `EVALUATOR_REVISION_PATHS`, `projections/exporter.py`, `models/`, `features/`, and existing `solver/xmins_risk.py` constants/signatures remain untouched. No `ADR 0074 §1` `replay_solver_identity` rotation executed here.
