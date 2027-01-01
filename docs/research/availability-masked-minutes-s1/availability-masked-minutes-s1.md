# Availability-Masked Minutes & Post-Return Recovery Screen (S-1)

**Updated**: 2027-01-01T07:52:00+07:00  
**Data stamp**: 2025-26 GW1–38 (`S-1` Development, seed `2024-25`, empirical mirror bootstraps `gw01..38.json.xz`)  
**Season**: `2025-26` (`S-1` Dev); `2024-25` (`S-2`) unspent; `2026-27` (`S`) sealed  
**Status**: Closed (`inconclusive`; Phases 1–4 complete across Layer 2, `l1_healthy_frac`, and full-row `l1_unavail_lags_fullrow`; `0` `S-2` looks; `replay_solver_identity` rotation not warranted)  
**Purpose**: Evaluate whether excluding `Unavailable GW` rows from historical `Participation State` denominators (`m1_*`), gating post-return recovery on `starts_since_return >= 1` (`m2_*`), relaxing the brittle `K=3` consecutive `Trailing Start Window` (`m3_*`), or feeding causal `Unavailable GW` covariates into mass-preserving Layer 1 `learned_start` (`l1_*`) improve returning-starter xMins and `ADR 0074` decision value.  
**Scope**: Included: `EVAL-CANON.md` Gates 1–5 audit, 10 Phase 1 Layer 2 / pure-history TSW prototype arms, 4 Phase 2 (Step A) Layer 1 mass-preserving availability-covariate arms vs serving Champion (`glm_def_l10_sup_k8` + `SP_Soft_Shield_M1`), `Returning-Starter Cohort` diagnostic, certified `S-1` `1-GW` Common-State Paired MILP + `15/15` tiered projection guards on `l1_healthy_frac` ([ADR 0085](../../adr/0085-layer1-causal-availability-learned-start.md)), and Phase 4 (`#485`) full-row `l1_unavail_lags_fullrow` (+ `l1_unavail_lags_fullrow_u0` diagnostic) across Stage 1, `15/15` guards, and 3 certified `S-1` paired MILP regimes. Excluded: `S-1 K=3` and `S-2` (`2024-25`) filter looks, `2026-27` reads, and `models/`/`features/` edits.  
**Related**: [ADR 0085](../../adr/0085-layer1-causal-availability-learned-start.md) · [ADR 0073](../../adr/0073-internal-minutes-baseline-v2-and-causal-availability-history.md) · [ADR 0074](../../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md) · [ADR 0076](../../adr/0076-s2-two-path-non-inferiority-and-forecast-fidelity-gate.md) · [Scoring & Minutes Glossary](../../glossary/scoring-and-minutes.md) · [Broad Pool Shield Continuity](../internal-minutes-baseline/continuity.md) · [Candidate Ledger](../candidate-ledger/candidate_ledger.csv)  
**Artifact**: [Gates 1–5 Summary](gates_1_5_summary.json) · [Gates 1–5 Audit](gates_1_5_audit.csv) · [Phase 1 Stage 1](s1_stage1_summary.csv) `stage1_pass` · [Phase 1 Cohort](s1_returning_cohort.csv) · [Phase 2 L1 Stage 1](l1_avail_stage1_summary.csv) `stage1_pass` · [Phase 2 L1 Cohort](l1_avail_returning_cohort.csv) · [Learned Coeffs](l1_avail_coeffs.json) · [S-1 Projection Guards](s1_projection_guards.csv) `status` / `estimate` · [S-1 Guard Margins](s1_guard_margins.json) · [S-1 Paired Summary](s1_paired_summary.json) `paired_delta_blend50` / `s1_dev_gate` · [S-1 Paired Deadlines](s1_paired_deadlines.csv) · [Phase 4 Full-Row Stage 1](l1_fullrow_stage1_summary.csv) `stage1_pass` · [Phase 4 Cohort](l1_fullrow_returning_cohort.csv) · [Phase 4 Coeffs](l1_fullrow_coeffs.json) · [Phase 4 Guards](l1_fullrow_projection_guards.csv) · [Phase 4 Paired Comparison](l1_fullrow_paired_comparison.csv) `paired_delta_blend50` · [Phase 4 Deadlines](l1_fullrow_paired_deadlines.csv) · [Stage 1 Runner](stage1_runner.py) · [L1 Runner](l1_avail_runner.py) · [Stage 2 Runner](stage2_qual_runner.py) · [Full-Row Runner](l1_unavail_fullrow_runner.py)

## Sources

- **Repository data**: `data/archive/2025-26/processed/` (`S-1` outcomes), `data/archive/2024-25/processed/` (`Prior-Season Seed`), `data/reports/empirical_mirrors/2025-26/bootstraps/gw01..38.json.xz` (pre-deadline `Causal Availability History`), and pinned `S-1` fixture captures staged via `historical_replay_inputs.stage_s1_inputs` — accessed 2026-12-26.
- **Baseline reference**: [continuity_stage1.csv](../internal-minutes-baseline/continuity_stage1.csv) `shield` row (`glm_def_l10_sup_k8` + `SP_Soft_Shield_M1`).
- **Governance**: [Eval Canon](../EVAL-CANON.md), [ADR 0073](../../adr/0073-internal-minutes-baseline-v2-and-causal-availability-history.md), [ADR 0074](../../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md).

**Source boundary**: All outcomes derive from deterministic local `S-1` (`2025-26`) archive/mirror replay. Zero `S-2` (`2024-25`) looks spent; `2026-27` (`S`) remained strictly sealed.

## Agent Prompt

```text
Full redo docs/research/availability-masked-minutes-s1/availability-masked-minutes-s1.md

1. Confirm clean scratch paths (.tmp/agent/avail-masked-minutes-s1/ and .tmp/agent/l1-avail-minutes-s1/ absent).
2. Phase 1: uv run python docs/research/availability-masked-minutes-s1/stage1_runner.py
3. Phase 2 (Step A): uv run python docs/research/availability-masked-minutes-s1/l1_avail_runner.py
4. Phase 4 (#485): uv run python docs/research/availability-masked-minutes-s1/l1_unavail_fullrow_runner.py --phase all --eval-weight 2.0
5. Verify gates_1_5_summary.json (Gates 1-5 PASS; Gate 4 abs_diffs == 0.0), s1_stage1_summary.csv, l1_avail_stage1_summary.csv, l1_fullrow_stage1_summary.csv (stage1_pass, t0_active_mae, t05_active_mae, t0_brier, t0_false_start_pct, t05_false_start_pct, points_mse_delta), l1_fullrow_returning_cohort.csv, l1_fullrow_coeffs.json, l1_fullrow_projection_guards.csv, and l1_fullrow_paired_comparison.csv (paired_delta_blend50).
6. Delete .tmp/agent/avail-masked-minutes-s1/, .tmp/agent/l1-avail-minutes-s1/, and .tmp/agent/l1-fullrow-minutes-s1/ before finishing.
```

## Method

**Method type**: Empirical backtest (`EVAL-CANON.md` Gates 1–6) under `ADR 0074` Stage 1 guards + dedicated `Returning-Starter Cohort` diagnostic.

**Inputs**:
- Serving Champion `glm_def_l10_sup_k8` + `SP_Soft_Shield_M1` (`shield` reference).
- Host compute scaling ([compute-scaling.md](../../agents/compute-scaling.md)): 4 physical cores, 16 GiB RAM → `serial-safe` (`max_concurrent_runs = 1`, `max_workers = 4` inside single run; 0 MB swap).
- Canonical `Unavailable GW` definition ([scoring-and-minutes.md](../../glossary/scoring-and-minutes.md)): completed `Club Fixture` where causal `< target_gw` `Causal Availability History` recorded `status in {'i', 's', 'u', 'n'}` or `chance_of_playing_next_round <= 25` (sensitivity arm `m1_avail_le50` tests `<= 50`).

**Procedure**:
1. Run Gates 1–5 audit (`gates_1_5_audit.csv`, `gates_1_5_summary.json`) asserting file completeness, strict `< gw` causality on both match history and availability, `0.00e+00` GW10 `Trailing Start Window` reconstruction parity, and exact Gate 4 `shield` parity against `continuity_stage1.csv`.
2. Screen 10 prototype arms strictly outside `models/` and `features/`:
   - **Mechanism 1 (Layer 2 availability-masked `Participation State`):** `m1_avail_le25` (`<= 25`), `m1_avail_le50` (`<= 50` sensitivity), `m1_avail_no_ramp` (`<= 25`, also excluding post-injury ramp cameos once `starts_since_return >= 1`). Sparse upward override only on cleared outfielders (`status == 'a'`, `chance >= 100`/NaN) outside hard/soft Shield keys.
   - **Mechanism 2 (Layer 2 post-return confirmation gate, `starts_since_return >= 1`):** `m2_ret_conf_1s` (`min(89, fit_mins * min(0.85, healthy_start_rate))`), `m2_ret_conf_no_ramp` (also excluding pre-first-start ramp cameos from healthy denominator).
   - **Mechanism 3 (Layer 1 pure-history `Trailing Start Window`, zero availability reads):** `m3_tsw_2of3` (`>= 2` starts in last 3 rows → `w=0.55`, `3/3` → `w=0.90`), `m3_tsw_grad` (consecutive streak `1→w=0.25`, `2→w=0.60`, `3+→w=0.90`). Recomputes Layer 1 `native_mins_map` before rebuilding `SP_Soft_Shield_M1`.
   - **Combined Layer 1 + Layer 2:** `comb_m2_m3_2of3`, `comb_m2noramp_m3_2of3`, `comb_m2noramp_m3_grad`.
3. Score every arm with `track_a_v2_runner.evaluate_stage1`, `compute_stage1_points_mse_guard`, `evaluate_layer2_stage1`, and the causal `Returning-Starter Cohort` slice (`status == 'a'`, `chance >= 100`/NaN, `>= 1` prior `< gw` `Unavailable GW` `<= 25`, and `>= 1` current-season start or `2024-25` seed start rate `>= 0.50` with `>= 5` seed starts).

### Metric Definitions & Direction

| Metric | Symbol / Column | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Active xMins MAE (`t=0` / `t=0..5`)** | `t0_active_mae` / `t05_active_mae` | Mean $\|\hat{m} - m\|$ where $\hat{m} > 0$ or $m > 0$ | Lower $\downarrow$ | `< 17.0511` / `< 20.4913` | Immediate and 6-GW horizon minutes error |
| **Multiclass Brier (`t=0` / `t=0..5`)** | `t0_brier` / `t05_brier` | Mean summed squared error across `{dnp, start, sub_in}` | Lower $\downarrow$ | `<= 0.23410` (`t=0`) | Participation-state probability calibration |
| **False-Start Rate (`t=0` / `t=0..5`)** | `t0_false_start_pct` / `t05_false_start_pct` | $100 \cdot P(\text{not started} \mid \hat{p}_{\text{start}} \ge 0.5)$ | Lower $\downarrow$ | `<= +0.25 pp` vs `15.990%` (`t=0`); `<= 27.100%` (`t=0..5`) | `ADR 0074` Stage 1 false-start guard |
| **Clustered `t=0` Points MSE Delta** | `points_mse_delta` / `points_mse_ci_upper` | Candidate minus `shield` squared `xP` error (`t=0`, active clubs) | Lower $\downarrow$ | `PASS` (non-inferiority) | `ADR 0074 §3` `t=0` points MSE guard |
| **Returning-Cohort Signed Bias** | `signed_bias` (`s1_returning_cohort.csv`) | Mean $(\hat{m} - m)$ on active cohort rows | Near `0` | Closer to `0` than `-8.3757` (`t=0`) | Measures under-projection of returning starters |
| **Returning-Cohort Missed-Starter Rate** | `missed_starter_pct` | $100 \cdot P(\hat{p}_{\text{start}} < 0.5 \mid \text{started})$ on cohort | Lower $\downarrow$ | `< 24.962%` (`t=0`) | Share of actual returning starts missed |

**Validation boundary**: `S-1` Stage 1 evidence only. Because 0/10 arms cleared the `ADR 0074` Stage 1 false-start guard, no certified MILP replay or `S-2` filter look was executed.

## Data Feasibility Gates (`EVAL-CANON.md`)

| Gate | Status | Inputs & Reproduction | Measured Result & Threshold | Evidence |
|---|---|---|---|---|
| 1. Data availability | `PASS` | 38 staged `S-1` origins, `2025-26` & `2024-25` processed archives, 38 `gw01..38.json.xz` mirrors | `38/38` origins & `38/38` bootstrap files present | `gates_1_5_summary.json` |
| 2. Data quality | `PASS` | `stage1_runner.py` per-GW audit | `37` GWs with prior `< gw` availability; `8,989` (`<=25`) / `9,188` (`<=50`) cumulative unavailable keys by GW38; GW10 TSW default parity `max_diff = 0.0` | `gates_1_5_audit.csv` |
| 3. Historical causality | `PASS` | Strict `< gw` assertions per origin | `all_history_lt_gw = true`, `all_avail_lt_gw = true` | `gates_1_5_summary.json` |
| 4. Baseline replay | `PASS` | `shield` vs [continuity_stage1.csv](../internal-minutes-baseline/continuity_stage1.csv) | Exact `0.0` abs diff across `t0_active_mae=17.0511`, `t05_active_mae=20.4913`, `t0_false_start_pct=15.990`, `t0_brier=0.23410`, `t0_xp_rmse=1.9261` | `gates_1_5_summary.json` |
| 5. Experimental feasibility | `PASS` | `Returning-Starter Cohort` counts (`min >= 200` `t=0` active rows, `>= 20` GWs) | `4,446` `t=0` active cohort rows (`264` players, `37` GWs); `23,342` `t=0..5` active cohort rows | `gates_1_5_summary.json` |
| 6. Prototype | `PASS` | 10 non-inert arms (`1,265`–`15,975` `t=0` xMins changed) | All 10 arms showed strong signal above tolerance; **0/10** cleared `ADR 0074` Stage 1 false-start guard | `s1_stage1_summary.csv` |

## Findings

### Evidence

1. **Strong true signal in availability-masked estimation (`s1_stage1_summary.csv`, `s1_returning_cohort.csv`):**
   - `shield` severely under-projects the `Returning-Starter Cohort`: `t0` `signed_bias = -8.3757`, `missed_starter_pct = 24.962%`, `brier = 0.48662`, `active_mae = 24.2805`.
   - `m1_avail_le25` virtually eliminated cohort under-projection (`signed_bias`: `-8.3757 → +0.8243`), cut cohort `missed_starter_pct` (`24.962% → 14.247%`), slashed cohort `t0` `brier` (`0.48662 → 0.45208`), **dropped global `t0_brier` (`0.23410 → 0.22918`)**, and **dropped global `t0` `points_mse_delta = -0.059077` (95% CI upper `-0.040145`, `t0_xp_rmse 1.9261 → 1.9102`)**.
   - `m1_avail_le50` and `m1_avail_no_ramp` showed slightly worse MAE/Brier/false starts than canonical `m1_avail_le25`, supporting `<= 25` as the cleaner `Unavailable GW` boundary.
2. **Post-return confirmation (`m2_*`) and graduated TSW (`m3_tsw_grad`) cut MAE further:**
   - `m2_ret_conf_1s` cut global `t0_active_mae` (`17.0511 → 16.9715`), `t05_active_mae` (`20.4913 → 20.3991`), `points_mse_delta = -0.013591`, and cohort `t0_active_mae` (`24.2805 → 23.9307`, bias `-4.6730`).
   - Pure-history `m3_tsw_grad` (zero availability reads) delivered the largest standalone MAE drop: global `t0_active_mae` `17.0511 → 16.7106` (`-0.3405m`), `t05_active_mae` `20.3647`, `t0_brier` `0.23299`, `points_mse_delta = -0.005653`, and cohort `t0_active_mae` `23.7140`.
   - Combined `comb_m2noramp_m3_grad` reached the lowest MAE across all arms: global `t0_active_mae = 16.6766` (`-0.3745m`), `t05_active_mae = 20.3063`, `t0_brier = 0.23287`, `points_mse_delta = -0.016914`, cohort `t0_active_mae = 23.5648` (cohort `t05` bias `-0.3051`).
3. **Why 0/10 arms passed `ADR 0074` Stage 1 — uniform false-start breach:**
   - Every arm **passed** `points_mse_guard = PASS` (9/10 with 95% CI upper strictly `< 0.0`) and **9/10 improved** both `t0` and `t05` active MAE (only `m3_tsw_2of3` regressed `t05_active_mae` to `20.5478`).
   - Every arm **failed `t05_false_start_pct_non_degraded`** (`27.499%–28.659%` vs `27.100%`), and 9/10 failed `t0_false_start_pct_bounded` (`16.321%–18.684%` vs `16.240%` cap; only `m3_tsw_2of3` cleared `t0` at `16.014%`).
   - **Signature mismatch (`Brier`/`points_mse` strongly better vs `false_start_pct` worse and `t0_xp_mae` slightly higher `0.9022 → 0.9143`):** Rule-based Layer 2 upward overrides do not re-calibrate start probabilities against the rest of the league or preserve GW starting mass — pushing marginal returning starters across the `0.50` start threshold raises false starts even though the underlying probability estimates are substantially better calibrated (`Brier -0.00492`, `points_mse -0.059077`).

### Alternatives

- **Amending `ADR 0073` to test causal `Unavailable GW` covariates inside Layer 1 `learned_start`:** Directly answers the Q1(C) trigger settled in design review. Feeding `healthy_club_frac` and splitting `s_lag` misses into `unavail_lag` vs `fit_dnp_lag` inside the **mass-preserving ridge-logistic `learned_start`** model lets the model *learn* the calibrated discount on returning players rather than forcing an uncalibrated Layer 2 upward override — capturing the `Brier` / `points_mse` gain without inflating league-wide `p_start >= 0.5` mass.

## Phase 2 / Step A — Layer 1 Mass-Preserving Availability Covariates (`l1_avail_runner.py`)

Per Q1(C) trigger, `_AvailLearnedStartGlmModel(GlmDefL10SupK8Model)` ran strictly inside [l1_avail_runner.py](l1_avail_runner.py) (`models/` and `features/` untouched; GW1–38 `mode="baseline"` parity `0.00e+00`, Gate 4 `shield` parity `PASS`). Two-pass rebuilds `SP_Soft_Shield_M1` from each arm's own native Layer 1 minutes.

| Arm | `t=0` MAE ↓ | `t=0..5` MAE ↓ | `t=0` Brier ↓ | `t=0` FS % ↓ | `t=0..5` FS % ↓ | `t=0` xP MAE ↓ | `points_mse` Δ ↓ | Cohort `t=0` MAE ↓ | Cohort `t=0` Bias | Cohort `t=0` Brier ↓ | `stage1_pass` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `shield` (ref) | `17.0511` | `20.4913` | `0.23410` | `15.990%` | `27.100%` | `0.9022` | — | `24.2805` | `-8.3757` | `0.48662` | REF |
| `l1_healthy_frac` | **`17.0159`** | **`20.4770`** | `0.23368` | `15.969%` | `27.061%` | `0.9010` | `-0.003778` | **`24.0289`** | **`-7.7143`** | `0.48205` | **`True`** |
| `l1_unavail_lags` | `17.8956` | `20.7993` | **`0.23168`** | **`15.839%`** | **`26.989%`** | **`0.8952`** | **`-0.026523`** | `24.8737` | `-8.1718` | **`0.46348`** | `False` (`t0`/`t05` MAE) |
| `l1_avail_mass_h` | `17.8956` | `20.9080` | `0.23168` | `15.839%` | `27.277%` | `0.8952` | `-0.026523` | `24.8737` | `-8.1718` | `0.46348` | `False` (`t0`/`t05` MAE, `t05` FS) |
| `l1_avail_hdecay85` | `17.8956` | `20.9196` | `0.23168` | `15.839%` | `27.280%` | `0.8952` | `-0.026523` | `24.8737` | `-8.1718` | `0.46348` | `False` (`t0`/`t05` MAE, `t05` FS) |

**Key findings from `l1_avail_coeffs.json`:**
- **`l1_healthy_frac` (single-feature swap `club_frac → healthy_club_frac`) cleared every `ADR 0074` Stage 1 guard simultaneously** — improving `t0_active_mae`, `t05_active_mae`, `t0_brier`, `t05_brier`, `t0_false_start_pct`, `t05_false_start_pct`, `t0_xp_mae`, `t0_xp_rmse`, `points_mse_delta` (CI upper `-0.001567`), and all returning-cohort metrics (`missed_starter_pct 24.962% → 23.694%`). Learned coefficient: `+0.530` (GW20), `+0.644` (GW38).
- **`l1_unavail_lags` confirmed learned availability physics** (`unavail_last3 = +0.142/+0.168`, `healthy_club_frac = +0.624/+0.699`, `since_healthy_start = -0.265/-0.384` displacing raw `since_start = -0.705 → -0.264/-0.133`) and delivered much larger gains on **`t0_false_start_pct` (`15.839%`), `t05_false_start_pct` (`26.989%`), `t0_brier` (`0.23168`), `t0_xp_mae` (`0.8952`), and `points_mse_delta` (`-0.026523`, CI upper `-0.015840`)**. However, filtering unavailable rows out of logistic training shifted `intercept` from `-1.606 → -0.606` (GW20), lifting low-minute players and compressing starters under `preserve_mass`, which raised `t0_active_mae` (`17.0511 → 17.8956`).

## Phase 3 — Certified `S-1` `1-GW` Common-State Paired MILP & `15/15` Guards (`l1_healthy_frac`)

Following [ADR 0085](../../adr/0085-layer1-causal-availability-learned-start.md), `l1_healthy_frac` advanced to certified `S-1` qualification (`600s` cap, `target_gap = 0.0`, `threads = 1`, `workers = 4`; `38/38 OPTIMAL` both arms, `gap <= 1e-8`, matching `pre_state_hash` per GW) via [stage2_qual_runner.py](stage2_qual_runner.py) `--phase s1`.

- **Tiered Projection Guards ([s1_projection_guards.csv](s1_projection_guards.csv)):** **`15/15 PASS`** (`blocking = []`). Notable 6-lead (`0..5`) improvements: `points_mse = -0.001916` (95% CI `[-0.003066, -0.000765]`), `minutes_mae = -0.009491` (`[-0.012938, -0.006044]`), `minutes_points_mse = -0.000473` (`[-0.000629, -0.000317]`), `bonus_points_mse = -0.000062` (`[-0.000100, -0.000024]`).
- **Certified `S-1` `1-GW` Common-State Paired Decision Value ([s1_paired_summary.json](s1_paired_summary.json), [s1_paired_deadlines.csv](s1_paired_deadlines.csv)):**
  - `paired_delta_blend50`: **`-12.225`** (`t = -0.815`, `p_sup = 0.7883`, `p_harm = 0.2117`)
  - `paired_delta_realized`: **`-19.000`** (`t = -1.351`, `p_sup = 0.9066`, `p_harm = 0.0934`)
  - `paired_delta_process`: **`-5.450`**
  - `paired_hgw_decayed_blend50`: **`-2.750`** (`realized = -5.605`)
  - Agreement: `9` nonzero GWs, `0` captain diffs, `78.95%` transfer agreement, `10.579` mean XI overlap.
  - Nonzero GWs (`delta_blend50`): positive on `GW5 (+0.015)`, `GW22 (+2.745)`, `GW24 (+4.945)`, `GW29 (+0.190)`; negative on `GW9 (-1.135)`, `GW27 (-4.355)`, `GW28 (-7.085)`, `GW34 (-1.250)`, `GW37 (-6.295)`.
  - **`s1_dev_gate.status = "reject"`** (fails `realized >= 0.0`, `blend50 >= +10.0`, and `p_sup <= 0.10`; harm floor `t < -1.50` **not** breached).

## Phase 4 — Full-Row (Unfiltered-Intercept) `l1_unavail_lags` & Start-Risk Solver Paired MILP Comparison (`#485`, 2027-01-01)

Following Map [#481](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/481) / Track 2.4 ([#485](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/485)), [l1_unavail_fullrow_runner.py](l1_unavail_fullrow_runner.py) retrained `l1_unavail_lags` **without filtering unavailable training rows** (`filter_unavail_train=False`, zero edits to `models/` or `features/`, GW10 baseline parity `0.00e+00`, `GATE4_PARITY_PASS`, `0` `S-2` looks, `2026-27` sealed). A secondary diagnostic arm (`l1_unavail_lags_fullrow_u0`) adds `is_unavail` so lagged availability weights are not confounded by ongoing multi-GW injuries.

### Stage 1 & Returning-Starter Cohort ([l1_fullrow_stage1_summary.csv](l1_fullrow_stage1_summary.csv), [l1_fullrow_returning_cohort.csv](l1_fullrow_returning_cohort.csv), [l1_fullrow_coeffs.json](l1_fullrow_coeffs.json))

| Arm | `t=0` MAE ↓ | `t=0..5` MAE ↓ | `t=0` Brier ↓ | `t=0` FS % ↓ | `t=0..5` FS % ↓ | `points_mse` Δ ↓ | Cohort `t=0` MAE ↓ | Cohort `t=0` Bias | Cohort `t=0` Brier ↓ | `stage1_pass` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `shield` (ref) | `17.0511` | `20.4913` | `0.23410` | `15.990%` | `27.100%` | — | `24.2805` | `-8.3757` | `0.48662` | REF |
| `l1_unavail_lags_fullrow` | `17.1434` | `20.5183` | `0.23272` | `16.458%` | `27.308%` | `-0.012976` | `24.1306` | `-6.8323` | `0.48083` | `False` (MAE + FS) |
| `l1_unavail_lags_fullrow_u0` | **`16.8642`** | **`20.4019`** | **`0.22742`** | `17.036%` | `27.490%` | **`-0.052493`** | **`23.0807`** | **`-4.2878`** | **`0.45292`** | `False` (FS only) |

- **Intercept repair verified (`l1_fullrow_coeffs.json`):** Restoring full training rows shifted `l1_unavail_lags_fullrow` intercept from filtered `-0.606` (GW20) / `-0.652` (GW38) back to **`-1.782679`** / **`-1.933454`**, recovering `0.7522m` of `t=0` active MAE (`17.8956 -> 17.1434`). However, omitting `is_unavail` caused `unavail_lag1` (`-0.692984` GW20 / `-0.902830` GW38) to absorb ongoing multi-GW injuries.
- **Diagnostic `l1_unavail_lags_fullrow_u0`:** Adding `is_unavail` (`-2.217021` GW20 / `-2.418695` GW38) lifted `unavail_last3` (`+0.267134` / `+0.322131`) and improved `t=0` MAE (`-0.1869m`), `t=0..5` MAE (`-0.0894m`), `t=0` Brier (`-0.00668`), `points_mse_delta` (`-0.052493`, CI upper `-0.042117`), and every returning-cohort metric, yet breached both false-start guards (`17.036%`, `27.490%`).
- **Tiered Projection Guards ([l1_fullrow_projection_guards.csv](l1_fullrow_projection_guards.csv)):** `l1_unavail_lags_fullrow` passed **`15/15 PASS`** (`points_mse = -0.004839`, CI `[-0.006606, -0.003072]`; `minutes_points_mse = -0.001207`; `bonus_points_mse = -0.000136`; `minutes_mae = +0.015045`).

### 3-Regime Certified `S-1` Paired MILP Comparison ([l1_fullrow_paired_comparison.csv](l1_fullrow_paired_comparison.csv), [l1_fullrow_paired_deadlines.csv](l1_fullrow_paired_deadlines.csv))

All 3 regimes solved `38/38 OPTIMAL` (`gap=0.0`, `threads=1`, `600s` cap) on identical `shared_chip_calendar` (`l1_unavail_lags_fullrow` vs `shield`, each model supplying its own `{w}_p_dnp`):

| `solver_regime` | `dnp_pen` | `xmins_pen` | `bench_cover` | `gk_risk` | `blend50` | `realized` | `process` | `hgw_decayed_blend50` | `hgw_decayed_realized` | `t_blend50` | `p_sup` / `p_harm` | `nz` | `tx_agree` | `xi_overlap` |
|---|---:|---:|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| `adr0074_frozen_dnp0` | `0.0` | `10.0` | `legacy_15` | `False` | `-1.315` | `-2.0` | `-0.63` | `-2.3786` | `-3.3879` | `-0.1487` | `0.5587` / `0.4413` | `11` | `0.7632` | `10.5263` |
| `live_f3_dnp0` | `0.0` | `4.0` | `outfield_unified` | `True` | `+1.960` | `+1.0` | `+2.92` | `+1.4387` | `+1.6145` | `+0.2199` | `0.4136` / `0.5864` | `9` | `0.7895` | `10.6316` |
| `live_f3_dnp_2p0` | `2.0` | `4.0` | `outfield_unified` | `True` | `-6.445` | `-3.0` | `-9.89` | `+1.1014` | `+4.7788` | `-1.2929` | `0.8980` / `0.1020` | `4` | `0.8684` | `10.7368` |

### `ADR 0074 §1` `replay_solver_identity` Rotation Recommendation

- **Verdict — Do NOT rotate `replay_solver_identity` now.** Both `l1_unavail_lags_fullrow` and `l1_unavail_lags_fullrow_u0` are recorded as **`inconclusive`** (no calibrated harm-floor breach `t < -1.50` / `p_harm < 0.05` on frozen `adr0074_frozen_dnp0`; `15/15` guards `PASS`). While moving from frozen `ADR 0074` (`-1.315`) to `live_f3_dnp0` nudged `l1_unavail_lags_fullrow` slightly positive (`+1.960`), adding the calibrated live start-risk term (`live_f3_dnp_2p0`, `starter_dnp_penalty=2.0`) flipped `1-GW` paired `blend50` negative (`-6.445`, `t=-1.2929`, `nz=4`; `hgw_decayed_realized=+4.7788`). Thus `starter_dnp_penalty=2.0` did **not** unlock `l1_unavail_lags_fullrow` in certified `S-1` paired MILP, so a separate `ADR 0074 §1` `replay_solver_identity` rotation is **not warranted** for Layer 1 availability unlock at this time.

## Decision

**Verdict**: **FAIL PATH — STOP.** Both `l1_healthy_frac` (Phase 3: Stage 1 + `15/15` guards `PASS`, `S-1` paired MILP `-12.225` `blend50`, `-19.0` `realized`, `p_sup = 0.7883`) and `l1_unavail_lags_fullrow` (Phase 4, `#485`: intercept restored, `15/15` guards `PASS`, Stage 1 `FAIL`, `S-1` paired MILP `-1.315` frozen / `+1.960` `live_f3_dnp0` / `-6.445` `live_f3_dnp_2p0`) failed to clear `S-1` qualification. Stopped immediately: zero `S-1 K=3`, zero `S-2` (`2024-25`) looks spent, `2026-27` strictly sealed, `models/`, `features/`, `config/model_selection.json`, and `SP_Soft_Shield_M1` unchanged, and `ADR 0074 §1` `replay_solver_identity` rotation not warranted. All arms recorded as **`inconclusive`** (no calibrated harm-floor breach `t < -1.50` or guard `FAIL`).

**Operational implication**: Across both Layer 2 (`m1_*`, `m2_*`, Track B Buckets A/B/D-lite) and Layer 1 (`l1_healthy_frac`), using FPL availability flags to lift returning starters improves population calibration (`Brier`, `points_mse`, `minutes_mae`) but repeatedly degrades Strategic MILP transfer decisions because it compresses the separation between proven consecutive starters and higher-variance returning players. Keep returning-starter / unflagged tactical overrides in **Layer 3a** (`Targeted Availability Override` / `xmins_override.csv` with `Availability Evidence Receipt`).

**Trigger / kill switch**:
- Revisit availability-masked Layer 1 modeling only with a materially different mechanism (e.g., richer injury-duration / press-conference covariates beyond Official FPL `status`/`chance`, or risk-aware decision objective) under a fresh `EVAL-CANON.md` protocol; do not spend `S-2` looks on `l1_healthy_frac`.

## Risks and unknowns

- `m1_avail_le25` raised `t0_xp_mae` (`0.9022 → 0.9143`) even while sharply reducing `t0_xp_rmse` (`1.9261 → 1.9102`) and `t0_brier` (`0.23410 → 0.22918`); the MILP solver impact of better-calibrated probabilities with slightly higher false starts remains untested (not run due to Stage 1 gate).
- `S-1` empirical mirrors exclude live press-conference timing and cannot separate unflagged tactical rests from unflagged minor illnesses (`status='a', chance=100, 0m`).
- Adding `Causal Availability History` to Layer 1 requires careful wiring into `S-1`/`S-2` replay caches and updating `ADR 0073` / `ADR 0069` pure-history boundaries before any production candidate work.

## Refresh checklist

- [x] `Updated` uses ISO 8601 timestamp with timezone.
- [x] `Data stamp` identifies current evidence cutoff.
- [x] `Season` and scope remain accurate.
- [x] Source dates and local data paths checked.
- [x] Unvalidated claims labeled.
- [x] Agent Prompt remains runnable and points to stable slug.
- [x] Scratch files removed from `.tmp/agent/`.
