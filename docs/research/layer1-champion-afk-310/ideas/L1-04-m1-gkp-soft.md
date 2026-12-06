---
idea_id: L1-04
slug: m1_gkp_soft
name: "Pure-History Soft Club GKP #1/#2 Role Allocation on Bundle292"
tier: P2
component_group: participation
conflicts_with: L1-01
s2_look_status: "0 spent"
status: untested
replaces: "Bundle292MinutesGoalsModel GKP (position_id == 1) p_start/p_dnp/xmins_if_start via soft-damped club #1/#2/#3 hierarchy (weight w on 89m/1m targets)."
nearest_ledger_row: "Row 139 (m1_gkp_soft_w50, open); distinct from Row 135 (m1_gkp_solo, inconclusive: hard 100% step failed saves_points_mse) & Row 77 (min_05_gkp_*, dead: fixture softmax slot=1)"
confirm_informative: true
grid: "m1_gkp_soft_w35 (blend_weight=0.35); m1_gkp_soft_w50 (blend_weight=0.50)"
---

# L1-04: Pure-History Soft Club GKP #1/#2 Role Allocation on Bundle292

## Diagnostic Motivation (2025-26 S-1 Matched Audit & Ledger Screen)

- `champion_audit_results.json` shows `GKP` (`n=3,425` matched fixtures) still exhibits clean-sheet over-prediction (`0.2768` vs `0.2553` actual, `brier=0.1895`) and `16.88%` total MSE gap (`baseline=1.9615` vs `oracle=1.6305`), while `GKP` `p_start` Brier on `h=0` matched fixtures is `0.03405` (`0.2172` pred vs `0.2216` actual start rate).
- In `E1 Layer 1 Minutes Screen` (`Row 139`, `open`, `0` S-2 looks spent), `m1_gkp_soft_w50` scored `+0.020` `blend50` / `+1.0` realized on top of `def_xg_shrink_challenger`, reduced `minutes_mae` by `-0.215`, and cleared all `15/15` projection guards (fixing `m1_gkp_solo`'s `saves_points_mse` guard failure).
- `m1_gkp_soft` has **never** been evaluated on top of `Bundle292MinutesGoalsModel` (`target_start_probabilities(decay=0.70)` + `EXT-38`), and only touches `position_id == 1` (`GKP`) rows.

## Mathematical Formulation & Pipeline Hook

Exact E1 Layer 1 specification (`docs/research/candidate-ideation/prototypes/e1_layer1_minutes/prototypes.py`, `_SoftDampedM1GkpModel`):
1. **Club GKP hierarchy from pre-deadline `history` (`gameweek_id < issue`)**:
   - Rank keepers within each `club_id` by recency-weighted historical starts (with `features.n_starts_historical` & `features.now_cost` tiebreak).
   - Detect `top_missed_last1` (1-miss handover protection when the #1 keeper missed the immediately prior GW).
2. **Soft minutes target (`blend_weight = w`)**:
   - Compute Champion `native_mins = p_start * start_mins + p_sub * sub_mins` using `Bundle292`'s `p_target` (`decay=0.70`).
   - If `rank_idx >= 2`: `target_mins = 0.0`.
   - If `rank_idx == 0`: `target_mins = native_mins` if `top_missed_last1`, else `w * 89.0 + (1 - w) * native_mins`.
   - If `rank_idx == 1`: `target_mins = w * 1.0 + (1 - w) * native_mins`.
3. **Coherent state scaling via `scale_states_to_target`** (`models/participation_state_hybrid.py`):
   Map `(p_dnp, p_start, p_sub, xmins_if_start, xmins_if_sub_in, p_60_if_start, p_60_if_sub_in)` coherently to `target_mins` on `position_id == 1` rows only; leave all outfield rows (`position_id != 1`) 100% untouched. Bypass in Oracle mode (`_validate_oracle_state_columns`).

## Causal `FEATURES` Manifest

- `features.player_id`, `features.club_id`, `features.position_id`, `features.fixture_id`, `features.gameweek_id`, `features.now_cost`, `features.n_starts_historical`
- `features.p_dnp`, `features.p_start`, `features.p_sub_in`, `features.p_dnp_prior`, `features.p_start_prior`, `features.p_sub_in_prior`
- `features.xmins_if_start`, `features.xmins_if_sub_in`, `features.p_60_if_start`, `features.p_60_if_sub_in`
- `history.player_id`, `history.fixture_id`, `history.gameweek_id`, `history.opponent_club_id`, `history.starts`, `history.minutes`

## Fixed Development Parameter Grid (`<= 4` Variants)

| Variant ID | `blend_weight` ($w$) |
|---|---|
| `m1_gkp_soft_w35` | `0.35` |
| `m1_gkp_soft_w50` | `0.50` |

## Expected Sign & Failure Conditions

- **Expected sign**: Modest positive or neutral `S-1` paired delta (`>= 0`) with strong `minutes_mae` / GKP `p_start` Brier reduction and `15/15` guards PASS (`saves_points_mse` safe because `w <= 0.50`).
- **Failure conditions**: Fail if `saves_points_mse` or `clean_sheet_points_mse` degrades under `Bundle292` GKP start probabilities, or if `sum_delta_blend50 <= 0` / negative LOO interaction when tested against `L1-01` (`nonstart_cameo_eb`) in `#313`.

## Nearest `candidate_ledger.csv` Rows & Technical Difference

- **Row 139 (`m1_gkp_soft_w50`, `open`)**: Exact mechanism from E1 (`0` S-2 looks spent), now re-anchored onto `Bundle292MinutesGoalsModel` (`decay=0.70` + `EXT-38`) instead of `def_xg_shrink_challenger`.
- **Row 77 (`min_05_gkp_*`, `dead` until `2027-09-29`)**: Normalized GKP `p_start` per club-fixture via softmax/11-cap. `L1-04` uses discrete club role rank + soft blend (`w in {0.35, 0.50}`) with 1-miss handover protection.
- **Row 135 (`m1_gkp_solo`, `inconclusive`)**: Hard `w=1.0` step failed `saves_points_mse` guard; `L1-04` bounds `w <= 0.50`.
