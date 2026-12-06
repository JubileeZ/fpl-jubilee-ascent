# Layer 1 Standalone S-1 Evaluation & Same-Component Selection — Ticket #313

**Map / Ticket:** Wayfinder Map #310 / Ticket #313 (Run individual Candidate checks and pick same-component winners)  
**Champion Baseline:** `bundle_292_minutes_goals` ([bundle_292_minutes_goals.py](../../../models/bundle_292_minutes_goals.py), SHA-256 `2543223142eebc695176492d6e67cf2d63fd24f1afc6563ab8c244737ab27aa3`; [model_selection.json](../../../config/model_selection.json))  
**Champion S-1 Rolling Bank:** `net_points = 2178` · `anchor_id = opening-anchor-809d4afb3e40c205` · `protocol_hash = f179dbd76395130f01e353e6027abe83cc7b300883cf0b1364d41196b9472936` ([champion_s1_scores.csv](evidence/champion_s1_scores.csv))  
**Evaluation Season:** Development (`S-1`) `2025-26` (seed `2024-25`) · **Historical Filter (`S-2`) Looks Spent:** `0` · **Active Validation (`2026-27`):** Untouched / Sealed

## Sources

- [Frozen Candidate Queue](idea_queue.csv) & [Idea Dossiers](ideas/) (`L1-01` through `L1-05`)
- [Consolidated Standalone Summary CSV](standalone_summary.csv) & [Aggregator Script](summarize_standalone.py)
- [Projection Effects & Non-Inertness Audit Helper](audit_projection_effects.py) & [Standalone Runner](run_standalone_eval.py)
- [Candidate Ledger](../../research/candidate-ledger/candidate_ledger.csv) (14 new rows appended; `0` S-2 looks spent; `0` dead locks)
- Standalone evidence bundles: [`evidence/standalone/<variant>/`](evidence/standalone/) (`paired_summary.json`, `projection_effects.json`, `prefix_parity.csv`, `projection_guards.csv`, `common_state_weekly_scores.csv`, `paired_scores.csv`)
- Head-to-head comparison JSONs: [`evidence/head_to_head/`](evidence/head_to_head/)

## Agent Prompt

Evaluate all 14 frozen Layer 1 grid variants (`L1-01` through `L1-05`) on the `2025-26` (`S-1`) 1-GW Common-State Paired estimand against `bundle_292_minutes_goals` (`0` `S-2` looks spent), verify prefix parity, projection guards, and non-inertness, select same-component winners, and read exact metrics from [standalone_summary.csv](standalone_summary.csv).

## Metric Definitions & Direction

| Metric | Definition / Formula | Direction | Ideal / Benchmark |
|---|---|---|---|
| `sum_delta_blend50` | Sum of GW1–38 `1-GW Common-State Paired` net `0.5 * Realized + 0.5 * Process` score delta vs `bundle_292_minutes_goals` | Higher $\uparrow$ | `>= +10.0` (MPES standalone); `> 0.0` (Bundle Pool) |
| `sum_delta_realized` | Sum of GW1–38 `1-GW Common-State Paired` realized net FPL points delta vs Champion | Higher $\uparrow$ | `>= 0.0` (mandatory non-inferiority) |
| `sum_delta_process` | Sum of GW1–38 `1-GW Common-State Paired` expected/process net points delta vs Champion | Higher $\uparrow$ | `> 0.0` |
| `sum_delta_hgw_decayed_blend50` | Fixed-denominator `0.85^k` multi-week rollout (`hgw_decayed`) `blend50` delta truncated before future wildcards | Higher $\uparrow$ | `> 0.0` |
| `nonzero_delta_gws_blend50` | Count of deadlines (out of 38) with non-zero `blend50` decision delta vs Champion | Higher $\uparrow$ | `>= 6` (standalone) |
| `hac_p_sup_blend50` | One-sided Kendall prewhitened HAC superiority p-value on weekly `blend50` deltas | Lower $\downarrow$ | `<= 0.10` (standalone) |
| `tiered_projection_guards_ok` | ADR 0074 §5 10 Hard Core + 5 Micro-Event Tail non-inferiority guards (`15/15` on `2025-26`) | Pass (`True`) | `15/15 PASS` |
| `points_mse_delta` / `minutes_mae_delta` | Paired cluster-by-GW forecast error delta (`Candidate - Champion`) over leads `h=0..5` | Lower $\downarrow$ | `< 0.0` |
| `max_playable_shift` | Max `|cand_xp - champ_xp|` over Exogenous Playable Pool (`actual_minutes >= 30` or `champ_xp >= 2.0`) | Non-inert (`>= 0.01`) | `>= 0.01` and `changed_decision_rows > 0` |

## Prototype Review & Static Audit Summary

All 5 prototype modules subclassed `Bundle292MinutesGoalsModel`, passed `smoke.py --audit_only` (`0` issues), passed `uv run ruff check`, and cleared the **ADR 0068 Dual-Axis Review Gate** (`Reviewer A: Spec & Math Integrity = PASS`, `Reviewer B: Standards & Architecture = PASS`):

| Idea ID | Component Group | Prototype Module | Reviewed SHA-256 | `smoke.py` / `ruff` / Dual Review |
|---|---|---|---|---|
| `L1-01` | `participation` | [`afk310_nonstart_cameo_eb/prototypes.py`](../candidate-ideation/prototypes/afk310_nonstart_cameo_eb/prototypes.py) | `87e2995000d65fc51974e80e68c91302d4128686a2bbe28a5430ac005714a8ed` | `PASS` / `PASS` / `PASS` & `PASS` |
| `L1-02` | `goals` | [`afk310_ext38_norm_pos_xg/prototypes.py`](../candidate-ideation/prototypes/afk310_ext38_norm_pos_xg/prototypes.py) | `68fc7db0e91a1a73e2b87ef38257b8af94e1db87cab0ea6a2c578443df646440` | `PASS` / `PASS` / `PASS` & `PASS` |
| `L1-03` | `bonus` | [`afk310_fpl_bps_rule_res/prototypes.py`](../candidate-ideation/prototypes/afk310_fpl_bps_rule_res/prototypes.py) | `ed8fae7f7b9fdb98129e2c3012fe7608b366a4d5dd0e202514f46dbb753c01cf` | `PASS` / `PASS` / `PASS` & `PASS` |
| `L1-04` | `participation` | [`afk310_m1_gkp_soft/prototypes.py`](../candidate-ideation/prototypes/afk310_m1_gkp_soft/prototypes.py) | `b8e7aae47163d4c3f266667fc4226ed69814ca7e4604d290654999a897713cb9` | `PASS` / `PASS` / `PASS` & `PASS` |
| `L1-05` | `goals` | [`afk310_ext20_oop_def_xg/prototypes.py`](../candidate-ideation/prototypes/afk310_ext20_oop_def_xg/prototypes.py) | `c83d72b779907808fc956ff66518f84215644091f9b6a6af03f2863904f1a9da` | `PASS` / `PASS` / `PASS` & `PASS` |

## Complete Standalone S-1 Results (All 14 Variants)

Every variant cleared **14/14** GW1–7 admitted prefix parity checks (`maximum_absolute_component_diff == 0.0`, `solver_forecast_hash_match == True`, `settled_outcome_match == True`), **15/15** tiered projection guards, and **non-inertness** (`inert = False`).

| Idea | Group | Variant | `blend50` | `realized` | `process` | `hgw_b50` | NZ GWs | `p_sup` | Guards | `pts_mse` | `mins_mae` | `max_play_shift` | Gate / Disposition |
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

## Same-Component Head-to-Head Selection (`compare_development_arms.py`)

| Component Group | Pairwise Comparison | `sum_delta_blend50` | `sum_delta_realized` | `sum_delta_process` | `p_sup` | Selected Winner |
|---|---|---|---|---|---|---|
| `participation` | `ns_cameo_d90_k4` vs `ns_cameo_d85_k2` | `0.000` | `0.0` | `0.000` | `1.0000` | **`ns_cameo_d85_k2`** (tie on `blend50` & `realized`; best `points_mse` `+0.006211`, best `minutes_mae` `-0.045206`, name tie-break) |
| `participation` | `ns_cameo_d88_k3` vs `ns_cameo_d85_k2` | `0.000` | `0.0` | `0.000` | `1.0000` | (`ns_cameo_d85_k2`) |
| `participation` | `ns_cameo_d90_k4` vs `m1_gkp_soft_w35` | `+2.650` | `+3.0` | `+2.300` | `0.1046` | (`L1-01` dominates `L1-04` on `Bundle292`) |
| `goals` | `ext20_t15_k800_g20` vs `ext20_t18_k800_g25` | `+1.340` | `+2.0` | `+0.680` | `0.1542` | **`ext20_t15_k800_g20`** (`+9.465` vs `+8.125`) |
| `goals` | `ext20_t15_k800_g20` vs `ext38_norm_k16_8_8` | `+9.830` | `+7.0` | `+12.660` | `0.1009` | (`L1-05` dominates `L1-02`) |
| `bonus` | `bps_rule_pure` vs `bps_rule_res_k1200` | `+6.245` | `-3.0` | `+15.490` | `0.3619` | **`bps_rule_pure`** (`+7.340` vs `+1.095` `blend50`) |
| `bonus` | `bps_rule_pure` vs `bps_rule_cres_a25` | `+8.585` | `+5.0` | `+12.170` | `0.1549` | (`bps_rule_pure` beats `cres_a25`) |

## Key Diagnostic Findings & Disposition Rationale

1. **`L1-01` (`nonstart_cameo_eb`) — Bundle Pool Eligible (`3/3`), `p_start` 100% Invariant:** Verified `changed_decision_rows == 0` for `p_start` across all 3 variants while updating `p_sub_in` (`20,168` decision rows) and `p_dnp` (`20,171` decision rows), improving `minutes_mae` by `-0.0452` (`ns_cameo_d85_k2`) to `-0.0395` (`ns_cameo_d90_k4`) and yielding `+1.170` `blend50` / `+2.0` `realized`.
2. **`L1-02` (`ext38_norm_pos_xg`) — `inconclusive` (`0/3`), No Dead Lock:** Normalization reduced `points_mse` (`-0.001104`) and `goals_points_mse` (`-0.000533`), confirming the forecast-calibration improvement, yet MILP decision deltas were slightly negative (`-0.365` to `-1.885` `blend50`, `p_sup >= 0.5285`, `realized >= 0.0`) with `15/15` guards PASS.
3. **`L1-03` (`fpl_bps_rule_res`) — Bundle Pool Eligible (`2/3`), Strongest Calibration Gain:** `bps_rule_pure` cut `points_mse` by `-0.006048` (`95% CI upper = -0.003421 < 0`) and `bonus_points_mse` by `-0.002892`, delivering `+7.340` `blend50` / `+6.0` `realized` / `+8.680` `process` across `11` nonzero GWs (`p_sup = 0.2709`). Uncentered residual `bps_rule_res_k1200` also entered the Bundle Pool (`+1.095` `blend50` / `+9.0` `realized`, `13` nonzero GWs) while centered `bps_rule_cres_a25` was `inconclusive` (`-1.245` / `+1.0`).
4. **`L1-04` (`m1_gkp_soft` on `Bundle292`) — `inconclusive` (`0/2`):** Soft club GKP hierarchy cut `minutes_mae` (`-0.188` / `-0.224`) and cleared `15/15` guards, but yielded `-1.480` `blend50` / `-1.0` `realized` (`p_sup = 0.8458`) when paired with `Bundle292`'s `decay=0.70` start probabilities.
5. **`L1-05` (`ext20_oop_def_xg` on `Bundle292`) — Bundle Pool Eligible (`2/3`), Strongest Single Contender:** `ext20_t15_k800_g20` delivered `+9.465` `blend50` / `+9.0` `realized` / `+9.930` `process` (`p_sup = 0.1404`, `15/15` guards PASS), narrowly below standalone `MPES = 10.0`. `ext20_t18_k800_g25` also entered the Bundle Pool (`+8.125` / `+7.0`).

## Roster Advancing to Ticket #314 (Complementary Bundling)

- **Standalone `finalist_eligible` (`MPES >= +10.0`, `nonzero_gws >= 6`, `p_sup <= 0.10`, `realized >= 0.0`, `15/15` guards):** `0` variants.
- **ADR 0075 `bundle_pool_eligible` (`7` variants across `3` orthogonal component groups, `0` `S-2` looks spent):**
  - **`participation` (`L1-01`):** `ns_cameo_d85_k2` (**component winner**, `+1.170` `blend50` / `+2.0` `realized`), plus `ns_cameo_d88_k3` (`+1.170` / `+2.0`) and `ns_cameo_d90_k4` (`+1.170` / `+2.0`).
  - **`goals` (`L1-05`):** `ext20_t15_k800_g20` (**component winner**, `+9.465` `blend50` / `+9.0` `realized`), plus `ext20_t18_k800_g25` (`+8.125` / `+7.0`).
  - **`bonus` (`L1-03`):** `bps_rule_pure` (**component winner**, `+7.340` `blend50` / `+6.0` `realized`), plus `bps_rule_res_k1200` (`+1.095` / `+9.0`).
- **Primary #314 Complementary Bundle Trio:** `ns_cameo_d85_k2` (`participation`) + `ext20_t15_k800_g20` (`goals`) + `bps_rule_pure` (`bonus`), with pairwise and leave-one-out (`LOO`) subsets evaluated sequentially under ADR 0074/0075.
