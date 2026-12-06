---
idea_id: L1-03
slug: fpl_bps_rule_res
name: "Official FPL BPS Rule Calibration + Causal Non-Event Residual BPS"
tier: P1
component_group: bonus
conflicts_with: ""
s2_look_status: "0 spent"
status: untested
replaces: "CalibratedMatchupHybridModel.xbps heuristic formula inside Bundle292MinutesGoalsModel (preserving LearnedStart P(60)-weighted Plackett-Luce softmax at frozen T=6.0)."
nearest_ledger_row: "Row 39 (smoke a1_* residual BPS rate K450-1800, inconclusive); distinct from Row 27 (bonus_arm_challenger, dead: uniform 4x event weights + T=8) & Row 14 (bonus_t*, dead: T=4/8/10)"
confirm_informative: true
grid: "bps_rule_pure (alpha=0.0, pure FPL rules); bps_rule_cres_a25 (alpha=0.25, k=900, centered=True); bps_rule_res_k1200 (alpha=1.0, k=1200, centered=False)"
---

# L1-03: Official FPL BPS Rule Calibration + Causal Non-Event Residual BPS

## Diagnostic Motivation (2025-26 S-1 Matched Audit & Code Trace)

- `xp_bonus` is the **#3 Oracle MSE share (`18.6148%`, `mse=0.165167`)** in `champion_audit_results.json`, with `shares_of_top3_with_bonus = 0.259649` and `top1_awarded_3 = 0.160526`.
- Evaluating `Bundle292MinutesGoalsModel` forecast `xp_bonus` on `h=0` matched fixtures (`n=29,719`) reveals strong positional miscalibration in `CalibratedMatchupHybridModel.xbps`:
  - `GKP (pos=1)`: bias `+0.0211` (systematic over-prediction because `-4 * GC` is omitted).
  - `DEF (pos=2)`: bias `-0.0026`.
  - `MID (pos=3)`: bias `-0.0098`.
  - `FWD (pos=4)`: bias `-0.0218` (forecast PL `pos_bias = -0.0515`; FWDs receive `-12 * P(CS)` error? No — `MID/FWD` are wrongly given `+12 * P(CS)` in `CalibratedMatchupHybridModel` while FPL awards `0` CS BPS to MID/FWD, AND `goals*24` applies equally to DEF/MID/FWD instead of FPL's `12/18/24`!).
- **Root cause in `models/calibrated_matchup_hybrid.py`**:
  `xbps = mins*0.1 + goals*24 + assists*12 + prob_cs*12 + prob_dc*6 + saves*2`:
  1. Violates FPL BPS scoring rules (gives `0` penalty for goals conceded `-4` to GKP/DEF, gives `+12*P(CS)` to MID/FWD, uses flat `24` for goals instead of `12/18/24`, `+12` assists instead of `+9`, `mins*0.1` instead of `+3` for `<60` / `+6` for `>=60`).
  2. Ignores persistent player-level non-event BPS (pass completion, clearances/blocks/interceptions, key passes, big chances, recoveries, dribbles) captured cleanly by causal residual BPS (`Row 39 a1_bpsres_k900_elig60`, `inconclusive`, which scored `+0.666`, `P=0.961` before `elig60` shipped in `LearnedStart`).
- **Verified on `2025-26` GW1–38 `h=0` matched (`n=29,719`, Plackett-Luce `T=6.0` frozen)**:
  - Champion proxy PL: `MSE=0.17419`, `AppTop3=0.2228`, `AppTop1_3=0.1237`, `pos_bias=(+0.0100, +0.0042, -0.0029, -0.0515)`.
  - `bps_rule_pure` (`alpha=0.0`): `MSE=0.17418`, **`AppTop1_3=0.1395` (`+12.8%`)**, positional biases collapse to **`(+0.0007, -0.0090, -0.0047, +0.0050)`**.
  - `bps_rule_cres_a25` (`alpha=0.25, k=900, centered=True`): `MSE=0.17415`, `AppTop3=0.2175`, `AppTop1_3=0.1368`.
  - `bps_rule_res_k1200` (`alpha=1.0, k=1200, centered=False`): **`MSE=0.17384`** (`-0.20%`), `AppTop3=0.2053`, `AppTop1_3=0.1132`.

## Mathematical Formulation & Pipeline Hook

1. **Zero-parameter Official FPL 2025-26 Event BPS (`xbps_rule`)** computed from `Bundle292MinutesGoalsModel`'s final component outputs (`xp_*`, `p_start`, `p_sub_in`, `p_60_if_start`, `p_60_if_sub_in`, `projected_minutes`):
   Let $p_{\text{app}} = p_{\text{start}} + p_{\text{sub\_in}}$, $p_{60} = p_{\text{start}} p_{60|\text{start}} + p_{\text{sub\_in}} p_{60|\text{sub}}$, $g_i = \text{xp\_goals}_i / w_{\text{g},\text{pos}}$, $a_i = \text{xp\_assists}_i / 3$, $cs_i = \text{xp\_clean\_sheet}_i / w_{\text{cs},\text{pos}}$ (for `pos <= 2`, else `0`), $dc_i = \text{xp\_defcon}_i / 2$, $sv_i = \text{xp\_saves}_i \cdot 3$ (or direct `saves` expectation), and expected goals conceded on pitch for `pos <= 2`:
   $$\hat{\lambda}_{\text{gc}, i} = -\ln\!\left(\text{clip}\!\left(\frac{cs_i}{\max(10^{-4}, p_{60})},\, 0.05,\, 0.90\right)\right) \cdot \frac{\text{projected\_minutes}_i}{90}$$
   Then:
   $$\text{xbps}_{\text{rule}, i} = 3 p_{\text{app},i} + 3 p_{60,i} + w_{\text{bps\_g},\text{pos}} g_i + 9 a_i + \mathbb{I}(\text{pos}\le 2)(12\,cs_i - 4\,\hat{\lambda}_{\text{gc},i}) + 6\,dc_i + 2\,sv_i + \text{misc\_card\_pen\_og}_i$$
   where $w_{\text{bps\_g}} = \{1:12, 2:12, 3:18, 4:24\}$ and $\text{misc\_card\_pen\_og}$ maps `xp_yellow_cards*(-3)`, `xp_red_cards*(-3)`, `xp_penalties_missed*(-3)`, `xp_penalties_saved*(+1.6)`, `xp_own_goals*(-3)` directly using exact FPL BPS-to-points ratios.
2. **Causal EB Non-Event Residual BPS ($\hat{r}_{\text{bps}, i}$)** from pre-deadline `history` (`gameweek_id < issue`, `minutes > 0`, $\delta=0.95$):
   $$\text{res\_bps}_m = \text{bps}_m - \text{ev\_bps}_{\text{FPL}}(m)$$
   $$\hat{r}_{\text{bps}, i} = \frac{\sum_m w_m \text{res\_bps}_m + k \cdot \bar{r}_{\text{pos}}/90}{\sum_m w_m \text{minutes}_m + k} \times 90$$
   If `centered=True`, use within-position excess $\Delta r_i = \hat{r}_{\text{bps}, i} - \bar{r}_{\text{pos}}$ (zero cross-position baseline shift); else raw $\hat{r}_{\text{bps}, i}$.
3. **Combined `xbps` and frozen Plackett-Luce allocation (`T = 6.0`)**:
   $$\text{xbps}_i = \text{xbps}_{\text{rule}, i} + \alpha \cdot \Delta r_i \cdot \frac{\text{projected\_minutes}_i}{90}$$
   Pass updated `xbps` into `LearnedStartChallengerModel._allocate_bonus` (at frozen `_BONUS_TEMPERATURE = 6.0` and `P(60)` weights), then recompute `projected_points` preserving exact ledger identity.

## Causal `FEATURES` Manifest

- `features.player_id`, `features.position_id`, `features.fixture_id`, `features.gameweek_id`
- `features.p_start`, `features.p_sub_in`, `features.p_60_if_start`, `features.p_60_if_sub_in`
- `history.player_id`, `history.gameweek_id`, `history.minutes`, `history.bps`
- `history.goals_scored`, `history.assists`, `history.clean_sheets`, `history.goals_conceded`
- `history.saves`, `history.yellow_cards`, `history.red_cards`, `history.penalties_missed`, `history.penalties_saved`, `history.own_goals`, `history.defensive_contribution`

(All `history.*` columns strictly restricted to `gameweek_id < target_gw`; zero `TERMINAL_PLAYER_COLUMNS` in `features`.)

## Fixed Development Parameter Grid (`<= 4` Variants)

| Variant ID | `alpha` | `k` (pseudo-minutes) | `centered` | Purpose |
|---|---|---|---|---|
| `bps_rule_pure` | `0.00` | `—` | `—` | Pure zero-param FPL 2025-26 BPS rules |
| `bps_rule_cres_a25` | `0.25` | `900.0` | `True` | FPL rules + mild within-pos residual BPS skill |
| `bps_rule_res_k1200` | `1.00` | `1200.0` | `False` | FPL rules + full positional non-event residual BPS |

## Expected Sign & Failure Conditions

- **Expected sign**: Positive `S-1` `1-GW Common-State Paired` delta by stopping GKP/MID CS bonus over-valuation and rewarding FWD/MID attackers and high-BPS defenders more accurately (`Top1` `+12.8%`, lower `bonus_points_mse`).
- **Failure conditions**: Fail if lowering GKP/DEF `xbps` hurts bonus MSE guard (`0.00915`) or shifts MILP tiebreaks unfavorably (`sum_delta_blend50 < +10.0` or `p_sup > 0.10`), or if uncentered `res_k1200` over-biases zero-goal CBs/CDMs in Plackett-Luce ranking.

## Nearest `candidate_ledger.csv` Rows & Technical Difference

- **Row 39 (`smoke a1_*`, `inconclusive`)**: Tested `res_bps` on top of Champion's broken event BPS formula before `P(60)` eligibility shipped; `L1-03` anchors on FPL 2025-26 exact rule BPS and tests both `alpha=0` and centered/uncentered `res_bps` cleanly on `Bundle292`.
- **Row 27 (`bonus_arm_challenger`, `dead` until `2027-09-27`)**: Uniformly scaled Champion's wrong `xbps` weights by `k=4` and tuned `T=8`. `L1-03` freezes `T=6.0`, never fits or scales `xbps` weights via OLS/grid, and enforces FPL's exact positional rule constants.
- **Row 14 (`bonus_t*`, `dead`), Row 78 (`bon_04_*`, `dead`), Row 85 (`bon_bmax*`, `dead`)**: Temperature tuning, Ridge-fitted Plackett-Luce utility, and `B_max` pool saturation are all untouched (`T=6.0` preserved).
