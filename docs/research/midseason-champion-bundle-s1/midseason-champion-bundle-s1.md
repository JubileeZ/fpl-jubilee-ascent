# Mid-Season Champion Upgrade Screen (`S-1` `2025-26`)

**Date:** `2026-12-31` · **Map:** [Mid-Season Champion Upgrade](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/476) · **Champion baseline:** `glm_def_l10_sup_k8` (`38/38`, `total_net=2173`, `anchor_id=opening-anchor-809d4afb3e40c205`)

**Verdict:** `inconclusive` / no promotion. **`0/14`** certified `ADR 0074` `S-1` paired MILP runs (`10` standalone + `4` `ADR 0075` micro-bundles) cleared `S-1` Dev Gate (`blend50 >= +10.0`, `>= 6` nonzero GWs, `p_sup <= 0.10`, `realized >= 0.0`, `15/15` guards). Retain `glm_def_l10_sup_k8`. **`0` `S-2` (`2024-25`) looks spent.** `2026-27` (`S`) strictly sealed.

## Scope & Provenance

- **Data:** `S-1` (`2025-26`), seed `2024-25`, `config/dev_mirror_2025_26_manifest.json` (GW1–7 `vaastav` prefix; 6 missing ADR 0086 cols zero-filled; GW8–38 archive carries all 8 audited ADR 0086 cols, `adr86_active_gws=31/38`).
- **Compute:** `4` physical cores / `16 GiB` RAM → `serial-safe` (`max_concurrent_runs=1`), BLAS=1, HiGHS `threads=1`, `target_gap=0.0`.
- **Protocol:** `cdb78e7cdf5e656d52c1d79fa3d044bebd439c18abe73be7746464d0ed040b72`.
- **Prototype SHA-256:** standalone [prototypes.py](prototypes.py) `e688d0509725dad03f4b198b3e92378a66cf2dd1c82aaa502c55b97c4c5bf3f3`; micro-bundles [bundle_prototypes.py](bundle_prototypes.py) `a9241f4c51a6a4bd3c96654061fdce7842fb11f16094cb27f70594a6006c100c` (predeclared in [registered_batch.json](registered_batch.json)).
- **Twin fix:** [audit_historical_prefix.py](../candidate-ideation/audit_historical_prefix.py) reuses `_ADR0086_OPTIONAL_COLS` from [historical_replay_inputs.py](../candidate-ideation/historical_replay_inputs.py).
- **Protected paths:** 5 hashed ADR 0070 `EVALUATOR_REVISION_PATHS`, `models/`, `features/`, `config/model_selection.json` untouched.

## Custom Metrics

| Metric | Definition / Formula | Direction | Ideal Benchmark |
| --- | --- | --- | --- |
| `sum_delta_blend50` | Sum of 1-GW Common-State Paired `0.5 * realized + 0.5 * process` delta vs `glm_def_l10_sup_k8` | Higher $\uparrow$ | `>= +10.0` (`ADR 0074` MPES) |
| `sum_delta_realized` | Sum of 1-GW Common-State Paired Realized Net Points delta | Higher $\uparrow$ | `>= 0.0` co-check |
| `sum_delta_hgw_decayed_blend50` | Fixed-denominator (`W_H = 4.1523`) 6-GW decayed paired diagnostic | Higher $\uparrow$ | `> 0.0` |
| `hac_p_sup_blend50` | One-sided `run_kendall_pw_hac_test` superiority p-value (`blend50`) | Lower $\downarrow$ | `<= 0.10` |
| `loo_min_margin` | `sum_delta_blend50 - max_loo_blend50` across predeclared `ADR 0075` removals | Higher $\uparrow$ | `> 0.0` |
| `points_mse_delta` | Candidate minus Champion 6-lead points MSE | Lower $\downarrow$ | `< 0.0` |

## Gates 1–6 (`S-1` Stage-A Screen)

- Companion: [gates_1_5_summary.json](gates_1_5_summary.json), [stage_a_summary.csv](stage_a_summary.csv), [stage_a_guards.csv](stage_a_guards.csv), [stage_a_pos_breakdown.csv](stage_a_pos_breakdown.csv).
- All Gates 1–6 `PASS` (`0/10` inert, `15/15` ADR 0074 guards pass on all 10 Stage-A variants, `adr86_active_gws=31/38`).
- `arm2_cal_rate` led MSE (`-0.012506`, `FWD_TOP10 -0.7366`), followed by `arm2_cal_rate_ast86_half` (`-0.011527`), `arm3_gk_saves_pen_midcs` (`-0.001360`, 1-GW XI `+4.515`).

## Phase 1.3A — 10 Standalone Certified `S-1` Paired MILP Runs

Companion: [standalone_s1_summary.csv](standalone_s1_summary.csv), `evidence/standalone/<variant>/`. All `10` variants: `15/15` guards `PASS`, `14/14` prefix parity, `inert=False`, `0` NaNs.

| Variant | Arm Group | `blend50` Δ | `realized` Δ | `process` Δ | `hgw_dec` Δ | `nz` GWs | `p_sup` | `pts_mse` Δ | Gate | Pool |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | :---: |
| `arm3_gk_saves_k1800` | `arm3_gk_saves` | `+5.000` | `+5.0` | `+5.00` | `+2.04` | 2 | `0.2498` | `-0.000927` | `bundle_pool_eligible` | True |
| `arm2_ast86_half_only` | `arm2_ast86` | `+0.335` | `-1.0` | `+1.67` | `+3.07` | 2 | `0.1074` | `+0.001121` | `reject` | False |
| `arm1_bonus_bugfix` | `arm1_bonus_bugfix` | `-0.015` | `0.0` | `-0.03` | `+1.08` | 1 | `0.8458` | `+0.000122` | `reject` | False |
| `arm3_gk_saves_pen_midcs` | `arm3_gk_mid_def` | `-13.890` | `-12.0` | `-15.78` | `-7.59` | 9 | `0.7939` | `-0.001360` | `reject` | False |
| `arm4_dc_split_k180` | `arm4_defcon` | `-14.035` | `-14.0` | `-14.07` | `-10.73` | 7 | `0.7364` | `+0.000147` | `reject` | False |
| `arm3_mid_cs_glm_only` | `arm3_mid_cs` | `-18.950` | `-16.0` | `-21.90` | `-4.86` | 7 | `0.9320` | `-0.000767` | `reject` | False |
| `arm1_bonus_adr86_a45` | `arm1_bonus_adr86` | `-23.015` | `-12.0` | `-34.03` | `-7.53` | 17 | `0.8847` | `-0.000008` | `reject` | False |
| `arm1_bonus_adr86_a30` | `arm1_bonus_adr86` | `-29.545` | `-24.0` | `-35.09` | `-6.36` | 11 | `0.9738` | `-0.000041` | `reject` | False |
| `arm2_cal_rate_ast86_half` | `arm2_cal_rate_ast86` | `-34.870` | `-38.0` | `-31.74` | `-12.57` | 10 | `0.9967` | `-0.011527` | `reject` | False |
| `arm2_cal_rate` | `arm2_cal_rate` | `-35.205` | `-37.0` | `-33.41` | `-16.06` | 8 | `0.9970` | `-0.012506` | `reject` | False |

## Phase 1.3B — 4 Predeclared `ADR 0075` Micro-Bundles (`S-1`)

Companion: [bundle_s1_summary.csv](bundle_s1_summary.csv), [registered_batch.json](registered_batch.json), `evidence/bundles/<bundle>/`. All `4` bundles: `15/15` guards `PASS`, `14/14` prefix parity, `inert=False`, `0` NaNs.

| Bundle | Members | `blend50` Δ | `realized` Δ | `process` Δ | `hgw_dec` Δ | `nz` GWs | `p_sup` | `max_loo` | `loo_margin` | `loo_ok` | Gate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | --- |
| `bundle_saves_ast86` | `saves_k1800+ast86_half` | `+5.335` | `+4.0` | `+6.67` | `+7.20` | 4 | `0.2350` | `5.000` | `+0.335` | True | `bundle_pool_eligible` |
| `bundle_saves_bugfix` | `saves_k1800+bonus_bugfix` | `+5.000` | `+5.0` | `+5.00` | `+3.43` | 2 | `0.2498` | `5.000` | `0.000` | False | `bundle_pool_eligible` |
| `bundle_saves_ast86_bugfix` | `saves_k1800+ast86_half+bonus_bugfix` | `+1.215` | `0.0` | `+2.43` | `+3.34` | 5 | `0.4445` | `5.335` | `-4.120` | False | `bundle_pool_eligible` |
| `bundle_ast86_bugfix` | `ast86_half+bonus_bugfix` | `+0.320` | `-1.0` | `+1.64` | `+5.34` | 3 | `0.1200` | `0.335` | `-0.015` | False | `reject` |

## Conclusions & Ledger Dispositions

- **MSE/XI proxies vs MILP:** Flattening `HoldChase` sharp xG + `1.04` ceiling tilt (`arm2_cal_rate`) delivered best MSE (`-0.012506`) yet lost `-35.205` `blend50` / `-37.0` `realized` (`p_harm=0.0030`) on certified transfer plans (`GW11 -11`, `GW16 -7`, `GW25 -5`, `GW32 -9`, `GW38 -7`). `mid_cs_glm` inverted Arm 3 (`-18.950` solo vs `arm3_gk_saves_k1800 +5.000`).
- **Best micro-bundle:** `bundle_saves_ast86` (`+5.335 blend50`, `LOO +0.335 PASS`, `hgw_dec +7.20`) remained below `ADR 0074` MPES (`+10.0`), `nz >= 6`, and `p_sup <= 0.10`.
- **Ledger:** `arm2_cal_rate` (`dead`, `2027-12-31`), `arm1_bonus_adr86_a30/a45` (`dead`, `2027-12-31`); `arm1_bonus_bugfix`, `arm2_ast86_half_only`, `arm3_mid_cs_glm_only`/`arm3_gk_saves_pen_midcs`, `arm4_dc_split_k180` (`inconclusive`); `bundle_saves_ast86` (`open` Bundle Pool). Track 1.4 (`S-2`) closed unspent (`0` looks).
