---
idea_id: L1-02
slug: ext38_norm_pos_xg
name: "Exposure-Normalized Positional Two-Part xG Calibration"
tier: P1
component_group: goals
conflicts_with: L1-05
s2_look_status: "0 spent"
status: untested
replaces: "Bundle292MinutesGoalsModel._fit_position, _predict_band_xg, and two-part band shrinkage K for outfield positions (DEF/MID/FWD)."
nearest_ledger_row: "Row 130 (ext_38_k08_d16, open); Row 148 (bundle_292_minutes_goals, historically_qualified); Row 12 (off_goals_k3600, dead: finishing pool); Row 13 (mid_goal_*/fwd_goal_*, dead: flat scale)"
confirm_informative: true
grid: "ext38_norm_k16_8_8 (k_def=16, k_mid=8, k_fwd=8); ext38_norm_k16_10_12 (k_def=16, k_mid=10, k_fwd=12); ext38_norm_k16_12_16 (k_def=16, k_mid=12, k_fwd=16)"
---

# L1-02: Exposure-Normalized Positional Two-Part xG Calibration

## Diagnostic Motivation (2025-26 S-1 Matched Audit & Code Trace)

- `xp_goals` is the **largest Oracle MSE share (`37.254%`, `mse=0.816102`)** in `champion_audit_results.json`.
- `champion_audit_results.json` `attack` (matched appeared rows, GW1–38) exposes two opposite band-duration distortions in `Bundle292MinutesGoalsModel`:
  - **Under-prediction in short cameos `(0, 30]`** across all outfield positions:
    - `DEF (n=641)`: `goals_pred=0.00641` vs `xg=0.01412` (`goals=0.01092`)
    - `MID (n=1512)`: `goals_pred=0.02585` vs `xg=0.04154` (`goals=0.03175`)
    - `FWD (n=534)`: `goals_pred=0.05815` vs `xg=0.09307` (`goals=0.10487`)
  - **Over-prediction in `(60, 90]` starts for `FWD` (`n=753`)**: `goals_pred=0.40603` vs `xg=0.36175` (`goals=0.34661`, `+12.2%` above xG, `+17.1%` above realized goals!).
- **Algebraic bug traced in `models/bundle_292_minutes_goals.py`**:
  1. In `_fit_position`, positive-xG amounts `amounts[b] = (sum(w * xg) + k * prior_amount) / (sum(w) + k)` are averaged **without dividing by fixture exposure**! For band `0` (`<= 30m`), `_XgEstimate.fixture_xg` then multiplies `amounts[0]` by `-math.expm1(-self.hazard * exposure)` (`exposure = min(minutes, 90.0) / 90.0`), **double-penalizing short exposure**!
  2. For bands `1` (`(30, 60]`) and `2` (`(60, 90]`), `_XgEstimate.fixture_xg` applies the un-normalized `-math.expm1(-self.hazard * exposure) * positive_amounts[band]` which is not constrained by `single_mean_xg_per90 * exposure`, AND `Bundle292` uses `K=8.0` for `FWD` (`pos=4`) vs `16.0` for `DEF`, letting small-sample hot streaks blow up `FWD` `(60, 90]` predictions.
- **Verified on `2025-26` GW1–38 `h=0` appeared**:
  - Fixing band exposure normalization alone (`k=(16, 8, 8)`):
    - `FWD`: `xG_mse` drops `0.11561 -> 0.10093` (`-12.7%`), `G_mse` drops `0.24664 -> 0.23343` (`-5.4%`), `(0,30]` bias moves `0.0460 -> 0.0758` (vs `xg=0.0931`), `(60,90]` bias moves `0.4060 -> 0.3743` (vs `xg=0.3618`).
    - `MID`: `G_mse` improves `0.09909 -> 0.09874`, `(0,30]` moves `0.0221 -> 0.0352` (vs `xg=0.0415`).
    - `DEF`: `xG_mse` improves `0.01205 -> 0.01170`, `G_mse` `0.03805 -> 0.03790`.

## Mathematical Formulation & Pipeline Hook

For each outfield position $p \in \{2, 3, 4\}$ (`DEF, MID, FWD`) and band $b \in \{0, 1, 2\}$ (`(0,30], (30,60], (60,90]`), using pre-deadline appearances (`gameweek_id < issue`, `minutes > 0`) with recency weight $w_m = 0.95^{\,\text{issue} - 1 - t_m}$:

1. **Band exposure factor**:
   $$g_b(e) = \begin{cases} 1 - e^{-0.06 \, e} & b = 0 \; (0 < e \le 30) \\ e / 90 & b \in \{1, 2\} \; (e > 30) \end{cases}$$
2. **Band non-zero xG probability $p_0(i, b)$** (unchanged shrinkage structure, positional $K_p$):
   $$p_0(i, b) = \frac{\sum_{m \in \mathcal{H}_{i,b}} w_m \mathbb{I}(xG_m > 0) + K_p \cdot \bar{p}_{p,b}}{\sum_{m \in \mathcal{H}_{i,b}} w_m + K_p}$$
3. **Exposure-normalized conditional xG intensity $r(i, b)$** over positive-xG fixtures ($xG_m > 0$):
   $$r(i, b) = \frac{\sum_{m \in \mathcal{H}_{i,b}^+} w_m \, xG_m + K_p \cdot \bar{r}_{p,b}}{\sum_{m \in \mathcal{H}_{i,b}^+} w_m \, g_b(\text{minutes}_m) + K_p}, \qquad \bar{r}_{p,b} = \frac{\sum_{m \in \mathcal{H}_{p,b}^+} w_m \, xG_m}{\sum_{m \in \mathcal{H}_{p,b}^+} w_m \, g_b(\text{minutes}_m)}$$
4. **Predicted band xG at target duration $e$**:
   $$\widehat{xG}_b(i, e) = p_0(i, b) \cdot r(i, b) \cdot g_b(e)$$
5. **Matched single-mean adjustment in `_project_event_components`**: Preserve `Bundle292MinutesGoalsModel`'s exact state-weighted mixture (`p_start * two_part(xmins_start) + p_sub * two_part(xmins_sub)`) and matched `base_xg` rate adjustment `(two_part_xg - matched_xg) / exposure` when `exposure > 0` and `base_rate > 0`, as well as Oracle compatibility (`minutes > 0`).

## Causal `FEATURES` Manifest

- `features.player_id`
- `features.position_id`
- `features.gameweek_id`
- `features.fixture_id`
- `features.per90_xg`
- `features.p_start`
- `features.p_sub_in`
- `features.xmins_if_start`
- `features.xmins_if_sub_in`
- `history.player_id`
- `history.gameweek_id`
- `history.minutes`
- `history.expected_goals`

(Zero `TERMINAL_PLAYER_COLUMNS`; zero future `gameweek_id >= target_gw` access.)

## Fixed Development Parameter Grid (`<= 4` Variants)

| Variant ID | `k_def` | `k_mid` | `k_fwd` | Notes |
|---|---|---|---|---|
| `ext38_norm_k16_8_8` | `16.0` | `8.0` | `8.0` | Pure exposure-normalization at Champion `K` |
| `ext38_norm_k16_10_12` | `16.0` | `10.0` | `12.0` | Moderate FWD/MID band shrinkage |
| `ext38_norm_k16_12_16` | `16.0` | `12.0` | `16.0` | Uniform `K=16` DEF/FWD, `K=12` MID |

## Expected Sign & Failure Conditions

- **Expected sign**: Lower `goals_points_mse` (especially FWD `(60,90]` and `(0,30]` buckets) and positive `1-GW Common-State Paired` delta by eliminating upward bias on 75–85m FWDs and restoring suppressed cameo threat on rotation attackers.
- **Failure conditions**: Fail if scaling `(60,90]` by `e/90` reduces top-minute FWD goal projections relative to market/Champion in a way that hurts `sum_delta_blend50` (`< +10.0` MPES or `p_sup > 0.10`), or degrades `goals_points_mse` guard.

## Nearest `candidate_ledger.csv` Rows & Technical Difference

- **Row 130 (`ext_38_k08_d16`, `open`) & Row 148 (`bundle_292_minutes_goals`, `historically_qualified`)**: `EXT-38` as shipped uses un-normalized `amounts[b]` and double-penalizes band `0` by `1 - exp(-h*e)`. `L1-02` fixes the exposure normalization mathematically inside `_fit_position`/`_predict_band_xg`.
- **Row 12 (`off_goals_k3600`, `dead`)**: Tested goal-to-xG finishing pool `K >= 3600`. `L1-02` leaves `FaceValue` finishing offsets (`K=1800`) untouched and operates purely on two-part `xG` bands.
- **Row 13 (`mid_goal_*/fwd_goal_*`, `dead`)**: Tested flat `0.9/1.1` scalars. `L1-02` derives exact exposure-normalized two-part rates per band.
- **Row 56 (`atk_03_*`, `dead`)**: Tested global pooled `sub/start` ratio `rho`. `L1-02` preserves `EXT-38`'s player-level 3-band Empirical Bayes structure.
