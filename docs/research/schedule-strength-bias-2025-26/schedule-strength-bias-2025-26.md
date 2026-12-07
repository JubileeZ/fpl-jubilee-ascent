# Schedule-Strength Bias Diagnostic on `bundle_310_all3` (`2025-26` `S-1`)

**Updated**: 2026-12-07T14:05:00+07:00  
**Data stamp**: `2025-26` GW1–38 (`S-1` Development, seeded from `2024-25`, causal pre-deadline metadata)  
**Season**: `2025-26` (`S-1` Dev); `2024-25` (`S-2`) zero evaluation looks spent; `2026-27` (`S`) untouched  
**Status**: Active  
**Purpose**: Measure whether unadjusted historical Event Rates (`per90_xg`, `per90_xa`, `per90_goals_conceded`) and unadjusted rolling club averages in **Matchup Share** cause `bundle_310_all3` to over-project players coming off easy past schedules (`Player A`) and under-project players coming off hard past schedules (`Player B`) during imbalanced schedule windows (`GW6–18`), and test strictly causal, non-locked alternatives (honoring Candidate Ledger Row 51's Dead Lever lock against multiplicative ratio-deflation of past player attack rates).  
**Scope**: Included: causal `bundle_310_all3` `GW1–38` fixture-grain predictions (`horizon=1`), Ridge Poisson GLM **Schedule-Adjusted Club Rating** (`causal` `< gw` and full-season `oracle` diagnostic lenses), quartile (`Q1` easiest vs `Q4` hardest) and schedule-flip (`easy_past -> hard_next` vs `hard_past -> easy_next`) bias tests across `GW6–18` and `GW19–38` on `appeared` (`minutes > 0`) and `all` pools, out-of-sample club `xg_for` comparison against Raw **Matchup Share**, and non-locked causal baseline checks (`Check A` Club-Rating swap; `Check B` additive residual de-biasing and `xGC`-based defensive de-biasing). Excluded: `models/` edits, `S-2` evaluation, `2026-27` reads, peripherals (`saves`, `defensive_contribution`, cards), and Row 51 multiplicative ratio-deflation.  
**Related**: [CONTEXT.md](../../../CONTEXT.md) · [ADR 0040](../../adr/0040-calibrated-matchup-share-shrinkage.md) · [Candidate Ledger](../candidate-ledger/candidate-ledger.md) · [Eval Canon](../INDEX.md#eval-canon-session-durable) · [D2 Component Gap](../champion-component-gap/d2-component-gap.md)  
**Artifact**: [Quartile Bias](sos_player_quartile_bias.csv) `spread_q1_minus_q4` / `gw_clustered_p_gt0` · [Schedule Flip](sos_schedule_flip_bias.csv) `flip_spread_a_minus_b` / `gw_clustered_p_gt0` · [Club Rating Eval](sos_club_rating_eval.csv) `delta_mse` / `delta_deviance` / `gw_clustered_p_mse_improved` · [Causal Baseline Checks](sos_causal_baseline_checks.csv) `delta_mse` / `pct_gws_mse_improved` / `gw_clustered_p_mse_improved` · [Summary](sos_summary.json) · [Runner](runner.py) · [Unit Tests](../../../tests/test_schedule_strength_bias_diagnostic.py)

## Sources

- **Repository data**: `data/archive/2025-26/processed/` (`S-1` Development, `29,747` performance rows across `GW1–38`), `data/archive/2024-25/processed/` (causal prior-season seed only), accessed 2026-12-07.
- **Model & features**: `models/bundle_310_all3.py` (`bundle_310_all3`), `features/builder.py` (`build_features`), and `features/matchup_share.py` (exact pre-cutoff Matchup Share context).

**Source boundary**: Zero `models/` edits, zero `S-2` (`2024-25`) evaluation looks, and zero `2026-27` touches. Pre-deadline causal `build_features` matched `11,476 / 11,492 = 99.861%` played rows across `31,958` projected player-fixtures (`16` unmatched from pre-deadline club transfer lag).

## Agent Prompt

```text
Full redo docs/research/schedule-strength-bias-2025-26/schedule-strength-bias-2025-26.md

1. Run unit tests: uv run pytest tests/test_schedule_strength_bias_diagnostic.py -q
2. Run causal S-1 diagnostic: uv run python docs/research/schedule-strength-bias-2025-26/runner.py
3. Verify sos_summary.json, sos_player_quartile_bias.csv (spread_q1_minus_q4, gw_clustered_p_gt0), sos_schedule_flip_bias.csv (flip_spread_a_minus_b, gw_clustered_p_gt0), sos_club_rating_eval.csv (delta_mse, delta_deviance, gw_clustered_p_mse_improved, gw_clustered_p_deviance_improved), and sos_causal_baseline_checks.csv (delta_mse, delta_mae, pct_gws_mse_improved, gw_clustered_p_mse_improved).
4. Delete any session scratch files before finishing.
```

## Method

**Method type**: Causal pre-deadline `2025-26` (`S-1`) fixture-level diagnostic backtest (`GW1–38`).

**Inputs & Procedure**:
1. Run `bundle_310_all3` causally across `GW1–38` (`horizon=1`, pre-deadline `build_features` with `seed_state` from `2024-25`, `model.fit()` strictly on `< gw` completed rows) and left-join settled `player_performances.parquet`. Convert `xp_goals` using exact `2025-26` position goal weights (`10/6/5/4` for `GKP/DEF/MID/FWD`) and `xp_assists / 3.0`.
2. Fit Ridge Poisson GLM **Schedule-Adjusted Club Rating** (`log(mu) = b0 + att[club] + def[opp] + b_home * is_home`, `l2_reg = 15.0`) on club-fixture `xg_for` under two lenses: **Causal** (`< gw` completed fixtures) and **Oracle** (`GW1–38` diagnostic lens).
3. Compute each player's recency-weighted (`decay=0.95`, `prior_played_minutes >= 180`) past schedule difficulty (`past_sos_att` from opponent defensive concessions; `past_sos_def` from opponent attacking strength) and upcoming fixture difficulty (`next_sos_*`). Slice across `GW6–18` (imbalanced schedule) and `GW19–38` (balanced schedule) on `appeared` (`minutes > 0`) and `all` pools for both quartiles (`Q1_easiest_past` minus `Q4_hardest_past`) and schedule flips (`Player_A_flip` `easy_past -> hard_next` minus `Player_B_flip` `hard_past -> easy_next`).
4. Evaluate Club Rating `xg_for` out-of-sample (`GW6–18`, `GW19–38`, `GW6–38`) against Raw **Matchup Share**, then test strictly causal, non-locked player baseline checks: **Check A** (`check_a_club_rating_swap`, swapping raw Matchup Share opponent deltas for causal GLM Club Rating deltas) and **Check B** (`check_b_additive_debias_s40`, `check_b_additive_debias_s20`, and `check_b_def_xgc_debias_s40`, subtracting causal Matchup-Share-consistent additive opponent deltas from `< gw` history before shrinkage).

### Metric Definitions & Direction

| Metric | Symbol / Column | Definition / Formula | Direction | Ideal / Benchmark | Description |
| --- | --- | --- | --- | --- | --- |
| **Quartile Signed-Bias Spread** | `spread_q1_minus_q4` (`sos_player_quartile_bias.csv`) | $\mathrm{mean}(e_{Q1}) - \mathrm{mean}(e_{Q4})$ where $e = \text{forecast} - \text{target}$ ($Q1$ = easiest past, $Q4$ = hardest past) | Closer to $0$ (positive = A over B) | $\approx 0$ if schedule-neutral | Measures whether easy-past players are over-projected vs hard-past players |
| **Schedule-Flip Bias Spread** | `flip_spread_a_minus_b` (`sos_schedule_flip_bias.csv`) | $\mathrm{mean}(e_{A}) - \mathrm{mean}(e_{B})$ for `easy_past -> hard_next` ($A$) vs `hard_past -> easy_next` ($B$) | Closer to $0$ (positive = A over B) | $\approx 0$ if schedule-neutral | Direct test of GW1–10 easy vs hard flip at GW11 |
| **GW-Clustered One-Sided p (Spread)** | `gw_clustered_p_gt0` | Paired one-sided t-test on weekly mean differences $\overline{e}_{Q1,g} - \overline{e}_{Q4,g} > 0$ ($\mathrm{df}=G-1$) | Lower $\downarrow$ (`< 0.05`) | `< 0.05` on `GW6_18` | Tests weekly consistency of positive Player A minus Player B tilt |
| **Club Rating MSE / Deviance Delta** | `delta_mse`, `delta_deviance` (`sos_club_rating_eval.csv`) | $\mathrm{MSE}_{\text{adj}} - \mathrm{MSE}_{\text{raw}}$, $\mathrm{Dev}_{\text{adj}} - \mathrm{Dev}_{\text{raw}}$ on club `xg_for` | Lower $\downarrow$ (`< 0`) | `< 0` (`GW6_18` & `GW6_38`), `<= 0` (`GW19_38`) | Out-of-sample team `xg_for` accuracy gain over Raw Matchup Share |
| **Player Component MSE / MAE Delta** | `delta_mse`, `delta_mae` (`sos_causal_baseline_checks.csv`) | $\mathrm{MSE}_{\text{cand}} - \mathrm{MSE}_{\text{champ}}$, $\mathrm{MAE}_{\text{cand}} - \mathrm{MAE}_{\text{champ}}$ | Lower $\downarrow$ (`< 0`) | `< 0` (`p < 0.05`), `GW19_38 <= 0` | Out-of-sample player component accuracy vs `bundle_310_all3` |
| **Pct GWs MSE Improved** | `pct_gws_mse_improved` | $100 \times \frac{1}{G}\sum_{g=1}^G \mathbb{I}[\overline{\Delta\mathrm{MSE}}_g < 0]$ | Higher $\uparrow$ | `> 50%` | Weekly repeatability of MSE improvement |

## Findings

### 1. Player A vs Player B Schedule Bias (`sos_player_quartile_bias.csv` & `sos_schedule_flip_bias.csv`)

- **Defence (`GKP_DEF` clean sheets) shows strong, statistically significant schedule bias in `GW6–18`:**
  - **Causal lens (`GW6–18`, `appeared`)**: `cs_xp_bias_vs_twin` `Q1_easiest_past = -0.2287` vs `Q4_hardest_past = -0.4991` (`spread_q1_minus_q4 = +0.2704` xP/fixture, `gw_clustered_p_gt0 = 0.0290`).
  - **Schedule-Flip (`Player_A_flip` vs `Player_B_flip`, causal `GW6–18`)**: `cs_xp_bias_vs_twin` `flip_spread_a_minus_b = +0.5954` xP/fixture on `appeared` (`p = 0.00046`; `all`: `+0.4286`, `p = 0.00250`).
  - **Oracle diagnostic lens (`GW6–18`, `appeared`)**: confirms all three defensive metrics tilt positively (`cs_xp_bias_vs_twin` `+0.3069`, `p = 0.0133`; `cs_xp_bias_vs_actual` `+0.4214`, `p = 0.0228`; `conceded_xp_bias_vs_actual` `+0.1534`, `p = 0.0106`).
  - **Mechanism:** `features/builder.py` constructs `per90_goals_conceded` from unadjusted realized `goals_conceded`, and **Matchup Share** adds only `0.40 * (raw_opp_xg - league_xg)`.
- **Attack (`MID_FWD`) shows a mild directional tilt that is too weak/noisy to reach $p < 0.05$ causally in `GW6–18`, though visible under the Oracle lens:**
  - **Causal lens (`GW6–18`, `appeared`)**: `goals_bias_vs_xg` `spread_q1_minus_q4 = +0.0158` (`p = 0.1321`), `assists_bias_vs_xa` `+0.0002` (`p = 0.4985`), `ga_xp_bias_vs_process` `+0.0743` xP (`p = 0.1515`); on `all`: `goals_bias_vs_xg` `+0.0190` (`p = 0.0618`), `ga_xp_bias_vs_process` `+0.0886` (`p = 0.0702`). Causal schedule-flip `ga_xp_bias_vs_process` is `+0.1461` (`p = 0.2223` `appeared`; `+0.1412`, `p = 0.1515` `all`).
  - **Oracle diagnostic lens (`GW6–18`, schedule-flip)**: reveals the underlying attack tilt (`goals_bias_vs_xg` `+0.0726`, `p = 0.0078` `appeared`; `+0.0564`, `p = 0.0052` `all`; `ga_xp_bias_vs_process` `+0.3595` xP, `p = 0.0115` `appeared`).
  - **Why Attack is muted relative to Defence:** `bundle_310_all3`'s `K=360` shrinkage, `0.95` recency decay, `0.40` Matchup Share, and `MultiFeatureAssistChallengerModel`'s Poisson Ridge GLM (`opp_def`, `team_att`) already dampen attacking schedule drift, and `GW6–18` causal club ratings still carry small-sample noise.

### 2. Club Rating Layer (`sos_club_rating_eval.csv`)

- Causal Ridge Poisson GLM **Schedule-Adjusted Club Rating** decisively outperforms Raw **Matchup Share** out-of-sample on club `xg_for`:
  - **`GW6_18`**: `delta_mse = -0.0249` (`0.6075` vs `0.6324`, `p = 0.1401`), `delta_deviance = -0.0238` (`p = 0.0783`, `76.9%` GWs improved).
  - **`GW19_38`**: `delta_mse = -0.0708` (`0.5052` vs `0.5760`, `p = 0.00143`, `80.0%` GWs improved), `delta_deviance = -0.0472` (`p = 0.00216`, `85.0%` GWs improved).
  - **`GW6_38`**: `delta_mse = -0.0527` (`0.5455` vs `0.5982`, `p = 0.00093`, `72.7%` GWs improved), `delta_deviance = -0.0380` (`p = 0.00068`, `81.8%` GWs improved).

### 3. Causal Non-Locked Player Baseline Checks (`sos_causal_baseline_checks.csv`)

- **`check_b_def_xgc_debias_s40` (past `expected_goals_conceded` minus causal opponent `xG` delta, replacing raw `goals_conceded`):**
  - Directly targets the Defence clean-sheet bias confirmed in Section 1: improves `cs_xp_vs_twin` MSE in **`GW6_18`** (`appeared`: `-0.02726`, `p = 0.0246`, `61.5%` GWs; `all`: `-0.00741`, `p = 0.0347`), **`GW19_38`** (`appeared`: `-0.00143`; `all`: `-0.00289`), and **`GW6_38`** (`all`: `-0.00467`, `p = 0.0289`; `appeared`: `-0.01158`, `p = 0.0726`), while also reducing `cs_xp_vs_actual` MSE across every window (`GW6_38` `appeared`: `-0.01714`, `p = 0.0883`).
- **`check_b_additive_debias_s40` / `s20` (Matchup-Share-consistent additive history de-biasing):**
  - Statistically significant but tiny-magnitude MSE reductions on `appeared` Attack metrics (`goals_vs_xg` `GW6_18` `-3.52e-5`, `p = 0.0093`; `assists_vs_actual` `GW6_38` `-4.58e-5`, `p = 3.86e-7`), with slight `cs_xp_vs_twin` regression (`+0.00292`, `p = 0.9999`) when subtracting opponent deltas from discrete zero-clipped `goals_conceded`.
- **`check_a_club_rating_swap` (swapping raw Matchup Share deltas for causal GLM Club Rating deltas):**
  - Improves `goals_vs_xg` (`GW6_38` `appeared`: `-0.000131`, `p = 0.0457`; `all`: `-0.000061`, `p = 0.0212`) and `GW19_38` `cs_xp_vs_twin` (`-0.00676`, `p = 0.0513`), but regresses `assists_vs_xa` (`+0.000091`, `p = 0.9987`) because `MultiFeatureAssistChallengerModel` already fits its own Ridge Poisson GLM on raw `opp_def`, and slightly worsens `GW6_18` `cs_xp_vs_twin` (`+0.00832`, `p = 0.9125`).

## Decision

**Verdict**: **Advance** (under predeclared two-part diagnostic gate in `sos_summary.json`: `part1_causal_bias_spread_confirmed = True`, `part2_causal_nonlocked_win = True`; zero `models/` edits, zero `S-2` looks spent, `2026-27` untouched, Row 51 Dead Lever honored).

**Recommended action**:
- Do **not** pursue naive Attack ratio-deflation (Row 51 `dead` until `2027-09-28`; causal Attack bias spread is also small in `GW6–18`).
- Focus any formal `S-1` Candidate prototype (`ADR 0074` / `ADR 0075` / `ADR 0076`) on the two clean signals exposed here:
  1. **Defence baseline (`check_b_def_xgc_debias_s40`)**: schedule-debiased `expected_goals_conceded` (with causal opponent `xG` adjustment) in place of unadjusted discrete `goals_conceded` for `GKP`/`DEF` clean-sheet projection (`per90_goals_conceded`).
  2. **Club Rating layer (`Schedule-Adjusted Club Rating`)**: replacing raw rolling averages in **Matchup Share** (and testing consistent alignment with the assist GLM so assist projections do not clash).

**Trigger / kill switch**:
- Any formal Candidate derived from this diagnostic must pass `ADR 0074` `1-GW` Common-State Paired Decision Value + `15/15` Projection Guards + `K=3` on `S-1` before touching `S-2`.

## Risks and unknowns

- Component MSE improvements in `sos_causal_baseline_checks.csv` do not automatically translate into MILP decision value under `[35m, 65m]` Capped xMins Risk Ramp (`ADR 0074`).
- `check_a_club_rating_swap` and `check_b_additive_debias` were evaluated via clean counterfactual rate-delta shifts around `bundle_310_all3` outputs; full end-to-end integration with `MultiFeatureAssistChallengerModel`'s internal `_club_asof` and `Bundle310All3Model`'s bonus Plackett-Luce allocator remains to be verified in a standalone `S-1` prototype.
- Single development season (`2025-26`) only; `2024-25` (`S-2`) remains untouched.
