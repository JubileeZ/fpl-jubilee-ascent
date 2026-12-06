# Layer 1 Champion Audit (2025-26 S-1) & Frozen Candidate Queue — Ticket #311

**Map / Ticket:** Wayfinder Map #310 / Ticket #311 (AFK trials for Layer 1 Champion)
**Champion Baseline (HEAD `e70a2b47ed806b22735a1b9651ca1f6ecf30297f`):** `bundle_292_minutes_goals` (`models/bundle_292_minutes_goals.py`, SHA-256 `2543223142eebc695176492d6e67cf2d63fd24f1afc6563ab8c244737ab27aa3`; `config/model_selection.json`, SHA-256 `76643e196d12aaf0b7730aceefcdbded58799607fa02f0750729560be6a98f6a`)
**Seasons:** Development (`S-1`): `2025-26` (seed `2024-25`) · Historical Filter (`S-2`): `2024-25` (seed `2023-24`) · Active Validation (`S`): `2026-27` (**STRICTLY SEALED**)

## Sources

- [Reproducibility replay script](replay_champion.py) — matched-fixture GW1–38 `2025-26` Champion forecast/oracle/actual replay generator.
- [Reproducibility audit summary script](summarize_champion.py) — 3-layer decomposition and metric aggregator.
- [Champion audit results JSON](champion_audit_results.json) — machine-checked GW1–38 matched audit output (`sha256: 53c8b3a476097cd458dfc2023b4051a26a3d523f5191fe0003c106acfe89fbbb`).
- [Candidate Ledger CSV](../candidate-ledger/candidate_ledger.csv) & [Ledger workflow](../candidate-ledger/candidate-ledger.md) — 147 historical rows (`dead`: 85, `inconclusive`: 29, `open`: 21, `shipped`: 10, `invalid`: 1, `historically_qualified`: 1).
- Champion & inherited pipeline code: [bundle_292_minutes_goals.py](../../../models/bundle_292_minutes_goals.py), [def_xg_shrink_challenger.py](../../../models/def_xg_shrink_challenger.py), [learned_start_challenger.py](../../../models/learned_start_challenger.py), [multi_feature_assist_challenger.py](../../../models/multi_feature_assist_challenger.py), [face_value_challenger.py](../../../models/face_value_challenger.py), [hold_chase_challenger.py](../../../models/hold_chase_challenger.py), [calibrated_matchup_hybrid.py](../../../models/calibrated_matchup_hybrid.py), [participation_state_hybrid.py](../../../models/participation_state_hybrid.py), [builder.py](../../../features/builder.py).
- [Frozen Candidate Queue CSV](idea_queue.csv) and dossiers in [`ideas/`](ideas/).

## Agent Prompt

Run Ticket #311 causal audit and ledger screen for `bundle_292_minutes_goals` on `2025-26` (`S-1`), freeze 3–5 non-dead Layer 1 candidate ideas (`<= 4` grid variants each, >= 2 orthogonal component groups, 0 `S-2` looks spent, verified via `ConfirmationRegistry().check_candidate_ledger_safety` and causal `FEATURES` manifests), and read `champion_audit_results.json` for exact figures.

## Method

1. Saved verbatim Issue #311 `replay_champion.py` and `summarize_champion.py`, generated GW1–38 `2025-26` forecast (`horizon=0..5`), oracle-state (`starts`, `minutes` fixed), and realized ledger parquets, and verified zero ledger mismatch (`ledger_mismatch=0`, `max_ledger_mismatch=0.0`).
2. Traced MRO and exact arithmetic of `Bundle292MinutesGoalsModel`:
   `Bundle292MinutesGoalsModel -> DefXgShrinkChallengerModel -> LearnedStartChallengerModel -> MultiFeatureAssistChallengerModel -> FaceValueChallengerModel -> HoldChaseChallengerModel -> CalibratedMatchupHybridModel -> ParticipationStateHybridModel -> MetricsComponentHybridModel -> BaseModel`.
3. Audited all 147 rows of `docs/research/candidate-ledger/candidate_ledger.csv` against `revisit_after > 2026-12-06` and `never`, and tested `ConfirmationRegistry().check_candidate_ledger_safety(...)` programmatically on all frozen ideas and grid variants.
4. Diagnosed empirical Layer 1 failure modes on `2025-26` matched fixtures (`h=0..5`) strictly without accessing `2026-27`, `models/`, `config/`, or `TERMINAL_PLAYER_COLUMNS`.

## Metric Definitions & Direction

| Metric | Definition / Formula | Direction | Ideal / Benchmark |
|---|---|---|---|
| Forecast / Oracle Points MSE | `mean((projected_points - total_points)^2)` over matched fixtures (`n=29,719`) and full pool (`n=31,958`) | Lower $\downarrow$ | Oracle `2.7611` (`26.33%` below Champion `3.7479`) |
| Oracle MSE Share (%) | `100 * mean((e_c * err)) / mean(err^2)` for Oracle ledger component `c` (`xp_*`) | Context / Lower $\downarrow$ | `0%` (sum across `xp_*` + covariance = `100%`) |
| State Brier Score | `mean((p_state - 1{actual_state})^2)` on fixed 6-lead cohort (`n=26,036` / horizon `h=0..5`) | Lower $\downarrow$ | `0.0`; predicted rate matches empirical rate |
| Minutes / Duration MAE | `mean(|pred_minutes - minutes|)` overall and conditional on `starts==1` or `cameo` | Lower $\downarrow$ | `0.0` min |
| Clean Sheet Brier | `mean((xp_clean_sheet_oracle / pts - actual_cs)^2)` for `minutes >= 60` | Lower $\downarrow$ | `< 0.19` and `predicted == actual` |
| Bonus Top-3 Share / Top-1=3 | Share of top-3 (`rank<=3`) oracle/forecast `xp_bonus` players scoring `>0` bonus; share of `rank==1` scoring `3` | Higher $\uparrow$ | `1.0` (`Champion oracle: 0.2596 / 0.1605`) |
| S-1 1-GW Paired Delta | `ADR 0074` `1-GW Common-State Paired` `sum_delta_blend50` vs `bundle_292_minutes_goals` | Higher $\uparrow$ | `MPES >= +10.0`, `p_sup <= 0.10`, `>= 6` active GWs, `15/15` guards PASS |

## Source Synthesis & 3-Layer Audit Findings (`2025-26` S-1)

### 1. Ledger Integrity & Overall Impact (`champion_audit_results.json`)

- **Coverage & Parity**: `archive_rows = 29,747`, matched `h=0` fixtures = `29,719` (`unmatched_actual = 28`, `unmatched_actual_appeared = 16`, `unmatched_forecast = 2,239`). Actual ledger parity is exact: `ledger_mismatch = 0`, `max_ledger_mismatch = 0.0`, `residual_covariance = 0.053350`.
- **Headline Impact (`baseline` -> `oracle`)**:
  - **Matched fixtures (`n=29,719`)**: `3.747868 -> 2.761107` (**`26.329%`** MSE reduction from fixing participation states/minutes alone).
  - **Full forecast pool, unmatched as DNP (`n=31,958`)**: `3.519826 -> 2.567662` (**`27.051%`** reduction).
  - **Appeared (`n=11,476`)**: `8.882299 -> 7.150256` (`19.500%` reduction).
  - **60+ minutes (`n=7,806`)**: `11.662634 -> 9.669036` (`17.094%` reduction).
  - **By Position**: `GKP (n=3,425)` `1.961526 -> 1.630459` (`16.878%`); `DEF (n=9,730)` `4.471909 -> 3.289080` (`26.450%`); `MID (n=13,290)` `3.507351 -> 2.457920` (`29.921%`); `FWD (n=3,274)` `4.441143 -> 3.605529` (`18.815%`).

### 2. Layer 1 Participation & Horizons (`horizons` fixed 26,036 target rows/lead `h=0..5`, `appearance`)

- **Appearance points gap**: `baseline_appearance_mse = 0.273301` vs `actual_state_appearance_mse = 0.021984`; fixing `xp_minutes` alone cuts total MSE to `3.020105`.
- **Lead `h=0..5` trajectory**:

| Lead `h` | `minutes_mae` | `start_dur_mae` | `cameo_dur_mae` | `Starts` pred / act (Brier) | `Cameos` pred / act (Brier) | `DNP` pred / act (Brier) | `60+` pred / act (Brier) |
|---|---|---|---|---|---|---|---|
| `0` | `13.098` | `7.367` | `11.289` | `0.2759 / 0.2769` (`0.08022`) | **`0.0855 / 0.1030`** (`0.07793`) | **`0.6386 / 0.6201`** (`0.09260`) | `0.2601 / 0.2589` (`0.08231`) |
| `1` | `14.851` | `7.637` | `11.426` | `0.2764 / 0.2769` (`0.09736`) | `0.0888 / 0.1030` (`0.08116`) | `0.6347 / 0.6201` (`0.10511`) | `0.2602 / 0.2589` (`0.09828`) |
| `2` | `15.892` | `7.819` | `11.592` | `0.2770 / 0.2769` (`0.10965`) | `0.0907 / 0.1030` (`0.08406`) | `0.6323 / 0.6201` (`0.11451`) | `0.2604 / 0.2589` (`0.10917`) |
| `3` | `16.598` | `7.938` | `11.637` | `0.2775 / 0.2769` (`0.11819`) | `0.0920 / 0.1030` (`0.08665`) | `0.6305 / 0.6201` (`0.12184`) | `0.2606 / 0.2589` (`0.11702`) |
| `4` | `17.107` | `8.034` | `11.638` | `0.2773 / 0.2769` (`0.12389`) | `0.0929 / 0.1030` (`0.08782`) | `0.6298 / 0.6201` (`0.12718`) | `0.2605 / 0.2589` (`0.12202`) |
| `5` | `17.566` | `8.122` | `11.744` | `0.2780 / 0.2769` (`0.12867`) | `0.0938 / 0.1030` (`0.08886`) | `0.6282 / 0.6201` (`0.13182`) | `0.2609 / 0.2589` (`0.12642`) |

- **Key participation finding**: `Starts` (`0.2759 vs 0.2769`) and `60+` (`0.2601 vs 0.2589`) are unbiased at `h=0`, whereas `Cameos` (`p_sub_in`) is systematically compressed by `-17.0%` (`0.0855 vs 0.1030` at `h=0`) because `HoldChaseChallengerModel._state_probabilities` shrinks `p_sub_in` (`0.50` / `0.70`) and `LearnedStartChallengerModel.blend_states` absorbs `(p_target - p_start)` solely into `p_dnp`.

### 3. Oracle Component Decomposition (`stage`, `ledger`, `threshold`, `clean_sheets`, `attack`, `bonus`)

- **Stage Attribution**: `Forecast vs process (G/A/CS/GC) = 17.755%`, `Process vs realized (G/A/CS/GC) = 54.666%`, `Other components = 27.579%`, `Actual ledger discrepancy = 0.0%`.
- **Oracle Component Ledger (`mse_share %` / `bias` / `mse`)**:
  1. `xp_goals`: **`37.2543%`** (`bias=+0.006260`, `mse=0.816102`, `process_mse=0.289076`, `process_bias=-0.005528`, `process_outcome_gap=0.585112`)
  2. `xp_clean_sheet`: **`19.5827%`** (`bias=+0.001260`, `mse=0.416486`, `process_mse=0.094554`, `process_bias=-0.036856`, `process_outcome_gap=0.364067`)
  3. `xp_bonus`: **`18.6148%`** (`bias=-0.004442`, `mse=0.165167`)
  4. `xp_assists`: **`11.4995%`** (`bias=-0.026838`, `mse=0.282799`, `process_mse=0.035679`, `process_bias=-0.000713`, `process_outcome_gap=0.265722`)
  5. `xp_defcon`: **`5.0845%`** (`bias=+0.003718`, `mse=0.126373`)
  6. `xp_conceded`: **`4.0846%`** (`bias=-0.006186`, `mse=0.043596`, `process_mse=0.016651`, `process_bias=-0.001572`)
  7. Minor components: `xp_yellow_cards` (`1.8817%`), `xp_red_cards` (`0.5407%`), `xp_penalties_saved` (`0.4737%`), `xp_saves` (`0.4527%`), `xp_own_goals` (`0.3862%`), `xp_penalties_missed` (`0.1445%`), `xp_minutes` (`0.0%`).
- **Threshold calibration (`threshold`)**:
  - `xp_saves` (`n=766`): `exp_cnt=2.6587 vs act=2.7572`, `exp_pts=0.5549 vs act=0.5849`, `count_mae=1.3510`.
  - `xp_conceded` (`n=4,715`): `exp_cnt=1.1809 vs act=1.1563`, `exp_pts=0.4023 vs act=0.3633` (`+10.7%` penalty magnitude over-prediction), `count_mae=0.8207`.
  - `xp_defcon` `DEF (n=3,949)`: `exp_cnt=6.0578 vs act=6.1641`, `exp_pts=0.4173 vs act=0.4158` (well-calibrated).
  - `xp_defcon` `MID/FWD (n=6,761)`: `exp_cnt=4.9134 vs act=5.0889`, `exp_pts=0.1914 vs act=0.1760` (`+8.8%` points over-prediction).
- **Clean Sheets (`clean_sheets`, `minutes >= 60`)**:
  - `GKP (n=756)`: `pred=0.2768 vs act=0.2553`, `forecast_gc=1.3651`, `official_xgc=1.3913`, `actual_gc=1.3730`, `brier=0.1895`.
  - `DEF (n=3,025)`: `pred=0.2688 vs act=0.2714`, `forecast_gc=1.3888`, `official_xgc=1.3395`, `actual_gc=1.3058`, `brier=0.1943`.
  - `MID (n=3,261)`: `pred=0.3045 vs act=0.3033`, `forecast_gc=1.2480`, `official_xgc=1.2251`, `actual_gc=1.1960`, `brier=0.2088`.
- **Attack by Duration Band (`attack`, `minutes > 0`)**:
  - `DEF (pos=2)`: `(0,30]` (`n=641`) `g_pred=0.00641 vs xg=0.01412 (g=0.01092)`; `(30,60]` (`n=300`) `0.02152 vs 0.02477 (0.01000)`; `(60,90]` (`n=3,008`) `0.04543 vs 0.05470 (0.04222)` (`-17.0%` vs xG).
  - `MID (pos=3)`: `(0,30]` (`n=1,512`) `g_pred=0.02585 vs xg=0.04154 (g=0.03175)`; `(30,60]` (`n=618`) `0.06958 vs 0.07215 (0.05340)`; `(60,90]` (`n=3,204`) `0.14206 vs 0.13566 (0.14076)`.
  - `FWD (pos=4)`: `(0,30]` (`n=534`) `g_pred=0.05815 vs xg=0.09307 (g=0.10487)`; `(30,60]` (`n=140`) `0.16243 vs 0.15350 (0.12857)`; `(60,90]` (`n=753`) **`g_pred=0.40603 vs xg=0.36175 (g=0.34661)`** (`+12.2%` above xG, `+17.1%` above goals!).
  - Assists (`a_pred` vs `xa` vs `a`): `a_pred` tracks `xa` closely (`DEF (60,90] 0.0550 vs 0.0551`, `MID (60,90] 0.1170 vs 0.1139`, `FWD (60,90] 0.0533 vs 0.0531`), while official FPL `assists` exceed Opta `xa` across `(60,90]` (`DEF 0.0711`, `MID 0.1520`, `FWD 0.1129`).
- **Bonus (`bonus`, `380` fixtures)**:
  - `shares_of_top3_with_bonus = 0.259649`, `top1_awarded_3 = 0.160526`, `short_appearance_bonus = 65 / 3,670` (`120` pts).

## Point-in-Time & Architectural Caveats

- Strictly causal evaluation: `replay_champion.py` exposes only `history` with `gameweek_id < issue` and pre-deadline `build_features` (`TERMINAL_PLAYER_COLUMNS` dropped). `player_performances.parquet` stores some metrics (`expected_goals`, etc.) as string/arrow types requiring `pd.to_numeric(..., errors="coerce").fillna(0.0)`.
- `penalties_order` (`CalibratedMatchupHybridModel` `+0.15` check) sits in `TERMINAL_PLAYER_COLUMNS` and is absent at feature time.
- Oracle metrics (`xp_*_oracle`) condition on realized `starts`/`minutes`, which are diagnostic targets only; candidate features must NEVER read realized fixture outcomes (`starts`, `minutes`, `xg`, `xa`, `bps`, `bonus`).
- Active Validation (`2026-27`) remained strictly sealed (`0` reads).

## Candidate Ledger Screening Summary (147 Rows)

- **Active `dead` locks honored (`85` rows, `revisit_after > 2026-12-06` or `never`)**:
  - *Participation/Minutes*: `min_03_*` (displaced `p_start` mass to sub, Row 67), `min_04_*` (incumbent return, Row 68), `b2r2_*` (learned Ridge `p_sub_in`, Row 53), `min_02_*` (`P(60|state)` Beta-binomial, Row 61), `min_05_gkp_*` (GKP softmax/cap, Row 77), `min_06_hmm*` (HMM roles, Row 79), `min_07_*` (congestion, Row 83), `pos_cap_* / form_slot_*` (11-mass cap, Row 84), `calibrated_rate_challenger` (`notilt`/90m clamp, Row 86), `*_h0.05_*` (uniform play hedge, Row 18).
  - *Attack/Goals/Assists*: `off_goals_k3600` (finishing pool `K>=3600`, Row 12), `mid_goal_*/fwd_goal_*` (flat scalars, Row 13), `a1_posgoals_*` (pos goal weights, Row 38), `asymmetric_finishing` (Row 54), `atk_03_*` (pooled sub/start ratio `rho`, Row 56), `atk_01_*` (pos FPL-assist conversion, Row 57), `atk_02_*` (club assist mass, Row 64), `ext_11_*` (opponent role allocation, Row 98), `ext_14_*` (match tempo, Row 106), `ext_18_*` (MID/FWD budget creative-share xG, Row 107).
  - *Bonus*: `bonus_t*` (`T=4/8/10`, Row 14), `bonus_arm_challenger` (uniform `4x` xbps + `T=8`, Row 27), `bon_02_*` (MC BPS, Row 66), `bon_04_*` (fitted Plackett-Luce Ridge utility, Row 78), `bon_bmax*` (pool saturation `B_max`, Row 85).
  - *Defence/Thresholds*: `defence_link` (Row 25), `k_cs/k_gc` retune (Row 29), `pool*_ax*` (club-pooled GC, Row 21), `def_01_nu1p0` (Poisson GC, Row 63), `cs_exposure_challenger` (Row 65), `def_09_*` (absent defenders, Row 73), `def_03_*` / `def_07_*` / `def_04_*` (defcon `r`, venue/opp, Beta-binomial, Rows 80–82).
- **Relevant `open` / `inconclusive` leads vetted**:
  - `Row 130` (`ext_38_k08_d16`, `open`): shipped in `Bundle292`, algebraic exposure bug fixed by `L1-02`.
  - `Row 39` (`smoke a1_*` residual BPS, `inconclusive`): positive `+0.666` (`P=0.961`) prior to `P(60)` eligibility; refined with FPL 2025-26 exact rule BPS at `T=6.0` in `L1-03`.
  - `Row 139` (`m1_gkp_soft_w50`, `open`, `0` S-2 looks): promoted to `L1-04` for evaluation on `Bundle292`.
  - `Row 109` (`ext_20_t15_k800`, `open`, `0` S-2 looks): promoted to `L1-05` for evaluation on `Bundle292`.
  - *Excluded repeats*: `EXT-01_1` (`Row 124`, `inconclusive` — failed S-2 `-67` pts); `ext_23_a24_k6` (`Row 144`, `open` — already bundled with `hdecay_070` + `ext_38` in #292 `bundle_292_all3` for `+0.115` LOO).

## Frozen Layer 1 Development Queue (5 Ideas, 3 Orthogonal Component Groups)

| Order | Idea ID | Group | Mechanism & Key Evidence | Grid (`<= 4` variants) | `conflicts_with` |
|---|---|---|---|---|---|
| 1 | `L1-01` (`nonstart_cameo_eb`) | `participation` | Causal availability-gated EB `P(sub_in \| S=0)` keeping `p_start` invariant (cuts `sub_brier 0.08441->0.08228`, `dnp_brier 0.11551->0.11308`, `mins_mse 680.23->678.38`) | `ns_cameo_d85_k2`; `ns_cameo_d88_k3`; `ns_cameo_d90_k4` | `L1-04` |
| 2 | `L1-02` (`ext38_norm_pos_xg`) | `goals` | Exposure-normalized positional two-part xG fixing band-0 double exposure penalty & `(60,90]` FWD scaling (cuts `FWD xG_mse 0.11561->0.10093`, `G_mse 0.24664->0.23343`) | `ext38_norm_k16_8_8`; `ext38_norm_k16_10_12`; `ext38_norm_k16_12_16` | `L1-05` |
| 3 | `L1-03` (`fpl_bps_rule_res`) | `bonus` | FPL 2025-26 rule event BPS (`GKP/DEF -4*GC`, `MID/FWD 0*CS`, `12/18/24 G`, `9 A`, `3/6 app`) + causal EB residual BPS at `T=6.0` (eliminates GKP/FWD bias, `Top1 0.1237->0.1395`, `MSE 0.17419->0.17384`) | `bps_rule_pure`; `bps_rule_cres_a25`; `bps_rule_res_k1200` | — |
| 4 | `L1-04` (`m1_gkp_soft`) | `participation` | Existing `open` Row 139 soft club GKP #1/#2 allocation (`15/15` guards PASS on older Champion) re-tested on `Bundle292` | `m1_gkp_soft_w35`; `m1_gkp_soft_w50` | `L1-01` |
| 5 | `L1-05` (`ext_20_oop_def_xg`) | `goals` | Existing `open` Row 109 threat-adaptive OOP defender xG shrinkage (`+3.520` on older Champion) re-tested on `Bundle292` | `ext20_t15_k1200_g20`; `ext20_t15_k800_g20`; `ext20_t18_k800_g25` | `L1-02` |

## Decision

Freeze `L1-01` through `L1-05` in [`idea_queue.csv`](idea_queue.csv) (`status=untested`, `0` `S-2` looks spent, `ConfirmationRegistry` ledger-safe) for sequential S-1 screening and same-component head-to-head selection in Ticket #313, followed by complementary bundling under `ADR 0075` in Ticket #314.

## Risks and Unknowns

- **Cameo probability vs `minutes_mae` guard**: Raising `p_sub_in` toward true cameo incidence reduces Brier & `mins_mse`, but increases `minutes_mae` on low-probability non-starters; `L1-01` must clear the `minutes_mae` non-inferiority guard (`+0.795` margin) on S-1.
- **FWD `(60,90]` xG down-scaling**: Correcting `Bundle292`'s over-prediction (`0.4060 -> ~0.374` vs `xg=0.3618`) improves `goals_points_mse` substantially, yet MILP solver tiebreaks on premium FWDs must prove net positive under `1-GW Common-State Paired` regret.
- **Bonus Plackett-Luce sensitivity**: Pure FPL rule weights raise `Top1` (`+12.8%`) and neutralize positional bias, while raw non-event residual BPS minimizes MSE (`0.17384`) at a slight `AppTop3` trade-off; the 3-variant grid arbitrates this directly on S-1 paired regret.

## Refresh Checklist

- Re-run audit from fresh checkout: `uv run python docs/research/layer1-champion-afk-310/replay_champion.py <tmp_dir>` then `uv run python docs/research/layer1-champion-afk-310/summarize_champion.py <tmp_dir> docs/research/layer1-champion-afk-310/champion_audit_results.json`.
- Verify `git status` shows only `docs/research/layer1-champion-afk-310/` deliverables (zero changes to `models/`, `config/`, or `data/archive/2026-27/`).
