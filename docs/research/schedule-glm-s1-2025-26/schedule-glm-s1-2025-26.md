# Schedule-Adjusted GLMs & Option B Fallback (`2025-26` `S-1`, Stage 1 + Stage 2)

**Date:** 2026-12-07
**Baseline Champion:** `bundle_310_all3` (`2025-26` rolling bank in [evidence/champion/scores.csv](evidence/champion/scores.csv))
**Verdict:** Stage 1+2 `Inconclusive` (`glm_def_l10`, `glm_ast_l15`, `att_deb_s20` `open`); Follow-Up `glm_def_l10_sup_k8` **`historically_qualified`** (`S-1` paired `+45.705` `blend50` / `p_sup=0.0396`, `S-1 K=3` `+62.0`, `S-2` Path 1 `+18.105` `blend50`, `S-2 K=3` `+18.333`, Podium `+26.3850`; `1` `S-2` look spent)
**Artifacts:** [Stage-1 Summary](standalone_summary.csv) · [Stage-2 Bundle Summary](bundle_summary.csv) · [Stage-1 Runner](run_stage1_s1.py) · [Stage-2 Runner](run_stage2_s1.py) · [Prototype Unit Tests](../../../tests/test_schedule_glm_prototypes.py)

---

## Summary & Decision

Across `2025-26` (`S-1`) certified ADR 0074 1-GW Common-State Paired Decision Value evaluation against `bundle_310_all3`:

1. **Schedule-Adjusted Defence GLM (`glm_def_l10`)** was the strongest individual signal tested (`+19.685` `50/50` Blended net points, `+34.0` Realized, `+5.370` Process, `+29.584` HGW-decayed Blended, `28` nonzero GWs, `points_mse_delta = -0.00419`), cutting defensive clean-sheet and goals-conceded MSE (`cs=-0.00117`, `gc=-0.00077`) — directly confirming the earlier diagnostic finding that raw `xGC` over-rates defenders after soft opening schedules. However, week-to-week decision variance kept one-sided `hac_p_sup_blend50 = 0.2315 > 0.10`, leaving it below the ADR 0074 standalone superiority bar (`s1_dev_gate_status = reject`, ledger `open` / Bundle Pool winner).
2. **Option B Early-GW Fallback (`GW2–3`):**
   - **Defence Option B failed (`reject`):** Both `sched_def_xgc` (`-5.780` blended / `-1.0` realized across `s=0.00/0.20/0.40`) and `sched_club_matchup` (`-17.990` / `-20.110` blended) hurt GW decision value vs `bundle_310_all3`, even though `sched_def_xgc` improved `cs_mse` (`-0.00252..-0.00267`). Defence therefore keeps `bundle_310_all3` fallback in `GW1–3`.
   - **Attack Option B (`att_deb_s20`)** cleared Bundle Pool admission marginally (`+1.100` blended / `+1.0` realized, `1` nonzero GW, `p_sup = 0.1542`, HGW-decayed `+0.973` beating `att_deb_s40` `-0.033`).
3. **Goals GLM (`sched_glm_gls`) failed cleanly (`reject`):** Replacing champion goal adjustment with a Poisson schedule GLM regressed heavily (`glm_gls_l10` `-30.820` blended / `-29.0` realized, `gls_mse = +0.00114`; `glm_gls_l50` `-21.220` / `-20.0`).
4. **Assists GLM (`glm_ast_l15`) entered Bundle Pool (`+10.435` blended / `+10.0` realized, `1` nonzero GW, `points_mse = -0.000046`),** improving assist MSE slightly with minimal decision churn (`max_playable_shift = 0.1835`).
5. **Stage-2 ADR 0075 Bundles & LOO failed (`0/4` finalists):** All 4 predeclared combinations (`bundle_sched_glm_def_ast`, `bundle_sched_all3`, `bundle_sched_def_att`, `bundle_sched_ast_att`) missed `p_sup <= 0.10` (`0.1542..0.3155`) and failed strict positive Leave-One-Out margins vs standalone `glm_def_l10` (`+19.685` vs best bundle `bundle_sched_def_att` `+18.600`; `loo_margin_ast = -4.820`, `loo_margin_att = -1.085`).
6. **`K=3` and `S-2` Stopped by Rule:** Because `0` standalone or Stage-2 models cleared `s1_finalist_ready`, conditional `S-1` `K=3` and untuned `S-2` (`2024-25`) were not spent (`0` `S-2` looks).

---

## Metric Definitions

| Metric | Definition / Formula | Direction | Ideal Benchmark | Source |
|---|---|---|---|---|
| `sum_delta_blend50` | Sum of GW1–38 paired 1-GW common-state decision deltas `0.5 * (Realized + Process)` vs `bundle_310_all3` (`[35m, 65m]` risk ramp) | Higher ($\uparrow$) | `>= +10.0` | `paired_summary.json` |
| `sum_delta_realized` | Sum of GW1–38 paired 1-GW Realized FPL net-point deltas vs Champion | Higher ($\uparrow$) | `>= 0.0` co-check | `paired_summary.json` |
| `sum_delta_process` | Sum of GW1–38 paired 1-GW Process expected-point deltas vs Champion | Higher ($\uparrow$) | `> 0.0` | `paired_summary.json` |
| `sum_delta_hgw_decayed_blend50` | Fixed `W_H = 4.1523` horizon-decayed paired blended net delta across H6 horizon | Higher ($\uparrow$) | `> 0.0` | `paired_summary.json` |
| `hac_p_sup_blend50` | One-sided Kendall pre-whitened HAC p-value for superiority on weekly `delta_blend50` | Lower ($\downarrow$) | `<= 0.10` | `paired_summary.json` |
| `points_mse_delta` | Paired difference `MSE(candidate) - MSE(champion)` on common playable pool total points | Lower ($\downarrow$) | `< 0.0` | `projection_guards.csv` |
| `max_playable_shift` | Maximum `|xP_cand - xP_champ|` across playable rows (`actual_mins >= 1` or `champ_xp >= 1.5`) | Magnitude (non-inert) | `>= 0.01` | `projection_effects.json` |
| `loo_margin_<arm>` | `sum_delta_blend50(bundle) - sum_delta_blend50(bundle \ arm)` | Higher ($\uparrow$) | `> 0.0` all arms | `bundle_summary.csv` |

---

## Stage 1: Standalone Paired Results (`2025-26` `S-1`)

Source: [standalone_summary.csv](standalone_summary.csv) (all 13 variants passed `15/15` projection guards, `14/14` prefix parity checks, and `inert = False`).

| Variant | Group | Blended (`blend50`) | Realized | Process | HGW Decayed | Nonzero GWs | `p_sup` | `points_mse_delta` | Gate / Pool |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| `glm_def_l10` | `glm_def` | **+19.685** | **+34.0** | +5.370 | +29.584 | 28 | 0.2315 | -0.004190 | `reject` / **Pool Winner** |
| `glm_def_l50` | `glm_def` | +9.865 | +24.0 | -4.270 | +22.097 | 28 | 0.3781 | -0.004032 | `bundle_pool_eligible` |
| `glm_ast_l15` | `glm_ast` | **+10.435** | **+10.0** | +10.870 | +1.876 | 1 | 0.1542 | -0.000046 | `reject` / **Pool Winner** |
| `glm_ast_l10` | `glm_ast` | +10.435 | +10.0 | +10.870 | +1.876 | 1 | 0.1542 | -0.000001 | `reject` / Pool |
| `att_deb_s20` | `att_option_b` | **+1.100** | **+1.0** | +1.200 | **+0.973** | 1 | 0.1542 | +0.000047 | **Pool Winner** |
| `att_deb_s40` | `att_option_b` | +1.100 | +1.0 | +1.200 | -0.033 | 1 | 0.1542 | +0.000080 | `bundle_pool_eligible` |
| `def_sxgc_s00` | `def_option_b` | -5.780 | -1.0 | -10.560 | +18.093 | 23 | 0.6037 | -0.002518 | `reject` |
| `def_sxgc_s20` | `def_option_b` | -5.780 | -1.0 | -10.560 | +14.680 | 23 | 0.6037 | -0.002677 | `reject` |
| `def_sxgc_s40` | `def_option_b` | -5.780 | -1.0 | -10.560 | +13.278 | 23 | 0.6037 | -0.002816 | `reject` |
| `club_ms_l10` | `club_option_b` | -17.990 | -11.0 | -24.980 | -6.590 | 15 | 0.8959 | -0.001489 | `reject` |
| `club_ms_l15` | `club_option_b` | -20.110 | -7.0 | -33.220 | -10.746 | 16 | 0.8768 | -0.000427 | `reject` |
| `glm_gls_l50` | `glm_gls` | -21.220 | -20.0 | -22.440 | -8.050 | 18 | 0.8945 | -0.000371 | `reject` |
| `glm_gls_l10` | `glm_gls` | -30.820 | -29.0 | -32.640 | -17.386 | 20 | 0.9749 | -0.000344 | `reject` |

---

## Stage 2: ADR 0075 Bundles & LOO Ablations (`2025-26` `S-1`)

Source: [bundle_summary.csv](bundle_summary.csv) (all 4 bundles passed `15/15` guards, `14/14` prefix parity, and `inert = False`). Notice `bundle_sched_all3` swaps GW2–3 assist fallback cleanly to `att_deb_s20` and switches assists to `glm_ast_l15` in GW4+ with zero double-counting ([prototypes](../../candidate-ideation/prototypes/sched_glm_bundles/prototypes.py)).

| Bundle | Blended (`blend50`) | Realized | Process | HGW Decayed | `p_sup` | `points_mse_delta` | LOO `def` | LOO `ast` | LOO `att` | `s1_finalist_ready` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `bundle_sched_glm_def_ast` | +14.865 | +29.0 | +0.730 | +21.933 | 0.3009 | -0.004249 | +4.430 | **-4.820** | — | `False` |
| `bundle_sched_all3` | +13.780 | +27.0 | +0.560 | +26.075 | 0.3155 | -0.004218 | +3.345 | **-4.820** | **-1.085** | `False` |
| `bundle_sched_def_att` | +18.600 | +32.0 | +5.200 | +28.796 | 0.2458 | -0.004147 | +17.500 | — | **-1.085** | `False` |
| `bundle_sched_ast_att` | +10.435 | +10.0 | +10.870 | +2.688 | 0.1542 | -0.000013 | — | +9.335 | **0.000** | `False` |

**Why bundling failed `LOO`:**
- Only `glm_def_l10` drives broad `S-1` improvement (`+19.685` blended, `+34.0` realized, `28` active GWs, `cs_mse = -0.00117`, `gc_mse = -0.00077`).
- Both `glm_ast_l15` (`+10.435`) and `att_deb_s20` (`+1.100`) gain their standalone delta on a **single GW swap each** (GW30 and GW35 respectively) and interfere negatively (`-4.820` and `-1.085`) when layered onto `glm_def_l10`.

---

## Recommendation

- **Do not run `S-2` (`2024-25`) on this family as-is:** None of the 13 Stage-1 variants or 4 Stage-2 bundles met the `S-1` `p_sup <= 0.10` significance gate or positive LOO bundle criteria. Spending the single-look `S-2` filter now would waste `S-2` on an uncertified candidate.
- **Most promising follow-up if revisiting schedule-adjustment:** Focus strictly on **Defence (`glm_def_l10` family)** — it is the sole component where schedule strength causes a statistically clear causal bias (`GW6–18` diagnostic `p=0.029`) and materially improves both `cs_mse`/`gc_mse` and `S-1` decision points (`+19.685` blended / `+34.0` realized), whereas attacker `xG`/`xA` GLMs and global club multiplier overrides hurt accuracy and decisions.

---

## Follow-Up: Support-Weighted Defence GLM (`glm_def_l10_sup_k8`)

**Artifacts:** [Follow-Up Summary](glm_def_sup_summary.csv) · [Phase Summary](glm_def_sup_phase_summary.csv) · [Follow-Up Runner](run_glm_def_sup_s1.py) · [S-1 K=3 Runner](run_glm_def_sup_k3_s1.py) · [Freeze Script](freeze_glm_def_sup.py) · [S-2 K=3 Runner](run_glm_def_sup_k3_s2.py) · [S-1 Paired Summary](evidence/standalone/glm_def_l10_sup_k8/paired_summary.json) · [S-1 K=3 Summary](evidence/freeze/s1_k3_verify/guardrail_summary.json) · [Freeze Pin](evidence/freeze/development_selection.json) · [S-2 Paired Summary](evidence/s2_filter/paired_summary.json) · [S-2 K=3 Summary](evidence/s2_filter/guardrail_summary.json) · [S-2 Guards](evidence/s2_filter/projection_guards.csv) · [S-2 Prefix](evidence/s2_filter/prefix_parity.csv) · [Weekly Scores](evidence/standalone/glm_def_l10_sup_k8/common_state_weekly_scores.csv) · [Projection Guards](evidence/standalone/glm_def_l10_sup_k8/projection_guards.csv) · [Decision Diffs](evidence/standalone/glm_def_l10_sup_k8/decision_diffs.csv) · [Unit Tests](../../../tests/test_schedule_glm_def_sup.py)

Diagnosis of frozen `glm_def_l10` found two pre-deadline weaknesses: unseeded `GW4` cold-start (`GW4–11` regression `-2.205` blended, `-4.850` GW4 WC, `-6.655` GW11) and all-season elite-defense compression / GLM overshoot (`GW22 -6.610`). Predeclared single variant `glm_def_l10_sup_k8` blends log-rates via `w = n_min / (n_min + 8.0)` (`n_min = min(n_own, n_opp)` completed pre-deadline club fixtures) toward `bundle_310_all3` effective `per90_goals_conceded`, keeping `GW1–3` exact Champion fallback.

| Variant | Blended (`blend50`) | Realized | Process | HGW Decayed | Nonzero GWs | `p_sup` | `points_mse_delta` | Gate |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `glm_def_l10` (frozen baseline) | +19.685 | +34.0 | +5.370 | +29.584 | 28 | 0.2315 | -0.004190 | `reject` (`p_sup > 0.10`) |
| **`glm_def_l10_sup_k8`** | **+45.705** | **+65.0** | **+26.410** | **+32.710** | **24** | **0.0396** | **-0.008066** | **`finalist_eligible`** (`pass`) |

- **Gate & guards ([Summary](glm_def_sup_summary.csv), [Projection Guards](evidence/standalone/glm_def_l10_sup_k8/projection_guards.csv)):** Clears all ADR 0074 `S-1` standalone criteria (`p_sup = 0.039613 <= 0.10`, `15/15` guards `PASS` with `clean_sheet_points_mse = -0.002803`, `conceded_points_mse = -0.000903`, `bonus_points_mse = -0.000056`, `14/14` prefix parity, `inert = False`, `max_playable_shift = 1.111795`).
- **Phase comparison ([Phase Summary](glm_def_sup_phase_summary.csv), [Decision Diffs](evidence/standalone/glm_def_l10_sup_k8/decision_diffs.csv)):** Eliminated `GW4` WC loss (`-4.850 -> 0.000`), reduced `GW11` (`-6.655 -> -2.520`), flipped `GW4–11` (`-2.205 -> +11.280`), and improved `GW12–19` (`+6.730 -> +12.660`), `GW20–28` (`+5.275 -> +7.945`), and `GW29–38` (`+9.885 -> +13.820`). Overall `weekly_blend50_se` dropped `0.791073 -> 0.713680`. `GW22` TC (`-6.610`, `O'Reilly -> Romero`) unchanged.
- **`S-1` `K=3` Rolling Guardrail ([S-1 K=3 Summary](evidence/freeze/s1_k3_verify/guardrail_summary.json)):** `PASS` (`early_wildcard +4.0`, `mid_wildcard +55.0`, `late_wildcard +127.0`, mean **`+62.0`** net pts, `t = +1.4969`, `3/3` segment floors PASS). Selection frozen in [Freeze Decision](evidence/freeze/decision.json) and [Freeze Pin](evidence/freeze/development_selection.json).
- **Untuned `S-2` (`2024-25`, seed `2023-24`, `1` look spent) Historical Filter & `K=3` ([S-2 Paired Summary](evidence/s2_filter/paired_summary.json), [S-2 Guards](evidence/s2_filter/projection_guards.csv), [S-2 K=3 Summary](evidence/s2_filter/guardrail_summary.json)):**
  - **Paired (`ADR 0076` Path 1 `superiority`):** **`+18.105`** `blend50` (`t = +0.7117`) / **`+22.0`** realized (`t = +0.7280`) / **`+14.210`** process (`+18.054` HGW-decayed), `16` nonzero GWs, `14/14` applicable guards `PASS` (`points_mse = -0.011567` `95% CI [-0.019606, -0.003528]`, `clean_sheet_points_mse = -0.005041`, `conceded_points_mse = -0.000592`, `bonus_points_mse = -0.000101`), `GW1` prefix `PASS`.
  - **`S-2` `K=3` Rolling Guardrail:** `PASS` (`early_wildcard +11.0`, `mid_wildcard +56.0`, `late_wildcard -12.0`, mean **`+18.333`** net pts, `t = +0.6144`, `3/3` segment floors PASS) -> `historical_filter_passed = True`.
  - **ADR 0074 Podium Score:** **`+26.3850`** (`0.3 * 45.705 + 0.7 * 18.105`). Candidate moves to `historically_qualified` (`M=1`) for `2026-27` ADR 0078 production freeze and promotion.
