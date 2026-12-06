---
idea_id: L1-05
slug: ext_20_oop_def_xg
name: "Threat-Adaptive Out-of-Position Defender xG Shrinkage on Bundle292"
tier: P2
component_group: goals
conflicts_with: L1-02
s2_look_status: "0 spent"
status: untested
replaces: "DefXgShrinkChallengerModel uniform K_DEF=2400 inside Bundle292MinutesGoalsModel: relaxes shrinkage to K_OOP with threat-scaled prior only for defenders with shrunk threat >= tau_threat."
nearest_ledger_row: "Row 109 (ext_20_t15_k800, open); distinct from Row 119 (ext_32_*, open: smooth sigmoid) & Row 107 (ext_18_*, dead: MID/FWD budget creative-share xG)"
confirm_informative: true
grid: "ext20_t15_k1200_g20 (tau=15.0, k_oop=1200, gamma=0.20); ext20_t15_k800_g20 (tau=15.0, k_oop=800, gamma=0.20); ext20_t18_k800_g25 (tau=18.0, k_oop=800, gamma=0.25)"
---

# L1-05: Threat-Adaptive Out-of-Position Defender xG Shrinkage on Bundle292

## Diagnostic Motivation (2025-26 S-1 Matched Audit & Ledger Screen)

- `champion_audit_results.json` `attack` table (`pos=2`, `DEF`) shows `Bundle292MinutesGoalsModel` under-predicts defender xG across every duration band:
  - `(0, 30]` (`n=641`): `goals_pred=0.00641` vs `xg=0.01412` (`goals=0.01092`).
  - `(30, 60]` (`n=300`): `goals_pred=0.02152` vs `xg=0.02477` (`goals=0.01000`).
  - `(60, 90]` (`n=3008`): `goals_pred=0.04543` vs `xg=0.05470` (`-17.0%` below xG, though `goals=0.04222`).
- In `non-minutes-legacy-retest` (`Row 109`, `open`, `0` S-2 looks spent), `ext_20_t15_k800` gained `+3.520` `blend50` (`+4` realized, `15/15` guards `PASS`) against `def_xg_shrink_challenger`, and has **never** been evaluated on top of `Bundle292MinutesGoalsModel` (`EXT-38` two-part xG + `decay=0.70`).

## Mathematical Formulation & Pipeline Hook

Exact `EXT-20` causal stratification (`docs/research/candidate-ideation/ideas/EXT-20-endogenous-attacking-role-stratification-threat-adaptive-shrinkage-defenders.md`):
1. From pre-deadline match history $\mathcal{H}_{<g}$ (`gameweek_id < issue`, $\delta = 0.95$), compute pooled position rates $\bar{\Theta}_{\text{pos}}, \bar{\lambda}_{xG,\text{pos}}$ and standard $K=360$ shrunk player threat rate $\hat{\Theta}_i(g)$.
2. Identify high-threat attacking defenders (`position_id == 2`): $\text{is\_oop}_i = \mathbb{I}(\hat{\Theta}_i(g) \ge \tau_{\text{threat}})$.
3. Apply selective defender shrinkage while preserving $K_{\text{DEF}}=2400$ for traditional CBs and $K=360$ for MID/FWD:
   $$K_i = \begin{cases} K_{\text{OOP}} & \text{pos}=2 \text{ and } \text{is\_oop}_i \\ 2400.0 & \text{pos}=2 \text{ and not } \text{is\_oop}_i \\ 360.0 & \text{pos}\in\{3, 4\} \end{cases}$$
   $$\pi_{xG, i} = \bar{\lambda}_{xG, \text{DEF}} \cdot \left(1 + \gamma_{\text{oop}} \cdot \text{clip}\!\left(\frac{\hat{\Theta}_i(g) - \bar{\Theta}_{\text{DEF}}}{\bar{\Theta}_{\text{DEF}}}, 0, 2\right)\right) \text{ for } \text{is\_oop}_i$$
4. Scale `features.per90_xg` by `new_rate / old_rate_360` (clipped to `[0.1, 10.0]`) **prior to** `Bundle292MinutesGoalsModel`'s `EXT-38` `_project_event_components` so both base goal rate and `EXT-38` matched adjustment operate coherently.

## Causal `FEATURES` Manifest

- `features.player_id`, `features.club_id`, `features.position_id`, `features.per90_xg`, `features.per90_threat`
- `history.player_id`, `history.gameweek_id`, `history.minutes`, `history.expected_goals`, `history.threat`

## Fixed Development Parameter Grid (`<= 4` Variants)

| Variant ID | `tau_threat` | `k_oop` | `gamma_oop` | Notes |
|---|---|---|---|---|
| `ext20_t15_k1200_g20` | `15.0` | `1200.0` | `0.20` | Conservative OOP relaxation |
| `ext20_t15_k800_g20` | `15.0` | `800.0` | `0.20` | Retained #292 shortlist arm |
| `ext20_t18_k800_g25` | `18.0` | `800.0` | `0.25` | Stricter threshold, higher attacking stratum |

## Expected Sign & Failure Conditions

- **Expected sign**: Modest positive `S-1` paired delta by selectively unlocking high-threat attacking fullbacks/wing-backs without leaking Optimizer's Curse noise onto central defenders (`K=2400` preserved).
- **Failure conditions**: Fail if `Bundle292` `EXT-38` `DEF K=16` band blend already captures/amplifies OOP defenders enough that relaxing `K=2400 -> 800` hurts `goals_points_mse` or loses head-to-head against `L1-02` (`ext38_norm_pos_xg`).

## Nearest `candidate_ledger.csv` Rows & Technical Difference

- **Row 109 (`ext_20_t15_k800`, `open`)**: Retained open arm (`0` S-2 looks spent), now evaluated on `Bundle292MinutesGoalsModel` with a tightened 3-variant grid around `tau=15..18, k_oop=800..1200`.
- **Row 107 (`ext_18_*`, `dead` until `2027-11-05`)**: Modified MID/FWD `K_ATK=450-720` toward creative-share prior while keeping DEF `K=2400` fixed; `L1-05` leaves MID/FWD `K=360` untouched and relaxes only high-threat DEFs.
- **Row 59 (`def_xg_shrink_challenger`, `shipped`)**: Shipped uniform `DEF K=2400`; `L1-05` refines `K=2400` only above `tau_threat`.
