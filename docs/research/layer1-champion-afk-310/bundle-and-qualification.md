# Complementary Bundling & Two-Season Historical Qualification — Ticket #314

**Map / Ticket:** Wayfinder Map #310 / Ticket #314 (Test complementary bundles and complete historical qualification)  
**Champion Baseline:** `bundle_292_minutes_goals` ([bundle_292_minutes_goals.py](../../../models/bundle_292_minutes_goals.py), SHA-256 `2543223142eebc695176492d6e67cf2d63fd24f1afc6563ab8c244737ab27aa3`; [model_selection.json](../../../config/model_selection.json))  
**Champion Rolling Banks:** `S-1 (2025-26)` = `2,178` net pts ([champion_s1_scores.csv](evidence/champion_s1_scores.csv)) · `S-2 (2024-25)` = `2,320` net pts ([s2_filter/champion_scores.csv](evidence/s2_filter/champion_scores.csv))  
**Bundle Prototype Module:** [`afk310_bundles/prototypes.py`](../candidate-ideation/prototypes/afk310_bundles/prototypes.py) (Reviewed SHA-256 `53f4fcfb474c100ed053c2b8484d7348c6f7ec5b4f1600d4c9137eac805b4b6c`)  
**Evaluation Seasons:** Development (`S-1`) `2025-26` (seed `2024-25`) · Historical Filter (`S-2`) `2024-25` (seed `2023-24`, `position_id == 5` excluded) · **Active Validation (`2026-27`):** Untouched / Sealed

## Sources

- **Predeclared Batch & Prototypes:** [registered_batch.json](evidence/bundles/registered_batch.json) · [`afk310_bundles/prototypes.py`](../candidate-ideation/prototypes/afk310_bundles/prototypes.py) · [run_bundles_s1.py](run_bundles_s1.py)
- **S-1 Bundle Evidence (`2025-26`):** [`evidence/bundles/all_bundles_summary/`](evidence/bundles/all_bundles_summary/) (`summary.json`, `paired_summary.json`, `guard_margins.json`, `prefix_parity.csv`, `projection_guards.csv`) · Per-bundle folders [`evidence/bundles/<bundle>/`](evidence/bundles/) · LOO JSONs [`evidence/bundles/loo/`](evidence/bundles/loo/)
- **S-1 `K=3` Freeze (`bundle_310_all3`):** [run_k3_parallel.py](run_k3_parallel.py) · [freeze_selection.py](freeze_selection.py) · [development_selection.json](evidence/freeze/development_selection.json) · [decision.json](evidence/freeze/decision.json) · [s1_k3_verify/guardrail_summary.json](evidence/freeze/s1_k3_verify/guardrail_summary.json) · [s1_k3_map.json](evidence/freeze/s1_k3_map.json)
- **Untuned `S-2` Historical Filter (`2024-25`):** [run_s2_k3_parallel.py](run_s2_k3_parallel.py) · [`evidence/s2_filter/`](evidence/s2_filter/) (`attempt.json`, `protocol.json`, `champion_scores.csv`, `paired_scores.csv`, `prefix_parity.csv`, `paired_summary.json`, `projection_guards.csv`, `guard_margins.json`, `guardrail_summary.json`, `k3_*_scores.csv`)
- **Registry:** [Candidate Ledger](../candidate-ledger/candidate_ledger.csv) · [Ticket #313 Standalone Note](standalone-results.md)

## Agent Prompt

Run the predeclared ADR 0075 bundle batch (`bundle_310_all3`, `bundle_310_goals_bonus`, `bundle_310_goals_cameo`, `bundle_310_bonus_cameo`) on `2025-26` (`S-1`), audit LOO comparisons via `compare_development_arms.py`, qualify the winning finalist via `S-1` `K=3` (`guardrail_summary.json` `passed`) and untuned `2024-25` (`S-2`) Historical Filter + `K=3` (`evidence/s2_filter/paired_summary.json` `historical_filter_passed` / `s2_filter_gate`), and read exact paired/guard/guardrail figures from the retained evidence JSON/CSV files.

## Metric Definitions & Direction

| Metric | Definition / Formula | Direction | Ideal / Benchmark |
|---|---|---|---|
| `sum_delta_blend50` | Sum of GW1–38 `1-GW Common-State Paired` net `0.5 * Realized + 0.5 * Process` score delta vs `bundle_292_minutes_goals` | Higher $\uparrow$ | `S-1 >= +10.0`; `S-2 > 0.0` (Path 1) or `t >= -1.50` (Path 2) |
| `sum_delta_realized` | Sum of GW1–38 `1-GW Common-State Paired` realized net FPL points delta vs Champion | Higher $\uparrow$ | `S-1 >= 0.0`; `S-2 >= 0.0` (Path 1) or `t >= -1.50` (Path 2) |
| `sum_delta_process` | Sum of GW1–38 `1-GW Common-State Paired` expected/process net points delta vs Champion | Higher $\uparrow$ | `> 0.0` |
| `sum_delta_hgw_decayed_blend50` | Fixed-denominator `0.85^k` multi-week rollout (`hgw_decayed`) `blend50` delta truncated before future wildcards | Higher $\uparrow$ | Diagnostic (`> 0.0`) |
| `nonzero_delta_gws_blend50` | Count of deadlines (out of 38) with non-zero `blend50` decision delta vs Champion | Higher $\uparrow$ | `S-1 >= 6` |
| `hac_p_sup_blend50` | One-sided Kendall prewhitened HAC superiority p-value on weekly `blend50` deltas | Lower $\downarrow$ | `S-1 <= 0.10` |
| `loo_sum_delta_blend50` | Paired `blend50` delta of a multi-member bundle minus its 1-member removal (`compare_development_arms.py`) | Higher $\uparrow$ | `> 0.0` for every member (ADR 0075) |
| `tiered_projection_guards_ok` | ADR 0074 §5 10 Hard Core + 5 Micro-Event Tail guards (`15/15` on `S-1`; `14/14` applicable on `S-2`) | Pass (`True`) | `100%` applicable `PASS` |
| `points_mse_delta` / `minutes_mae_delta` | Paired cluster-by-GW forecast error delta (`Candidate - Champion`) over leads `h=0..5` | Lower $\downarrow$ | `< 0.0` (`ci_upper < 0.0` required for ADR 0076 Path 2) |
| `max_playable_shift` | Max `|cand_xp - champ_xp|` over Exogenous Playable Pool (`actual_minutes >= 30` or `champ_xp >= 2.0`) | Non-inert (`>= 0.01`) | `>= 0.01` and `changed_decision_rows > 0` |
| `guardrail_passed` / `mean_season_delta` | `K=3` Multi-Calendar (`early/mid/late_wildcard`) rolling net delta average + full-season `t >= -1.50` & 3 segment floors | Pass (`True`) | `passed == True` on both `S-1` and `S-2` |
| `podium_score` | `0.3 * S1_paired_blend50 + 0.7 * S2_paired_blend50` (ADR 0074 §3) | Higher $\uparrow$ | Ranks dual-season `historically_qualified` finalists |

## Predeclared ADR 0075 Batch & Dual-Axis Review Gate

Before running any bundle replay, [registered_batch.json](evidence/bundles/registered_batch.json) predeclared the 3 orthogonal `#313` component winners (`ext20_t15_k800_g20` [`goals`], `bps_rule_pure` [`bonus`], `ns_cameo_d85_k2` [`participation`]), all 4 multi-member configurations, and all 9 leave-one-out (`LOO`) removals.

[`afk310_bundles/prototypes.py`](../candidate-ideation/prototypes/afk310_bundles/prototypes.py) subclasses `Bundle292MinutesGoalsModel`, applies each enabled lever once in causal order (`hdecay_070` -> `ns_cameo_d85_k2` participation -> `ext20_t15_k800_g20` [replacing uniform `DEF K=2400` iff enabled] + `EXT-38` + `MultiFeatureAssistGLM` -> `bps_rule_pure` `xbps` + Plackett-Luce bonus, preserving Oracle pass-through), exposes all 8 parameters on `self`, and cleared:
- `uv run python .agents/skills/explore-candidate/smoke.py docs/research/candidate-ideation/prototypes/afk310_bundles/prototypes.py --audit_only`: **`AUDIT PASS`**
- `uv run ruff check docs/research/candidate-ideation/prototypes/afk310_bundles/prototypes.py`: **`PASS`** (`All checks passed!`)
- **ADR 0068 Dual-Axis Review Gate:** `Reviewer A (Spec & Math Integrity) = VERDICT: PASS`, `Reviewer B (Standards & Pipeline Architecture) = VERDICT: PASS` (SHA-256 `53f4fcfb474c100ed053c2b8484d7348c6f7ec5b4f1600d4c9137eac805b4b6c`).

## Part A — S-1 Bundle Results & ADR 0075 LOO Comparisons (`2025-26`)

All 4 bundles cleared **14/14** GW1–7 admitted prefix parity (`maximum_absolute_component_diff == 0.0`, `solver_forecast_hash_match == True`, `settled_outcome_match == True`), **15/15** tiered projection guards, and non-inertness (`inert = False`).

| Bundle | Active Levers | `blend50` | `realized` | `process` | `hgw_b50` | NZ GWs | `p_sup` | Guards | `pts_mse` | `mins_mae` | `max_play_shift` | S-1 Gate |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **`bundle_310_all3`** | `ext20 + bps + cameo` | **`+24.785`** | **`+21.0`** | **`+28.570`** | `-5.968` | **`13`** | **`0.0411`** | `15/15` | `-0.000216` | `-0.045206` | `0.8388` | **`finalist_eligible`** |
| `bundle_310_goals_bonus` | `ext20 + bps` | `+16.805` | `+15.0` | `+18.610` | `-13.326` | `14` | `0.1182` | `15/15` | `-0.005868` | `+0.000000` | `0.8451` | `reject` (`p_sup > 0.10`) |
| `bundle_310_goals_cameo` | `ext20 + cameo` | `+10.635` | `+11.0` | `+10.270` | `+3.378` | `5` | `0.1133` | `15/15` | `+0.006390` | `-0.045206` | `0.6917` | `reject` (`5 < 6`, `p_sup > 0.10`) |
| `bundle_310_bonus_cameo` | `bps + cameo` | `+15.925` | `+14.0` | `+17.850` | `-10.136` | `11` | `0.1098` | `15/15` | `-0.000396` | `-0.045206` | `0.8388` | `reject` (`p_sup > 0.10`) |

### Predeclared ADR 0075 Leave-One-Out (`LOO`) & Standalone Head-to-Head (`compare_development_arms.py`)

Every predeclared LOO comparison across all 4 multi-member configurations returned strictly positive `sum_delta_blend50` and `sum_delta_realized >= 0.0` (`incremental_score_passes = True`):

| Challenger | Dropped Member | Incumbent (1-Member Removal) | `sum_delta_blend50` | `sum_delta_realized` | `sum_delta_process` | NZ GWs | `p_sup` | LOO Pass |
|---|---|---|---|---|---|---|---|---|
| **`bundle_310_all3`** | `ns_cameo_d85_k2` | `bundle_310_goals_bonus` | **`+7.980`** | **`+6.0`** | `+9.960` | `4` | `0.3266` | **PASS** |
| **`bundle_310_all3`** | `bps_rule_pure` | `bundle_310_goals_cameo` | **`+14.150`** | **`+10.0`** | `+18.300` | `10` | `0.1383` | **PASS** |
| **`bundle_310_all3`** | `ext20_t15_k800_g20` | `bundle_310_bonus_cameo` | **`+8.860`** | **`+7.0`** | `+10.720` | `4` | `0.1568` | **PASS** |
| `bundle_310_goals_bonus` | `bps_rule_pure` | `ext20_t15_k800_g20` | `+7.340` | `+6.0` | `+8.680` | `11` | `0.2709` | PASS |
| `bundle_310_goals_bonus` | `ext20_t15_k800_g20` | `bps_rule_pure` | `+9.465` | `+9.0` | `+9.930` | `3` | `0.1404` | PASS |
| `bundle_310_goals_cameo` | `ns_cameo_d85_k2` | `ext20_t15_k800_g20` | `+1.170` | `+2.0` | `+0.340` | `2` | `0.2393` | PASS |
| `bundle_310_goals_cameo` | `ext20_t15_k800_g20` | `ns_cameo_d85_k2` | `+9.465` | `+9.0` | `+9.930` | `3` | `0.1404` | PASS |
| `bundle_310_bonus_cameo` | `ns_cameo_d85_k2` | `bps_rule_pure` | `+8.585` | `+8.0` | `+9.170` | `5` | `0.3140` | PASS |
| `bundle_310_bonus_cameo` | `bps_rule_pure` | `ns_cameo_d85_k2` | `+14.755` | `+12.0` | `+17.510` | `11` | `0.1277` | PASS |
| **`bundle_310_all3`** (H2H) | `bps + cameo` | `ext20_t15_k800_g20` (best solo) | **`+15.320`** | **`+12.0`** | `+18.640` | `10` | `0.1195` | **PASS** |

Notably, `bundle_310_all3` is superadditive (`+24.785` `blend50` vs `+17.975` sum of standalone deltas `9.465 + 7.340 + 1.170`) and is the sole configuration clearing `finalist_eligible` (`p_sup = 0.0411 <= 0.10`, `13 >= 6` nonzero GWs).

## Part B — S-1 `K=3` Multi-Calendar Rolling Guardrail & Freeze (`2025-26`)

Executed across all 3 `2025-26` `get_guardrail_calendars` (`early_wildcard` GW5/24, `mid_wildcard` GW9/23, `late_wildcard` GW14/33) via [run_k3_parallel.py](run_k3_parallel.py) and verified via `compare_historical_replays.py --guardrail-k3` ([guardrail_summary.json](evidence/freeze/s1_k3_verify/guardrail_summary.json)):

- `early_wildcard`: `bundle_310_all3` `2,192` vs Champion `2,095` (**`+97.0`**)
- `mid_wildcard`: `bundle_310_all3` `2,165` vs Champion `2,148` (**`+17.0`**)
- `late_wildcard`: `bundle_310_all3` `2,167` vs Champion `2,205` (**`-38.0`**)
- **Summary:** `mean_season_delta = +25.333` net pts (`+0.667` pts/GW, `se_season_hac = 37.444`), full-season HAC **`t = +0.6766`** (`full_season_triggered = False`), `3/3` segment floors **PASS** (`cold_start: -0.333 >= -7.593`, `early_mid: +1.756 >= -3.137`, `late: +0.018 >= -2.787`) -> **`guardrail_passed = True`**.
- Frozen pin verified by `run_s2_filter._verified_selection()` at [development_selection.json](evidence/freeze/development_selection.json) (`pin_sha256` prefix `a350795db191`, [decision.json](evidence/freeze/decision.json)).

## Part C — Untuned `2024-25` (`S-2`) Historical Filter & `K=3` Guardrail

Single untuned look via `run_s2_filter.py` (`1` `S-2` look spent on `bundle_310_all3`):

- **Champion `S-2` rolling bank ([champion_scores.csv](evidence/s2_filter/champion_scores.csv)):** `bundle_292_minutes_goals` scored **`2,320` net points** (`2,336` gross, `16` hits, `38/38` `OPTIMAL`).
- **GW1 admitted prefix parity ([prefix_parity.csv](evidence/s2_filter/prefix_parity.csv)):** Both models cleared `2024-25` GW1 parity (`3,660` rows, `maximum_absolute_component_diff = 0.0`, `solver_forecast_hash_match = True`, `settled_outcome_match = True`).
- **`S-2` `1-GW` Common-State Paired Decision Value ([paired_summary.json](evidence/s2_filter/paired_summary.json) — PASS via ADR 0076 Path 1):**
  - `qualification_path`: **`superiority`** (`s2_filter_gate_passed = True`, `harm_breached = False`)
  - `sum_delta_blend50`: **`+17.650`** (`t_stat_blend50 = +0.6869`)
  - `sum_delta_realized`: **`+6.0`** (`t_stat_realized = +0.2060`)
  - `sum_delta_process`: **`+29.300`** (`18` nonzero blended GWs, `hac_p_sup_blend50 = 0.2494`; supporting `hgw_decayed_blend50 = -11.095`)
- **Tiered Projection Guards ([projection_guards.csv](evidence/s2_filter/projection_guards.csv)):** **`14/14` applicable `PASS`** (`defcon_points_mse` inapplicable on `2024-25`; `minutes_mae = -0.064471`, `bonus_points_mse = -0.004065`, `clean_sheet_points_mse = -0.000133`, `minutes_points_mse = -0.000301`, `points_mse = +0.000305` `95% CI [-0.005638, +0.006248]`).
- **`S-2` `K=3` Multi-Calendar Rolling Guardrail ([guardrail_summary.json](evidence/s2_filter/guardrail_summary.json) — PASS):**
  - `early_wildcard`: `bundle_310_all3` `2,229` vs Champion `2,260` (**`-31.0`**)
  - `mid_wildcard`: `bundle_310_all3` `2,208` vs Champion `2,271` (**`-63.0`**)
  - `late_wildcard`: `bundle_310_all3` `2,271` vs Champion `2,362` (**`-91.0`**)
  - **Summary:** `mean_season_delta = -61.667` net pts (`-1.623` pts/GW, `se_season_hac = 118.724`), full-season HAC **`t = -0.5194`** (above `-1.50` floor; `full_season_triggered = False`), `3/3` segment floors **PASS** (`cold_start: -11.583 >= -24.074`, `early_mid: -2.267 >= -9.946`, `late: +0.982 >= -8.837`) -> **`guardrail_passed = True`**.
- **Complete `S-2` Verdict:** **`historical_filter_passed = True`**.

## Podium Score, Exclusions & Final Disposition

- **ADR 0074 Podium Score (`0.3 * S1_paired_blend50 + 0.7 * S2_paired_blend50`):**
  - `0.3 * (+24.785) + 0.7 * (+17.650) = 7.4355 + 12.3550 =` **`+19.7905`**.
- **Candidate Ledger Dispositions ([candidate_ledger.csv](../candidate-ledger/candidate_ledger.csv)):**
  - **`bundle_310_all3`:** **`historically_qualified`** (`1` `S-2` look spent, blank `revisit_after`).
  - **`bundle_310_goals_bonus`:** **`inconclusive`** (`0` `S-2` looks spent; `p_sup = 0.1182 > 0.10`).
  - **`bundle_310_goals_cameo`:** **`inconclusive`** (`0` `S-2` looks spent; `5 < 6` nonzero GWs and `p_sup = 0.1133 > 0.10`).
  - **`bundle_310_bonus_cameo`:** **`inconclusive`** (`0` `S-2` looks spent; `p_sup = 0.1098 > 0.10`).
  - Constituent `#313` `open` rows (`ext20_t15_k800_g20`, `bps_rule_pure`, `ns_cameo_d85_k2`) remain untouched with `0` `S-2` looks spent (qualification applies strictly to the exact frozen `bundle_310_all3` combination per ADR 0075).
- **Risks & Diagnostics:** While `bundle_310_all3` cleared `1-GW` common-state paired superiority on both seasons (`+24.785` `S-1`, `+17.650` `S-2` Path 1) and passed `K=3` on both seasons, multi-week diagnostics show negative `S-2` `K=3` rolling net points (`-61.667` mean, `t = -0.5194` due to high cross-calendar SE `118.724`) and negative `hgw_decayed` (`-5.968` `S-1`, `-11.095` `S-2`). `models/`, `config/model_selection.json`, and `2026-27` Active Validation remain untouched here pending Ticket `#312`.
