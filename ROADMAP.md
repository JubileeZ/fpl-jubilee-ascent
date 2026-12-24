# FPL-Jubilee-Ascent — Roadmap

Active work and deferred decisions only. Shipped system truth → [current-state.md](docs/agents/current-state.md).

## Active work

- **Transfer Planner V2** — [Decision index and handoff](docs/product/transfer-planner-v2.md#wayfinder-decision-index). Five maps charted. Preserve three Minutes Cascade responsibilities, external CSVs and deterministic compilation.
  1. [Shadow discovery](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/411) — [replay](docs/research/transfer-planner-v2/discovery-replay.md). Pending blinded review. Preserve live CSV and solution.
    Decisions recorded on Phase 1 map. Shadow only.
  2. [Live review](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/423) — 9/9 decisions resolved (`2A.1`–`2C.5`); core modules & tests shipped (`features/live_snapshot.py`, `features/live_sync.py`, `features/live_review_audit.py`, `commands/sync_live_data.py`, `--queue-policy v2|legacy` default `v2`). Post-launch 2–4 live GW blinded audit + workflow wiring remain opt-in.
  3. [Role persistence](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/424) — [Development evidence and qualification](docs/research/transfer-planner-v2/role-persistence.md) pending admissible coverage.
  4. [Team XI](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/425) — reconcile Layer 2 fixture selections, formations and rivals.
  5. [Rotation](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/426) — evaluate workload across league and cup fixtures, including missing data.
  [Five-phase research plan](docs/research/transfer-planner-v2/transfer-planner-v2.md) · [Evaluation canon](docs/research/EVAL-CANON.md) · [Candidate Ledger](docs/research/candidate-ledger/candidate-ledger.md).

- **2026-27 shadow capture & next-gen candidate search vs `glm_def_l10_sup_k8`.** Dynamic live `collect` captures second-half `2026-27` shadow receipts and auto-rolls into `2027-28 GW1` strict `ADR 0070` confirmation ([ADR 0078](docs/adr/0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md), [ADR 0080](docs/adr/0080-champion-glm-def-l10-sup-k8.md)); Layer 1/2/3 candidate search targets `2027-28 GW1` finalist freezing.
- **GK transfer churn root-cause fix ([#393](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/393), closed).** Workstream 1 (`#394–#396`) kept `horizon` & `0.0` defaults + unlocked opt-in `terminal_ft_discount_mode` / unscaled `gk_transfer_friction` ([ADR 0065](docs/adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md)). Workstream 2 (`#397–#399`) screened `A1`/`A2` on `S-1`: `0/4` standalone pass (`S-2` preserved); `A2` (`a2_saves_k1080`/`k1800`) admitted `open` to Bundle Pool for `2027-28 GW1` composition; `A1` `inconclusive` ([note](docs/research/gk-rare-event-save-shrinkage/gk-rare-event-save-shrinkage.md)).

## Deferred work

- [Champion adoption and season rollover](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/416) — A1 evidence gaps, A2 season and slate, A3 checkpoint PRs, A4 GW38 carryover, A5 GW1 readiness. [Plan](docs/research/transfer-planner-v2/transfer-planner-v2.md#champion-adoption-and-season-rollover). Human approval.

## Implementation Phases

- **Phases 1–6 shipped:** Auth/scaffold ([README](README.md)), Ingestion/Live Pin ([data dictionary](docs/data_dictionary.md)), Component Modeling/Catalog ([model catalog](docs/model_name.md)), HiGHS Solver ([ADR 0030](docs/adr/0030-vendor-open-fpl-solver-highspy.md)), Cold-Start/New-Season ([ADR 0024](docs/adr/0024-this-season-evidence-shrinkage.md)), Evaluation Rigor ([ADR 0064](docs/adr/0064-promotion-gate-and-evaluation-rigor-overhaul.md)).

## Archive

- [Completed milestones (through 2026-12-07)](docs/archive/2026-12-12-completed-milestones.md) · [Historical session logs](docs/archive/2026-11-18-session-history.md) · [Documentation map](docs/README.md)
