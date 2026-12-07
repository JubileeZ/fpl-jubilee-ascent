# ADR 0080: Champion glm_def_l10_sup_k8 (Support-Weighted Schedule-Adjusted Defence GLM)

**Status:** Accepted  
**Date:** 2026-12-07  
**Supersedes / Amends:** Replaces `bundle_310_all3` as Model Champion via [ADR 0078](0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md) `2026-27` transitional operator-approved promotion ([ADR 0070](0070-weekly-planner-selection-and-champion-adoption.md) governs `2027-28+`).

## Context

Schedule-strength bias diagnostics and Stage-1/2 GLM testing on `bundle_310_all3` ([schedule-glm-s1-2025-26.md](../research/schedule-glm-s1-2025-26/schedule-glm-s1-2025-26.md)) established that raw player `xGC/90` over-rates defenders after soft opening schedules (`GW6–18` `p=0.029`). However, unblended `glm_def_l10` (`+19.685` `S-1` blended, `p_sup=0.2315`) discarded `2024-25` priors abruptly at `GW4` (causing `GW4–11` regression `-2.205`) and compressed elite defenses across the season.

Predeclared standalone follow-up **`glm_def_l10_sup_k8`** keeps exact `bundle_310_all3` fallback in `GW1–3` and blends the Ridge Poisson Defence GLM rate (`ridge_lam=10.0`, `l2_club=15.0`) with Champion's effective defensive rate in log space using pre-deadline fixture support `w = n_min / (n_min + 8.0)` (`n_min = min(n_own, n_opp)` completed 2-sided in-season club fixtures), clearing every historical gate on first untuned look (`PR #323`).

## Decision

Freeze and promote **`glm_def_l10_sup_k8`** ([`models/glm_def_l10_sup_k8.py`](../../models/glm_def_l10_sup_k8.py), prototype [`docs/research/candidate-ideation/prototypes/sched_glm_def_sup/prototypes.py`](../research/candidate-ideation/prototypes/sched_glm_def_sup/prototypes.py), reviewed SHA-256 `d3e86d878e23dbfe55942c2e33ded7d8e71fb8a8ab59a0efdb785b72151483ef`) as `M=1` finalist (`2026-27-m1-glm-def-l10-sup-k8`) and `2026-27` transitional Confirmed Champion replacing `bundle_310_all3` under [ADR 0078](0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md).

### Model Specification (`glm_def_l10_sup_k8` on `Bundle310All3Model`)

Preserves `p_start` invariance, `Oracle` pass-through, `GW1–3` exact Champion fallback, and zero terminal leakage:
1. **Causal Club Strength & Player xGC Baseline (`GW4+`, `>= 3` GWs, `>= 200` GKP/DEF rows):** Reconstructs completed 2-sided fixtures `< issue_gw`, fits Ridge Poisson club attack/defense ratings (`l2_club=15.0`), and fits a GKP/DEF Ridge Poisson GLM (`ridge_lam=10.0`) on `expected_goals_conceded` against `log(base_xgc)`, `opp_att`, `own_def`, and `was_home`.
2. **Support-Weighted Log-Rate Blend (`K=8.0`):** Computes `n_min = min(n_own, n_opp)` completed in-season club matches before deadline, `w = n_min / (n_min + 8.0)`, and overrides `per90_goals_conceded` for `GK`/`D` via `clip(exp(w * ln(max(0.05, rate_glm)) + (1 - w) * ln(max(0.05, rate_champ))), 0.15, 4.50)` (downstream updating `xp_clean_sheet`, `xp_conceded`, and Plackett-Luce `xp_bonus`), falling back identically to Champion whenever `n_min <= 0` or GLM abstains.

## Evidence Summary (`glm_def_l10_sup_k8` vs `bundle_310_all3`)

- **ADR 0074 Podium Score:** **`+26.3850`** (`0.3 * (+45.705) + 0.7 * (+18.105)`).
- **Development (`S-1`, `2025-26`, seed `2024-25`):**
  - `1-GW` Common-State Paired: **`+45.705`** `blend50` / **`+65.0`** `realized` / **`+26.410`** `process` (`+32.710` HGW-decayed), `24` nonzero GWs, `hac_p_sup = 0.0396 <= 0.10`, `15/15` projection guards PASS (`points_mse = -0.008066`, `clean_sheet_points_mse = -0.002803`, `conceded_points_mse = -0.000903`, `bonus_points_mse = -0.000056`), `14/14` prefix parity PASS, `inert = False`.
  - `K=3` Rolling Guardrail: **`+4.0 / +55.0 / +127.0`**, mean **`+62.0`** net pts (`t = +1.4969`, `3/3` segment floors PASS).
- **Historical Filter (`S-2`, `2024-25`, seed `2023-24`, untuned, `1` look spent):**
  - `1-GW` Common-State Paired (`ADR 0076` Path 1 `superiority`): **`+18.105`** `blend50` (`t = +0.7117`) / **`+22.0`** `realized` (`t = +0.7280`) / **`+14.210`** `process` (`+18.054` HGW-decayed), `16` nonzero GWs, `14/14` applicable guards PASS (`points_mse = -0.011567` `95% CI [-0.019606, -0.003528]`, `clean_sheet_points_mse = -0.005041`), GW1 prefix PASS.
  - `K=3` Rolling Guardrail: **`+11.0 / +56.0 / -12.0`**, mean **`+18.333`** net pts (`t = +0.6144`, `3/3` segment floors PASS) -> `historical_filter_passed = True`.

## Consequences

- `glm_def_l10_sup_k8` frozen into `models/glm_def_l10_sup_k8.py`, registered in `docs/model_name.md`, tested for bit-for-bit prototype parity (`tests/test_glm_def_l10_sup_k8.py`), and sealed/promoted for `2026-27` under [ADR 0078](0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md).
- Zero edits to `EVALUATOR_REVISION_PATHS` (`243962e5...`) or sealed `data/archive/2026-27/`. `glm_def_l10_sup_k8` serves as `Confirmed Champion` comparator baseline for subsequent `S-1`/`S-2` research and `2027-28+` strict `ADR 0070` validation.
