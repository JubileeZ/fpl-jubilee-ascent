# FPL-Jubilee-Ascent — Roadmap

Active work and deferred decisions only. Shipped system truth → [current-state.md](docs/agents/current-state.md).

## Active work

- **Transfer Planner minutes continuity & deterministic override revamp.** Charted [[Wayfinder Map] Transfer Planner Minutes Continuity & Deterministic Override Revamp](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/353) (Layer 2 `Broad Pool Shield` continuity fixes gated on `S-1`/`S-2`, Layer 3a `Availability Evidence Receipt` + `Deterministic Minutes Compiler`, `/transfer-planner` revamp); frontier open on [Specify Availability Evidence Receipt schema, fact-state enum, and proactive source-tier rubric](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/354) and [Diagnose and backtest Layer 2 Broad Pool Shield continuity fixes on S-1 and untuned S-2](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/355).
- **2026-27 shadow capture & next-gen candidate search vs `glm_def_l10_sup_k8`.** Dynamic live `collect` captures second-half `2026-27` shadow receipts and auto-rolls into `2027-28 GW1` strict `ADR 0070` confirmation ([ADR 0078](docs/adr/0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md), [ADR 0080](docs/adr/0080-champion-glm-def-l10-sup-k8.md)); Layer 1/2/3 candidate search targets `2027-28 GW1` finalist freezing.

## Deferred work

- **Checkpoint automation & 2027-28 rollover.** Decide collector → replay → adoption-request chaining; resolve GW38 finalist carryover; register 2027-28 native rules and protocol hash when official rules land. [ADR 0069](docs/adr/0069-annual-rolling-validation-and-dual-tier-promotion.md) · [Operator workflow](docs/testing/operator-workflow.md)

## Implementation Phases

- **Phases 1–6 shipped:** Auth/scaffold ([README](README.md)), Ingestion/Live Pin ([data dictionary](docs/data_dictionary.md)), Component Modeling/Catalog ([model catalog](docs/model_name.md)), HiGHS Solver ([ADR 0030](docs/adr/0030-vendor-open-fpl-solver-highspy.md)), Cold-Start/New-Season ([ADR 0024](docs/adr/0024-this-season-evidence-shrinkage.md)), Evaluation Rigor ([ADR 0064](docs/adr/0064-promotion-gate-and-evaluation-rigor-overhaul.md)).

## Archive

- [Completed milestones (through 2026-12-07)](docs/archive/2026-12-12-completed-milestones.md) · [Historical session logs](docs/archive/2026-11-18-session-history.md) · [Documentation map](docs/README.md)
