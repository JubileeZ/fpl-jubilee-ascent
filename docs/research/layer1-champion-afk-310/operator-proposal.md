# Operator Decision Proposal — Layer 1 Candidate Search (`bundle_310_all3`)

**Map / Ticket:** Wayfinder Map `#310` / Ticket `#312`  
**Status:** Awaiting Human Operator Decision (`Status: Proposed` in [ADR 0079](../../adr/0079-champion-bundle-310-all3.md))  
**Date:** `2026-12-06`

---

## 1. Pinned Baseline & Governance Boundary

- **Baseline HEAD:** `e70a2b47ed806b22735a1b9651ca1f6ecf30297f`
- **Pinned Champion:** `bundle_292_minutes_goals` ([`models/bundle_292_minutes_goals.py`](../../../models/bundle_292_minutes_goals.py), SHA-256 `2543223142eebc695176492d6e67cf2d63fd24f1afc6563ab8c244737ab27aa3`)
- **Production Selection State ([`config/model_selection.json`](../../../config/model_selection.json)):**
  - `champion = "bundle_292_minutes_goals"`
  - `candidates = []`
  - `promotion_status = "provisional"`
  - `provisional_active = null`, `podium_frozen_season = null`, `podium_sealed = false`
- **Active Transitional Adoption Receipt ([`config/model_selection.adoption.json`](../../../config/model_selection.adoption.json)):**
  - `promotion_mode = "transitional_2026_27_operator_approval"` ([ADR 0078](../../adr/0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md), PR `#306` / commit `5e84b8e2`)
  - `season = "2026-27"`, `slate_id = "2026-27-m1-bundle-292-minutes-goals"`, `former_champion = "def_xg_shrink_challenger"`
- **Boundary Confirmation:** Across `#311`, `#313`, `#314`, and this proposal (`#312`), `models/`, `config/`, and Active Validation (`2026-27`, `data/archive/2026-27/`) remained strictly untouched and sealed (`ADR 0069`).

---

## 2. Consolidated Development (`S-1`, `2025-26`) Standalone, Bundle & LOO Summary

### A. Causal Audit & Queue Design (`#311`)
From [layer1-audit-and-queue.md](layer1-audit-and-queue.md) and [champion_audit_results.json](champion_audit_results.json) (`sha256: 53c8b3a476097cd458dfc2023b4051a26a3d523f5191fe0003c106acfe89fbbb`):
- Fixing participation states/minutes alone cut matched `2025-26` Champion MSE by **`26.329%`** (`3.747868 -> 2.761107`, `n=29,719`).
- Three primary Layer 1 error sources were frozen into [idea_queue.csv](idea_queue.csv) (`5` ideas, `14` variants, `0` `S-2` looks spent, `ConfirmationRegistry` dead-lock checked against 147 rows of [candidate_ledger.csv](../candidate-ledger/candidate_ledger.csv)):
  1. `L1-01` (`participation`): compressed cameo probabilities (`0.0855 vs 0.1030` actual at `h=0`) -> [`ideas/L1-01-nonstart-cameo-eb.md`](ideas/L1-01-nonstart-cameo-eb.md).
  2. `L1-02` (`goals`): band-0 double exposure penalty in `EXT-38` and FWD `(60,90]` xG over-prediction (`0.40603 vs 0.36175` xG) -> [`ideas/L1-02-ext38-norm-pos-xg.md`](ideas/L1-02-ext38-norm-pos-xg.md).
  3. `L1-03` (`bonus`): outdated BPS weights inflating GKP/FWD (`xp_bonus` `18.615%` Oracle MSE share, `top1_awarded_3 = 0.1605`) -> [`ideas/L1-03-fpl-bps-rule-res.md`](ideas/L1-03-fpl-bps-rule-res.md).
  4. `L1-04` (`participation`): soft GKP #1/#2 allocation (`open` Row 139 re-tested on `Bundle292`) -> [`ideas/L1-04-m1-gkp-soft.md`](ideas/L1-04-m1-gkp-soft.md).
  5. `L1-05` (`goals`): threat-adaptive OOP defender xG shrinkage (`open` Row 109 re-tested on `Bundle292`) -> [`ideas/L1-05-ext20-oop-def-xg.md`](ideas/L1-05-ext20-oop-def-xg.md).

### B. Complete Standalone `S-1` Results (`14` Variants, `#313`)
All 14 variants passed `smoke.py --audit_only`, `ruff check`, **ADR 0068 Dual-Axis Review** (`Reviewer A = PASS`, `Reviewer B = PASS`), **14/14** GW1–7 prefix parity checks, **15/15** tiered projection guards, and non-inertness (`inert = False`). Companion sources: [standalone-results.md](standalone-results.md), [standalone_summary.csv](standalone_summary.csv), per-variant folders [`evidence/standalone/<variant>/`](evidence/standalone/), and pairwise JSONs [`evidence/head_to_head/`](evidence/head_to_head/).

| Idea | Group | Variant | `blend50` | `realized` | `process` | `hgw_b50` | NZ GWs | `p_sup` | Guards | `pts_mse` | `mins_mae` | `max_play_shift` | Disposition |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `L1-01` | `participation` | **`ns_cameo_d85_k2`** | **`+1.170`** | **`+2.0`** | `+0.340` | `+1.161` | `2` | `0.2393` | `15/15` | `+0.006211` | `-0.045206` | `0.6917` | `bundle_pool_eligible` (**Winner**) |
| `L1-01` | `participation` | `ns_cameo_d88_k3` | `+1.170` | `+2.0` | `+0.340` | `+1.161` | `2` | `0.2393` | `15/15` | `+0.008352` | `-0.041758` | `0.7364` | `bundle_pool_eligible` |
| `L1-01` | `participation` | `ns_cameo_d90_k4` | `+1.170` | `+2.0` | `+0.340` | `+2.461` | `2` | `0.2393` | `15/15` | `+0.009874` | `-0.039462` | `0.7644` | `bundle_pool_eligible` |
| `L1-02` | `goals` | `ext38_norm_k16_8_8` | `-0.365` | `+2.0` | `-2.730` | `-1.014` | `5` | `0.5285` | `15/15` | `-0.001104` | `+0.000000` | `0.4371` | `reject` (`inconclusive`) |
| `L1-02` | `goals` | `ext38_norm_k16_10_12` | `-1.885` | `0.0` | `-3.770` | `-4.908` | `4` | `0.6522` | `15/15` | `-0.001095` | `+0.000000` | `0.4358` | `reject` (`inconclusive`) |
| `L1-02` | `goals` | `ext38_norm_k16_12_16` | `-1.885` | `0.0` | `-3.770` | `-7.162` | `4` | `0.6522` | `15/15` | `-0.001020` | `+0.000000` | `0.4331` | `reject` (`inconclusive`) |
| `L1-03` | `bonus` | **`bps_rule_pure`** | **`+7.340`** | **`+6.0`** | `+8.680` | `-14.607` | `11` | `0.2709` | `15/15` | `-0.006048` | `+0.000000` | `0.8451` | `bundle_pool_eligible` (**Winner**) |
| `L1-03` | `bonus` | `bps_rule_cres_a25` | `-1.245` | `+1.0` | `-3.490` | `-9.865` | `9` | `0.5505` | `15/15` | `-0.006352` | `+0.000000` | `0.8319` | `reject` (`inconclusive`) |
| `L1-03` | `bonus` | `bps_rule_res_k1200` | `+1.095` | `+9.0` | `-6.810` | `+4.512` | `13` | `0.4741` | `15/15` | `-0.005445` | `+0.000000` | `1.3789` | `bundle_pool_eligible` |
| `L1-04` | `participation` | `m1_gkp_soft_w35` | `-1.480` | `-1.0` | `-1.960` | `-1.668` | `1` | `0.8458` | `15/15` | `+0.003137` | `-0.187893` | `3.2886` | `reject` (`inconclusive`) |
| `L1-04` | `participation` | `m1_gkp_soft_w50` | `-1.480` | `-1.0` | `-1.960` | `-2.142` | `1` | `0.8458` | `15/15` | `+0.005903` | `-0.224489` | `3.2886` | `reject` (`inconclusive`) |
| `L1-05` | `goals` | `ext20_t15_k1200_g20` | `+0.605` | `-1.0` | `+2.210` | `-4.897` | `2` | `0.3508` | `15/15` | `+0.000107` | `+0.000000` | `0.3418` | `reject` (`inconclusive`) |
| `L1-05` | `goals` | **`ext20_t15_k800_g20`** | **`+9.465`** | **`+9.0`** | `+9.930` | `+0.060` | `3` | `0.1404` | `15/15` | `+0.000179` | `+0.000000` | `0.4867` | `bundle_pool_eligible` (**Winner**) |
| `L1-05` | `goals` | `ext20_t18_k800_g25` | `+8.125` | `+7.0` | `+9.250` | `+1.894` | `2` | `0.1784` | `15/15` | `+0.000116` | `+0.000000` | `0.5100` | `bundle_pool_eligible` |

### C. Complementary Bundle & Leave-One-Out (`LOO`) Summary (`#314`)
Predeclared under [registered_batch.json](evidence/bundles/registered_batch.json) (`0` `S-2` looks spent during bundling) and reported in [bundle-and-qualification.md](bundle-and-qualification.md). Companion files: [`evidence/bundles/all_bundles_summary/`](evidence/bundles/all_bundles_summary/) (`summary.json`, `paired_summary.json`, `guard_margins.json`, `prefix_parity.csv`, `projection_guards.csv`), per-bundle folders [`evidence/bundles/<bundle>/`](evidence/bundles/), and LOO JSONs [`evidence/bundles/loo/`](evidence/bundles/loo/).

| Bundle | Active Levers | `blend50` | `realized` | `process` | `hgw_b50` | NZ GWs | `p_sup` | Guards | `pts_mse` | `mins_mae` | S-1 Gate / Disposition |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **`bundle_310_all3`** | `ext20 + bps + cameo` | **`+24.785`** | **`+21.0`** | **`+28.570`** | `-5.968` | **`13`** | **`0.0411`** | `15/15` | `-0.000216` | `-0.045206` | **`finalist_eligible`** (`historically_qualified`) |
| `bundle_310_goals_bonus` | `ext20 + bps` | `+16.805` | `+15.0` | `+18.610` | `-13.326` | `14` | `0.1182` | `15/15` | `-0.005868` | `+0.000000` | `reject` (`inconclusive`, `p_sup > 0.10`) |
| `bundle_310_goals_cameo` | `ext20 + cameo` | `+10.635` | `+11.0` | `+10.270` | `+3.378` | `5` | `0.1133` | `15/15` | `+0.006390` | `-0.045206` | `reject` (`inconclusive`, `5 < 6` GWs) |
| `bundle_310_bonus_cameo` | `bps + cameo` | `+15.925` | `+14.0` | `+17.850` | `-10.136` | `11` | `0.1098` | `15/15` | `-0.000396` | `-0.045206` | `reject` (`inconclusive`, `p_sup > 0.10`) |

All **`9`** predeclared LOO checks passed strictly (`sum_delta_blend50 > 0.0`, `sum_delta_realized >= 0.0`):
- **`bundle_310_all3` LOO (`3/3` PASS):**
  - vs `bundle_310_goals_bonus` (drop `ns_cameo_d85_k2`): **`+7.980`** `blend50` / **`+6.0`** `realized` / `+9.960` `process` (`4` NZ GWs, `p_sup=0.3266`) — [`all3_vs_goals_bonus.json`](evidence/bundles/loo/all3_vs_goals_bonus.json)
  - vs `bundle_310_goals_cameo` (drop `bps_rule_pure`): **`+14.150`** `blend50` / **`+10.0`** `realized` / `+18.300` `process` (`10` NZ GWs, `p_sup=0.1383`) — [`all3_vs_goals_cameo.json`](evidence/bundles/loo/all3_vs_goals_cameo.json)
  - vs `bundle_310_bonus_cameo` (drop `ext20_t15_k800_g20`): **`+8.860`** `blend50` / **`+7.0`** `realized` / `+10.720` `process` (`4` NZ GWs, `p_sup=0.1568`) — [`all3_vs_bonus_cameo.json`](evidence/bundles/loo/all3_vs_bonus_cameo.json)
- **2-Member LOO (`6/6` PASS):**
  - `goals_bonus` vs `ext20`: `+7.340` / `+6.0` ([`goals_bonus_vs_ext20.json`](evidence/bundles/loo/goals_bonus_vs_ext20.json)); vs `bps`: `+9.465` / `+9.0` ([`goals_bonus_vs_bps.json`](evidence/bundles/loo/goals_bonus_vs_bps.json))
  - `goals_cameo` vs `ext20`: `+1.170` / `+2.0` ([`goals_cameo_vs_ext20.json`](evidence/bundles/loo/goals_cameo_vs_ext20.json)); vs `cameo`: `+9.465` / `+9.0` ([`goals_cameo_vs_cameo.json`](evidence/bundles/loo/goals_cameo_vs_cameo.json))
  - `bonus_cameo` vs `bps`: `+8.585` / `+8.0` ([`bonus_cameo_vs_bps.json`](evidence/bundles/loo/bonus_cameo_vs_bps.json)); vs `cameo`: `+14.755` / `+12.0` ([`bonus_cameo_vs_cameo.json`](evidence/bundles/loo/bonus_cameo_vs_cameo.json))
- **Best-Solo Head-to-Head:** `bundle_310_all3` vs `ext20_t15_k800_g20`: **`+15.320`** `blend50` / **`+12.0`** `realized` / `+18.640` `process` (`10` NZ GWs, `p_sup=0.1195`) — [`all3_vs_ext20.json`](evidence/bundles/loo/all3_vs_ext20.json).

---

## 3. Complete Two-Season Qualification Summary — `bundle_310_all3`

- **Prototype Source & SHA-256:** [`docs/research/candidate-ideation/prototypes/afk310_bundles/prototypes.py`](../candidate-ideation/prototypes/afk310_bundles/prototypes.py) (`53f4fcfb474c100ed053c2b8484d7348c6f7ec5b4f1600d4c9137eac805b4b6c`)
- **Parameters:** `use_ext20=True, tau_threat=15.0, k_oop=800.0, gamma_oop=0.2, use_bps_rule=True, use_cameo_eb=True, cameo_decay=0.85, cameo_k=2.0` ([`development_selection.json`](evidence/freeze/development_selection.json))
- **ADR 0074 Podium Score:** `0.3 * (+24.785) + 0.7 * (+17.650) = 7.4355 + 12.3550 =` **`+19.7905`**
- **Candidate Ledger Status ([`candidate_ledger.csv`](../candidate-ledger/candidate_ledger.csv)):** `historically_qualified` (`1` `S-2` look spent; constituent `#313` rows keep `0` `S-2` looks spent per `ADR 0075`)

| Qualification Stage | Season / Protocol | Headline Result | Supporting Checks | Evidence Source |
|---|---|---|---|---|
| **S-1 `1-GW` Paired** | `2025-26` (seed `2024-25`, ADR 0074) | **`+24.785`** `blend50` / **`+21.0`** `realized` / **`+28.570`** `process` | `13` NZ GWs, `p_sup = 0.0411 <= 0.10`, `15/15` guards PASS, `14/14` prefix parity PASS, `inert = False` | [`evidence/bundles/bundle_310_all3/paired_summary.json`](evidence/bundles/bundle_310_all3/paired_summary.json) |
| **S-1 LOO** | `2025-26` (ADR 0075) | **`+7.980 / +14.150 / +8.860`** `blend50` | Realized deltas `+6.0 / +10.0 / +7.0`; `+15.320` H2H vs solo `ext20_t15_k800_g20` | [`evidence/bundles/loo/`](evidence/bundles/loo/) |
| **S-1 `K=3` Rolling** | `2025-26` (`early/mid/late_wildcard`) | **`+97 / +17 / -38`**, mean **`+25.333`** net pts (`+0.667`/GW) | HAC `t = +0.6766` (`se_season_hac = 37.444`), `3/3` segs PASS (`cold_start -0.333 >= -7.593`, `early_mid +1.756 >= -3.137`, `late +0.018 >= -2.787`) | [`evidence/freeze/s1_k3_verify/guardrail_summary.json`](evidence/freeze/s1_k3_verify/guardrail_summary.json) |
| **S-2 `1-GW` Paired** | `2024-25` untuned (`1` look, ADR 0076 Path 1) | **`superiority` PASS:** **`+17.650`** `blend50` (`t=+0.6869`) / **`+6.0`** `realized` (`t=+0.2060`) / **`+29.300`** `process` | `18` NZ GWs, `p_sup = 0.2494`, `14/14` applicable guards PASS (`defcon` N/A on `2024-25`), GW1 prefix PASS (`3,660` rows) | [`evidence/s2_filter/paired_summary.json`](evidence/s2_filter/paired_summary.json) |
| **S-2 `K=3` Rolling** | `2024-25` (`early/mid/late_wildcard`) | **`-31 / -63 / -91`**, mean **`-61.667`** net pts (`-1.623`/GW) | HAC `t = -0.5194 >= -1.50` (`se_season_hac = 118.724`), `3/3` segs PASS (`cold_start -11.583 >= -24.074`, `early_mid -2.267 >= -9.946`, `late +0.982 >= -8.837`) | [`evidence/s2_filter/guardrail_summary.json`](evidence/s2_filter/guardrail_summary.json) |

---

## 4. Honest Benefits vs Risks & Harms Analysis

### Benefits
1. **Dual-Season `1-GW` Common-State Paired Superiority:** Beats `bundle_292_minutes_goals` positively on both `S-1` (`+24.785` `blend50`, `p_sup=0.0411`) and untuned `S-2` (`+17.650` `blend50`, `+6.0` `realized`, `+29.300` `process`, clearing ADR 0076 Path 1 `superiority` without needing Path 2).
2. **Superadditive Causal Synergy Across 3 Orthogonal Layers:** Combining `ext20_t15_k800_g20` (`+9.465`), `bps_rule_pure` (`+7.340`), and `ns_cameo_d85_k2` (`+1.170`) delivers `+24.785` on `S-1` vs `+17.975` additive solo sum (`+6.810` synergy), and every LOO removal degrades performance materially (`-7.980` to `-14.150`).
3. **Consistent Forecast Calibration Improvements:** Improves `bonus_points_mse` on both seasons (`-0.002818` `S-1` bundle / `-0.002892` solo `bps_rule_pure`; `-0.004065` `S-2`) and `minutes_mae` on both seasons (`-0.045206` `S-1`; `-0.064471` `S-2`) while removing stale pre-2025/26 BPS bias and cameo under-prediction.
4. **100% Guard & Prefix Integrity:** Passes `15/15` tiered projection guards on `S-1`, `14/14` applicable guards on `S-2`, `14/14` `S-1` prefix checks, and `1/1` `S-2` GW1 prefix check.

### Risks & Harms
1. **Negative `S-2` `K=3` Rolling Net Points (`-61.667` Mean):** Across all 3 `2024-25` non-GW4-WC calendars, `bundle_310_all3` trails `bundle_292_minutes_goals` (`-31` `early_wildcard`, `-63` `mid_wildcard`, `-91` `late_wildcard`). The `K=3` guardrail still passes because cross-calendar HAC SE is wide (`118.724`, `t = -0.5194 >= -1.50`) and all 3 segment floors hold (`cold_start -11.583 >= -24.074`), meaning single-GW superiority did not translate into higher multi-calendar rolling bank in `2024-25`.
2. **Negative `hgw_decayed` Multi-Week Rollouts:** Diagnostic `hgw_decayed_blend50` is negative on both seasons (`-5.968` on `S-1`, `-11.095` on `S-2`, driven by realized `-10.723` `S-1` and `-21.429` `S-2`), showing sensitivity over multi-GW fixed-horizon rollouts even when 1-GW transfer choices improve (`+24.785` / `+17.650`).
3. **Marginal `S-2` `points_mse` Uptick (`+0.000305`):** Overall `S-2` `points_mse` is `+0.000305` (`95% CI [-0.005638, +0.006248]`, easily inside the `0.206301` guard margin, though not strictly improved vs `-0.000216` on `S-1`), driven by `ns_cameo_d85_k2`'s cameo trade-off (`goals_points_mse +0.000058`, `assists_points_mse +0.000034` on `S-2`).
4. **Active `2026-27` `ADR 0078` Transition Context:** `bundle_292_minutes_goals` was only just promoted to `Confirmed Champion` on `2026-27` via `ADR 0078` transitional PR `#306` (`5e84b8e2`) because `2026-27 GW1–10` lack pre-deadline empirical receipts for formal `ADR 0070` live confirmation. Under `ADR 0078` §1 rule 3, transitional promotion requires `base.podium_sealed == True` and non-empty `provisional_active` (currently `false` / `null` after PR `#306` closed the slate), and `ADR 0078` expires permanently on `2027-28+` where strict `ADR 0070` `GW15`/`GW30`/`GW38` `empirical_admission=True` confirmation governs.

---

## 5. Human Queue Options & Required Operator Decisions

### Option A (Recommended): Freeze `bundle_310_all3` into `models/`, Accept ADR `0079`, and Seal/Enqueue for `2027-28 GW1` Strict `ADR 0070` Confirmation
- **Why recommended:** Respects both the strong two-season `1-GW` superiority (`+19.7905` Podium) and the negative `S-2 K=3` (`-61.667`) / `hgw_decayed` (`-11.095`) multi-week warning by **not** bypassing live confirmation in `2026-27`. Keeps `bundle_292_minutes_goals` stable as `Confirmed Champion` for the rest of `2026-27` while `validation-collector.yml` captures continuous empirical receipts (`ADR 0078` §2), and positions `bundle_310_all3` as the frozen `M=1` finalist ready for `2027-28 GW1` strict `ADR 0070` confirmation (`GW15`/`GW30`/`GW38`).
- **Required Operator Approvals & Exact Commands:**
  1. **Authorize implementation & ADR acceptance:** Freeze `bundle_310_all3` from [`afk310_bundles/prototypes.py`](../candidate-ideation/prototypes/afk310_bundles/prototypes.py) into `models/bundle_310_all3.py`, register it in [`docs/model_name.md`](../../model_name.md) and `tests/test_bundle_310_all3.py`, and set [`docs/adr/0079-champion-bundle-310-all3.md`](../../adr/0079-champion-bundle-310-all3.md) `Status: Accepted` (with `2027-28` confirmation target).
  2. **Verify suite & seal slate (`M=1`) for `2027-28` (`ADR 0070` / `ADR 0071`):**
     ```bash
     bash tests/verify.sh
     uv run python -m commands.manage_champion_adoption production-preflight
     uv run python -m commands.produce_validation_evidence freeze \
       --slate-id 2027-28-m1-bundle-310-all3 \
       --models bundle_310_all3 \
       --development-selections docs/research/layer1-champion-afk-310/evidence/freeze/development_selection.json
     uv run python -m commands.produce_validation_evidence bootstrap-s1-baseline
     ```
     *(After `verify-slate-freeze-pr` seals the `2027-28` slate on `main`, `validation-collector.yml` runs `collect` -> `replay` -> `scorecard`, and `commands.manage_champion_adoption enqueue-pass` / `prepare-adoption-pr` / `verify-adoption-pr` / `execute-protected-merge` execute upon an empirical `GW15`/`GW30`/`GW38` `pass` with Environment `champion-adoption-approval`.)*

### Option B: Freeze `bundle_310_all3`, Accept ADR `0079`, and Pursue `2026-27` Transitional `ADR 0078` Promotion Now
- **When to choose:** Only if the operator explicitly prioritizes the `+24.785` (`S-1`) / `+17.650` (`S-2`) `1-GW` paired gain and `bonus_points_mse` / `minutes_mae` improvements immediately in `2026-27`, accepting the `-61.667` `S-2 K=3` and `-11.095` `hgw_decayed` multi-week risks without waiting for `2027-28` live confirmation.
- **Required Operator Approvals & Exact Commands:**
  1. Same code freeze (`models/bundle_310_all3.py`, `docs/model_name.md`, `tests/test_bundle_310_all3.py`, `ADR 0079`).
  2. Two-step `2026-27` slate cycle required by `ADR 0078` §1 (because PR `#306` set `podium_sealed=false` and `provisional_active=null`): first open & merge a `verify-slate-freeze-pr` setting `provisional_active = "bundle_310_all3"` (`podium_sealed=true`, `podium_frozen_season="2026-27"`), then open & approve a 2-file `verify-transitional-promotion-pr` (`config/model_selection.json`, `config/model_selection.adoption.json`) with `promotion_mode = "transitional_2026_27_operator_approval"` and `approval_reference` on `2026-27`. *(Or, for local manual bundle adoption when an empirical `pass` / `complete` evidence bundle is retained: `uv run python -m commands.evaluate_model_promotion --adopt <bundle.json> --approval_ref "<ref>" --expected_champion "bundle_292_minutes_goals" --bundle_hash "<sha256>"` per [operator-workflow.md](../../testing/operator-workflow.md).)*

### Option C: Hold `bundle_292_minutes_goals` With No Code Freeze or Promotion
- **When to choose:** If the operator treats `-61.667` `S-2 K=3` rolling net points and negative `hgw_decayed` (`-5.968` `S-1`, `-11.095` `S-2`) as blockers against freezing `bundle_310_all3` as the `M=1` finalist.
- **Action:** Leave `models/` and `config/` untouched, leave `ADR 0079` `Proposed` (or `Superseded`), retain `bundle_310_all3` as a `historically_qualified` benchmark (`+19.7905` Podium) in [candidate_ledger.csv](../candidate-ledger/candidate_ledger.csv), and launch follow-on Layer 1/2/3 search targeting multi-week rollout (`hgw_decayed`) and `S-2 K=3` robustness.
