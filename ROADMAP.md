# FPL-Jubilee-Ascent — Roadmap

Active work and deferred decisions only. Shipped system truth → [current-state.md](docs/agents/current-state.md).

## Active work

- **Transfer Planner V2** — [research design and session handoff](docs/product/transfer-planner-v2.md) · [GitHub copy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/411#issuecomment-7981369322). One Wayfinder map per delivery phase. Preserve three Minutes Cascade responsibilities, external CSV support and deterministic evidence compilation. Chart each subsequent map after preceding delivery.
  1. [Shadow discovery and review transparency](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/411) — compare role changes across clubs against current shortlist. Explain inclusions and exclusions. Preserve live CSV and solution.
    Phase 1 decision order — [Role changes](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/412) → [Review coverage and cost](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/414) → [Live review criteria](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/413).
  2. [Shared refresh and data storage](docs/research/transfer-planner-v2/transfer-planner-v2.md#shared-refresh-and-data-storage) — one official fetch on `main`, independent Site and planner jobs, cross-device public evidence. Live review, audit and rollback.
  3. Role persistence — evaluate adaptive Layer 1 start probabilities against `0.70` decay.
  4. Team XI — reconcile Layer 2 fixture selections, formation alternatives and competing players.
  5. Rotation — evaluate conditional workload across league and cup fixtures, including missing data.
  [Five-phase research plan](docs/research/transfer-planner-v2/transfer-planner-v2.md) · [Evaluation canon](docs/research/EVAL-CANON.md) · [Candidate Ledger](docs/research/candidate-ledger/candidate-ledger.md).

- **2026-27 shadow capture & next-gen candidate search vs `glm_def_l10_sup_k8`.** Dynamic live `collect` captures second-half `2026-27` shadow receipts and auto-rolls into `2027-28 GW1` strict `ADR 0070` confirmation ([ADR 0078](docs/adr/0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md), [ADR 0080](docs/adr/0080-champion-glm-def-l10-sup-k8.md)); Layer 1/2/3 candidate search targets `2027-28 GW1` finalist freezing.
- **GK transfer churn root-cause fix ([#393](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/393), closed).** Workstream 1 (`#394–#396`) kept `horizon` & `0.0` defaults + unlocked opt-in `terminal_ft_discount_mode` / unscaled `gk_transfer_friction` ([ADR 0065](docs/adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md)). Workstream 2 (`#397–#399`) screened `A1`/`A2` on `S-1`: `0/4` standalone pass (`S-2` preserved); `A2` (`a2_saves_k1080`/`k1800`) admitted `open` to Bundle Pool for `2027-28 GW1` composition; `A1` `inconclusive` ([note](docs/research/gk-rare-event-save-shrinkage/gk-rare-event-save-shrinkage.md)).

## Deferred work

- **Checkpoint automation & 2027-28 rollover.** Decide collector → replay → adoption-request chaining; resolve GW38 finalist carryover; register 2027-28 native rules and protocol hash when official rules land. [ADR 0069](docs/adr/0069-annual-rolling-validation-and-dual-tier-promotion.md) · [Operator workflow](docs/testing/operator-workflow.md)

## Implementation Phases

- **Phases 1–6 shipped:** Auth/scaffold ([README](README.md)), Ingestion/Live Pin ([data dictionary](docs/data_dictionary.md)), Component Modeling/Catalog ([model catalog](docs/model_name.md)), HiGHS Solver ([ADR 0030](docs/adr/0030-vendor-open-fpl-solver-highspy.md)), Cold-Start/New-Season ([ADR 0024](docs/adr/0024-this-season-evidence-shrinkage.md)), Evaluation Rigor ([ADR 0064](docs/adr/0064-promotion-gate-and-evaluation-rigor-overhaul.md)).

## Archive

- [Completed milestones (through 2026-12-07)](docs/archive/2026-12-12-completed-milestones.md) · [Historical session logs](docs/archive/2026-11-18-session-history.md) · [Documentation map](docs/README.md)
