---
idea_id: L1-01
slug: nonstart_cameo_eb
name: "Availability-Gated Causal Non-Start Cameo Empirical Bayes (P(sub_in | S=0))"
tier: P1
component_group: participation
conflicts_with: L1-04
s2_look_status: "0 spent"
status: untested
replaces: "HoldChaseChallengerModel._state_probabilities / LearnedStartChallengerModel.blend_states non-start split between p_sub_in and p_dnp, keeping Bundle292MinutesGoalsModel p_start 100% invariant."
nearest_ledger_row: "Row 67 (min_03_*, dead: routes displaced p_start mass to p_sub_in); Row 53 (b2r2_*, dead: Ridge-logistic learned p_sub_in)"
confirm_informative: true
grid: "ns_cameo_d85_k2 (decay=0.85, k=2.0); ns_cameo_d88_k3 (decay=0.88, k=3.0); ns_cameo_d90_k4 (decay=0.90, k=4.0)"
---

# L1-01: Availability-Gated Causal Non-Start Cameo Empirical Bayes

## Diagnostic Motivation (2025-26 S-1 Matched Audit & Code Trace)

- `champion_audit_results.json` (`horizons` fixed 26,036 target rows/lead): at `h=0`, `Starts` probability is well-calibrated (`0.27589` pred vs `0.27689` actual, Brier `0.08022`), whereas `Cameos` (`p_sub_in`) is systematically under-predicted (`0.08552` pred vs `0.10301` actual, Brier `0.07793`) and `DNP` is symmetrically over-predicted (`0.63859` vs `0.62010`, Brier `0.09260`). Cameo under-prediction persists across all 6 leads (`h=0..5`: `0.0855..0.0938` vs `~0.103`).
- Root cause in `models/bundle_292_minutes_goals.py` MRO:
  1. `HoldChaseChallengerModel._state_probabilities` (`models/hold_chase_challenger.py`) shrinks `p_sub_in` by `1 - 0.50*(1-app)` when `app < 0.50` and by `0.70` when `app >= 0.90 & avg_mins >= 75`, dumping mass into `p_dnp`.
  2. `LearnedStartChallengerModel.blend_states` (`models/learned_start_challenger.py`) replaces `p_start` with `p_target` (`decay=0.70` in `Bundle292MinutesGoalsModel`) and moves `p_target - p_start` strictly to/from `p_dnp`, leaving suppressed `p_sub_in` unrecovered.
- Preliminary S-1 diagnostic on fixed 6-lead cohort (`n=156,216` matched horizon rows, availability-gated `(p_start + p_sub_in) > 1e-6`):
  - `decay=0.85, k=2.0`: `sub_brier` `0.08441 -> 0.08280`, `dnp_brier` `0.11551 -> 0.11308`, `mins_mse` `680.23 -> 678.38`, `sub_mean` `0.0906 -> 0.1079` (actual `0.1030`).
  - `decay=0.88, k=3.0`: `sub_brier` `0.08441 -> 0.08242`, `dnp_brier` `0.11551 -> 0.11324`, `mins_mse` `680.23 -> 679.01`, `sub_mean` `0.1085`.
  - `decay=0.90, k=4.0`: `sub_brier` `0.08441 -> 0.08228`, `dnp_brier` `0.11551 -> 0.11346`, `mins_mse` `680.23 -> 679.47`, `sub_mean` `0.1090`.

## Mathematical Formulation & Pipeline Hook

1. **Pre-deadline history filter**: Given issue GW $g = \text{target\_gw}$ (`resolve_asof_target_gw(features_df, history)`), filter `history_df` strictly to completed fixtures with `gameweek_id < g` and `starts == 0` (non-start fixtures only).
2. **Causal recency-weighted non-start cameo counts**:
   For each non-start row $m$ of player $i$ at `gameweek_id` $= t < g$:
   $$w_m = \delta^{\,g - 1 - t}, \quad W_{i,\text{ns}} = \sum_{m \in \mathcal{H}_{i,<g}^{\text{ns}}} w_m, \quad W_{i,\text{sub}} = \sum_{m \in \mathcal{H}_{i,<g}^{\text{ns}}} w_m \cdot \mathbb{I}(\text{minutes}_m > 0)$$
3. **Prior $p_{0,i}$ (availability & position structured)**:
   - Champion baseline non-start cameo conditional rate: $p_{i,\text{champ}} = \text{clip}\!\left(\frac{p_{\text{sub,champ}}}{1 - p_{\text{start}}}, 0, 1\right)$ when $1 - p_{\text{start}} > 10^{-6}$, else $0$.
   - Position cameo-given-nonstart prior $p_{\text{pos}}$ computed causally from $\mathcal{H}_{<g}^{\text{ns}}$ (with cold-start fallback $\{1: 0.01, 2: 0.14, 3: 0.28, 4: 0.28\}$ if `< 20` non-start fixtures).
   - Shrinkage prior: $p_{0,i} = 0.5 \, p_{i,\text{champ}} + 0.5 \, p_{\text{pos}(i)}$.
4. **Empirical Bayes conditional cameo probability**:
   $$p(\text{sub\_in} \mid S=0)_i = \frac{W_{i,\text{sub}} + k \cdot p_{0,i}}{W_{i,\text{ns}} + k}$$
5. **Availability gating & invariant `p_start` partition**:
   - Compute Champion states `(p_dnp_c, p_start_c, p_sub_c)` from `Bundle292MinutesGoalsModel._state_probabilities(row)`.
   - Keep `p_start = p_start_c` **100% invariant**.
   - Gate by availability: apply ONLY when `(p_start_c + p_sub_c) > 1e-6`, `xmins_cap > 0` (if present), and `chance_of_playing` is NaN or `> 0`. Scale cameo conditional rate by `min(1.0, chance_of_playing / 100.0)` when `chance_of_playing` is finite and `< 100.0`.
   - Set:
     $$p_{\text{sub\_in}} = (1 - p_{\text{start}}) \cdot p(\text{sub\_in} \mid S=0)_i, \quad p_{\text{dnp}} = (1 - p_{\text{start}}) - p_{\text{sub\_in}}$$
   - **Oracle bypass**: When `_validate_oracle_state_columns(features_df)` is `True`, skip adjustment so Oracle replay parity holds identically (`0.0` mismatch).
6. **Pipeline hook**: Subclass `Bundle292MinutesGoalsModel`, compute causal `self._nonstart_stats` in `fit()` / `predict()` (strictly `gameweek_id < issue`), and override `_state_probabilities(self, row)` so downstream `CalibratedMatchupHybridModel._project_player`, `EXT-38` two-part xG, and `LearnedStart` `P(60)`-weighted Plackett-Luce bonus automatically consume updated `(p_dnp, p_start, p_sub_in)`.

## Causal `FEATURES` Manifest

- `features.player_id`
- `features.position_id`
- `features.gameweek_id`
- `features.fixture_id`
- `features.p_dnp`
- `features.p_start`
- `features.p_sub_in`
- `features.p_dnp_prior`
- `features.p_start_prior`
- `features.p_sub_in_prior`
- `features.chance_of_playing`
- `features.xmins_cap`
- `history.player_id`
- `history.gameweek_id`
- `history.starts`
- `history.minutes`

(Zero `TERMINAL_PLAYER_COLUMNS`; zero future `gameweek_id >= target_gw` access.)

## Fixed Development Parameter Grid (`<= 4` Variants)

| Variant ID | `decay` ($\delta$) | `k` (pseudo-non-starts) |
|---|---|---|
| `ns_cameo_d85_k2` | `0.85` | `2.0` |
| `ns_cameo_d88_k3` | `0.88` | `3.0` |
| `ns_cameo_d90_k4` | `0.90` | `4.0` |

## Expected Sign & Failure Conditions

- **Expected sign**: Positive `S-1` `1-GW Common-State Paired` delta on bench-eligible attacking/midfield rotation picks (correctly pricing cameo minutes, goal/assist expectation, and appearance points instead of forcing zero-minute DNP) plus lower `sub`/`dnp` Brier and `minutes_mse`.
- **Failure conditions**: Fail if `minutes_mae` projection guard breaches non-inferiority margin (`0.795m`) due to raising fractional sub minutes on non-starters, or if `sum_delta_blend50 < +10.0` MPES / `p_sup > 0.10` / `< 6` active GWs on `S-1`, or MILP over-picks cheap high-cameo bench enablers that fail `60+` appearance points.

## Nearest `candidate_ledger.csv` Rows & Technical Difference

- **Row 67 (`min_03_*`, `dead` until `2027-09-29`)**: Routed *displaced `p_start` mass* (`max(0, champ_p_start - target_p_start)`) to `p_sub_in` whenever `LearnedStart` lowered `p_start`. `L1-01` **never** uses displaced `p_start` mass; it models the player's own causal historical frequency `P(sub_in | starts == 0)` independently of whether `p_start` rose or fell.
- **Row 53 (`b2r2_*`, `dead` until `2027-09-28`)**: Fitted Ridge-logistic regression models on `p_sub_in` alongside `p_start`. `L1-01` uses zero learned regression parameters on `p_sub_in` and keeps `Bundle292` `p_start` (`decay=0.70`) untouched.
- **Row 18 (`*_h0.05_*`, `dead` until `2027-09-28`)**: Applied uniform `0.05` appearance hedge globally. `L1-01` is player-specific, causal EB, availability-gated (`chance_of_playing > 0`).
