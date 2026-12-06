# ADR 0079: Champion bundle_310_all3 (OOP DEF xG + FPL Rule BPS + Non-Start Cameo EB)

**Status:** Accepted  
**Date:** 2026-12-06  
**Supersedes / Amends:** Replaces `bundle_292_minutes_goals` as Model Champion via [ADR 0078](0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md) `2026-27` transitional operator-approved promotion ([ADR 0070](0070-weekly-planner-selection-and-champion-adoption.md) governs `2027-28+`).

## Context

Wayfinder Map `#310` audited `bundle_292_minutes_goals` across `2025-26` (`S-1`, GW1–38 matched fixtures `n=29,719`; [layer1-audit-and-queue.md](../research/layer1-champion-afk-310/layer1-audit-and-queue.md)) and diagnosed three orthogonal Layer 1 calibration gaps:
1. **Participation (`L1-01`):** `Cameos` (`p_sub_in`) were systematically under-predicted by `-17.0%` at `h=0` (`0.0855` vs `0.1030` actual), inflating appearance and minutes error (`26.329%` matched MSE gap between forecast and oracle participation states).
2. **Bonus (`L1-03`):** Legacy `xbps` weights under-weighted midfielders/defenders and omitted exact 2025/26 FPL BPS scoring rules (`GKP/DEF -4*GC`, `MID/FWD 0*CS`, `12/18/24` goals, `9` assists, `3/6` appearance/60+ thresholds, `6` DEFCON), leaving `xp_bonus` at `18.615%` of Oracle residual MSE share and `top1_awarded_3 = 0.1605`.
3. **Out-of-Position Defender xG (`L1-05`):** Uniform `DEF K=2400` goal-rate shrinkage over-damped high-threat attacking defenders (`ext_20`).

Sequential standalone screening (`14` variants across `L1-01..L1-05`; [standalone-results.md](../research/layer1-champion-afk-310/standalone-results.md)) and predeclared `ADR 0075` complementary bundling (`4` bundles + `9` LOO checks; [bundle-and-qualification.md](../research/layer1-champion-afk-310/bundle-and-qualification.md)) identified **`bundle_310_all3`** as the sole `finalist_eligible` configuration and `historically_qualified` dual-season winner.

## Decision

Freeze and promote **`bundle_310_all3`** ([`models/bundle_310_all3.py`](../../models/bundle_310_all3.py), prototype [`docs/research/candidate-ideation/prototypes/afk310_bundles/prototypes.py`](../research/candidate-ideation/prototypes/afk310_bundles/prototypes.py), reviewed SHA-256 `53f4fcfb474c100ed053c2b8484d7348c6f7ec5b4f1600d4c9137eac805b4b6c`) as `M=1` finalist (`2026-27-m1-bundle-310-all3`) and `2026-27` transitional Confirmed Champion replacing `bundle_292_minutes_goals` under [ADR 0078](0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md).

### Model Specification (`bundle_310_all3` on `Bundle292MinutesGoalsModel`)

Applies three orthogonal causal levers once per `predict(...)` pass (preserving `Oracle` pass-through and zero terminal leakage):
1. **Goals (`L1-05`, `ext20_t15_k800_g20`):** `use_ext20=True, tau_threat=15.0, k_oop=800.0, gamma_oop=0.20` — replaces uniform `DEF K=2400` shrinkage with `k_oop=800.0` and threat-adaptive prior `(1 + gamma_oop * rel_threat)` for defenders with shrunk `threat/90 >= 15.0`.
2. **Participation (`L1-01`, `ns_cameo_d85_k2`):** `use_cameo_eb=True, cameo_decay=0.85, cameo_k=2.0` — availability-gated causal Empirical Bayes `P(sub_in | starts == 0)` keeping `p_start` 100% invariant (`changed_decision_rows == 0` for `p_start`).
3. **Bonus (`L1-03`, `bps_rule_pure`):** `use_bps_rule=True` — computes `xbps` directly from expected events using official 2025/26 FPL BPS weights (`3*p_app + 3*p_60 + {1:12, 2:12, 3:18, 4:24}*g + 9*a + pos<=2*(12*cs - 4*lambda_gc) + 6*dc + 2*sv + misc`) ahead of Plackett-Luce softmax bonus allocation.

## Evidence Summary (`bundle_310_all3` vs `bundle_292_minutes_goals`)

- **ADR 0074 Podium Score:** **`+19.7905`** (`0.3 * (+24.785) + 0.7 * (+17.650)`).
- **Development (`S-1`, `2025-26`, seed `2024-25`):**
  - `1-GW` Common-State Paired: **`+24.785`** `blend50` / **`+21.0`** `realized` / **`+28.570`** `process`, `13` nonzero GWs, `hac_p_sup = 0.0411 <= 0.10`, `15/15` tiered projection guards PASS (`points_mse = -0.000216`, `minutes_mae = -0.045206`, `bonus_points_mse = -0.002818`), `14/14` prefix parity PASS, `inert = False`. Superadditive vs solo sum (`+24.785` vs `+17.975`).
  - `ADR 0075` LOO (`3/3` PASS): `+7.980` (`+6.0` realized) vs `bundle_310_goals_bonus`, `+14.150` (`+10.0` realized) vs `bundle_310_goals_cameo`, `+8.860` (`+7.0` realized) vs `bundle_310_bonus_cameo`; `+15.320` (`+12.0` realized) H2H vs solo `ext20_t15_k800_g20`.
  - `K=3` Rolling Guardrail: **`+97 / +17 / -38`**, mean **`+25.333`** net pts (`t = +0.6766`, `3/3` segment floors PASS).
- **Historical Filter (`S-2`, `2024-25`, seed `2023-24`, untuned, `1` look spent):**
  - `1-GW` Common-State Paired (`ADR 0076` Path 1 `superiority`): **`+17.650`** `blend50` (`t = +0.6869`) / **`+6.0`** `realized` (`t = +0.2060`) / **`+29.300`** `process`, `18` nonzero GWs, `hac_p_sup = 0.2494`, `14/14` applicable guards PASS (`minutes_mae = -0.064471`, `bonus_points_mse = -0.004065`, `points_mse = +0.000305` `95% CI [-0.005638, +0.006248]`), GW1 prefix PASS.
  - `K=3` Rolling Guardrail: **`-31 / -63 / -91`**, mean **`-61.667`** net pts (`t = -0.5194 >= -1.50`, `se_season_hac = 118.724`, `3/3` segment floors PASS) -> `historical_filter_passed = True`.

## Risks & Open Trade-offs

- **Negative `S-2 K=3` & `hgw_decayed`:** Multi-calendar rolling bank in `2024-25` is `-61.667` net pts (`t = -0.5194`) and `hgw_decayed_blend50` is `-5.968` (`S-1`) / `-11.095` (`S-2`), indicating multi-week rollout sensitivity despite single-GW paired superiority.
- **Lifecycle Gate (`ADR 0070` vs `ADR 0078`):** `bundle_292_minutes_goals` was promoted to `Confirmed Champion` for `2026-27` via [ADR 0078](0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md) (PR `#307`, commit `5e84b8e2`), which closed the `2026-27` provisional slate (`podium_sealed = false`). On `2026-12-06`, operator authorized immediate `2026-27` transitional promotion under `ADR 0078` via `2026-27-m1-bundle-310-all3` while retaining continuous live capture (`ADR 0078` §2) for `2027-28 GW1` strict `ADR 0070` validation. See [operator-proposal.md](../research/layer1-champion-afk-310/operator-proposal.md).

## Consequences

- `bundle_310_all3` frozen into `models/bundle_310_all3.py`, registered in `docs/model_name.md`, tested for bit-for-bit prototype parity (`tests/test_bundle_310_all3.py`), and sealed/promoted for `2026-27` under [ADR 0078](0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md).
- Zero edits to `EVALUATOR_REVISION_PATHS` or sealed `data/archive/2026-27/`. `bundle_310_all3` serves as `Confirmed Champion` comparator baseline for subsequent `S-1`/`S-2` research and `2027-28+` strict `ADR 0070` validation.
