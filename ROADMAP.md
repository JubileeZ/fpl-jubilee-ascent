# FPL-Jubilee-Ascent — Roadmap

Active work and deferred decisions only. Shipped system truth → [current-state.md](docs/agents/current-state.md).

## Active work

- **2026-27 shadow capture & next-gen candidate search vs `glm_def_l10_sup_k8`.** Dynamic live `collect` captures second-half `2026-27` shadow receipts and auto-rolls into `2027-28 GW1` strict `ADR 0070` confirmation ([ADR 0078](docs/adr/0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md), [ADR 0080](docs/adr/0080-champion-glm-def-l10-sup-k8.md)); Layer 1/2/3 candidate search targets `2027-28 GW1` finalist freezing.
- **Live Strategic solver start-risk & Layer 1 availability ([#481](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/481), closed).** `starter_dnp_penalty=2.0` adopted into live `DEFAULT_STRATEGIC_OPTIONS` ([ADR 0081](docs/adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md); `456/456 OPTIMAL`, `4,551` `+46` vs F3 `4,505`, `min_gw_score 25→32`, `zero_min_starters 35→25`, [note](docs/research/strategic-start-risk-calibration/strategic-start-risk-calibration.md)); full-row `l1_unavail_lags_fullrow` `inconclusive` (`-1.315` frozen / `+1.960` F3 / `-6.445` F3+dnp2.0; `replay_solver_identity` unchanged, [note](docs/research/availability-masked-minutes-s1/availability-masked-minutes-s1.md)).
- **Mid-season Champion upgrade screen ([#476](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/476), closed).** ADR 0066/0075 legacy proxy reclass + `bundle_pool_eligible` + ADR 0086 GW1–7 replay fix shipped; `14` certified `S-1` paired MILP runs `0/14` Dev Gate (`0` `S-2` looks; `glm_def_l10_sup_k8` retained); `bundle_saves_ast86` `+5.335` `open` Bundle Pool; `arm2_cal_rate`/`arm1_bonus_adr86` `dead` until `2027-12-31` ([note](docs/research/midseason-champion-bundle-s1/midseason-champion-bundle-s1.md)).
- **Availability-masked minutes & post-return recovery (`ADR 0085`, closed `inconclusive`).** `S-1` screen kept `models/`/`features/`/`config/model_selection.json` unchanged (`0` `S-2` looks; `2026-27` sealed): Phase 1 Layer 2/TSW arms `0/10` Stage 1 (`false_start_pct`); `l1_healthy_frac` cleared Stage 1 + `15/15` guards (`points_mse -0.001916`) yet failed certified `S-1` paired MILP (`-12.225` `blend50` / `-19.0` `realized`, `p_sup=0.7883`). Returning-starter overrides stay in Layer 3a ([note](docs/research/availability-masked-minutes-s1/availability-masked-minutes-s1.md)).
- **GK transfer churn root-cause fix ([#393](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/393), closed).** Workstream 1 (`#394–#396`) kept `horizon` & `0.0` defaults + unlocked opt-in `terminal_ft_discount_mode` / unscaled `gk_transfer_friction` ([ADR 0065](docs/adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md)). Workstream 2 (`#397–#399`) screened `A1`/`A2` on `S-1`: `0/4` standalone pass (`S-2` preserved); `A2` (`a2_saves_k1080`/`k1800`) admitted `open` to Bundle Pool for `2027-28 GW1` composition; `A1` `inconclusive` ([note](docs/research/gk-rare-event-save-shrinkage/gk-rare-event-save-shrinkage.md)).

## Deferred work

- **Transfer Planner V2** — [all five maps closed](docs/product/transfer-planner-v2.md#wayfinder-decision-index). Optional Phase 2 blinded audit and Actions wiring deferred. [Rotation study](docs/archive/rotation-option-a/rotation.md) closed. Retain 0.65 for verified player-specific risk only.

- [Champion adoption and season rollover](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/416) — A1 evidence gaps, A2 season and slate, A3 checkpoint PRs, A4 GW38 carryover, A5 GW1 readiness. [Plan](docs/research/transfer-planner-v2/transfer-planner-v2.md#champion-adoption-and-season-rollover). Human approval.

## Implementation Phases

- **Phases 1–6 shipped:** Auth/scaffold ([README](README.md)), Ingestion/Live Pin ([data dictionary](docs/data_dictionary.md)), Component Modeling/Catalog ([model catalog](docs/model_name.md)), HiGHS Solver ([ADR 0030](docs/adr/0030-vendor-open-fpl-solver-highspy.md)), Cold-Start/New-Season ([ADR 0024](docs/adr/0024-this-season-evidence-shrinkage.md)), Evaluation Rigor ([ADR 0064](docs/adr/0064-promotion-gate-and-evaluation-rigor-overhaul.md)).

## Archive

- [Completed milestones (through 2026-12-07)](docs/archive/2026-12-12-completed-milestones.md) · [Historical session logs](docs/archive/2026-11-18-session-history.md) · [Documentation map](docs/README.md)
