# Agent Progress Updates

Single-owner documentation rules, size budgets, and archive protocol.

## Single-Owner Map

| If you changed… | Update only… |
|-----------------|--------------|
| Active priorities, next milestone, deferred work | `ROADMAP.md` |
| Shipped system state, active gaps, runtime invariants | `docs/agents/current-state.md` |
| Models (`models/`, `config/model_selection.json`) | `docs/model_name.md` (+ `current-state.md` if Champion changed) |
| Dashboard / Explorer / Planner UI (`dashboard/`) | Matching guide in `docs/product/` |
| Research eval rules or active/closed topic list | `docs/research/EVAL-CANON.md` or `docs/research/INDEX.md` |
| Candidate evaluation / Dead Lever disposition | `docs/research/candidate-ledger/candidate_ledger.csv` |
| Domain vocabulary (`_Avoid_` or new terms) | Matching glossary in `docs/glossary/` (routed via `CONTEXT-MAP.md`) |
| Hard-to-reverse architectural trade-off | New numbered ADR in `docs/adr/` (+ `docs/adr/README.md` if governing) |
| CLI commands, repo structure, safety rules | `AGENTS.md` |

## Budgets & Compaction

- **4 KB cap (`<= 4096` bytes):** Enforced by `tests/check_docs.py` on `ROADMAP.md`, `docs/agents/current-state.md`, `CONTEXT-MAP.md`, `docs/adr/README.md`, and `docs/agents/progress.md`.
- **JIT docs uncapped:** `docs/glossary/*`, `docs/research/*`, `docs/product/*`, and individual `docs/adr/NNNN-*.md` files remain unconstrained.
- **Compaction:** Rewrite in place; keep `ROADMAP.md` free of completed-milestone narratives and `current-state.md` free of historical dead-candidate logs.

## Archive & Handoff

- **Archive (`docs/archive/`):** Move completed milestones from `ROADMAP.md` and closed research folders (`docs/research/<slug>/` -> `docs/archive/<slug>/`), leaving a 1-line pointer. Never archive `docs/adr/`, `CONTEXT-MAP.md`, `docs/glossary/`, or `docs/research/candidate-ledger/`.
- **Device handoff (on user request):** Write `.agents/work-packets/<slug>.md` and `.agents/handoff-pointer`; delete finished Work Packets before commit.
- **Multi-device sync:** Pull before starting; read `docs/agents/current-state.md` and `ROADMAP.md` rather than chat history.
