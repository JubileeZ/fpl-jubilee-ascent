# Active Task: Goals blended-rate GLM candidate

- **Status:** In progress — prototype frozen/reviewed (`#337` closed); ready for `#338` `S-1` qualification
- **Objective:** Finish, independently review, and qualify the frozen blended Goal-rate GLM candidate; record pass/no-win without changing Champion.
- **Acceptance:** Prototype audit and both reviews pass; current S-1 evaluation and applicable K=3/guards complete; any S-2 look is single and untuned; ledger/evidence recorded.
- **Issue/Ticket:** [Wayfinder Map #336](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/336); [prototype task #337](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/337) (`closed`); [qualification task #338](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/338) (`open`)

## Work Packet (SFDBN)

- **Status:** In progress — prototype frozen/reviewed; ready for `#338` `S-1` qualification
- **Files:** `docs/research/goals-rate-blend-glm/ideas/goals-rate-blend-glm.md`; `docs/research/goals-rate-blend-glm/prototypes/goal_rate_blend_glm/prototypes.py`; `tests/test_goal_rate_blend_glm_prototype.py`; `docs/research/goals-rate-blend-glm/wayfinder-tickets.json`
- **Decisions:** Fixed lambda-10 pooled Ridge Poisson quasi-GLM; 50/50 realized Goals + official xG target; retain shrunk xG and finishing priors; position-by-threat and position-by-minute-band effects; average across existing minute states; replace OOP threat uplift and EXT38 correction; preserve 0.15 xG/90 penalty isolation without reading terminal `penalties_order` by delegating through `super()._project_event_components` via `row_scaled["attack_multiplier"]`; frozen prototype SHA-256 `512d314026bace17639d0a1c1981d88cef47526b0e776c9e9627b22c74b05ae3`.
- **Blocked:** None. Pre-existing Season Archive edits (`data/archive/2026-27/`) and untracked `docs/issues/` are user data and remain untouched/uncommitted.
- **Next:** Start Ticket `#338`: run ADR 0074 `S-1` paired evaluation on `2025-26` vs `glm_def_l10_sup_k8` (prefix/parity, 10/5 guards, `K=3`; `serial-safe` single replay).

## Human Queue

- [ ] If candidate qualifies, review the frozen evidence bundle and separately authorize any slate freeze/adoption. Champion/config remains unchanged meanwhile.

## Todo

- [x] Ground: confirm Champion, seasons, repository state, and prior ledger rows
- [x] Freeze one candidate specification
- [x] Complete prototype with TDD at the agreed public seam (`10/10` seam tests, `AUDIT PASS`, Ruff/Pyright clean)
- [x] Obtain both independent review passes; remediate findings (Round-1 `PASS` on both Spec/Math and Standards/Arch)
- [ ] Run static audit and ADR 0074 S-1/K=3 qualification; record exact verdict
- [ ] If S-1 qualifies, register and execute one untuned S-2 filter look
- [ ] Record evidence, update candidate ledger, and complete or pause at Human Queue

## Blockers / Notes

- Champion: `glm_def_l10_sup_k8`.
- `S-1` development: `2025-26`; `S-2` historical filter: `2024-25`; `S` active validation `2026-27` remains sealed.
- Legacy `smoke.py` result has diagnostic-only authority.
- Host probe: 8 physical cores; estimated available memory ~5.2 GiB from 16-KiB `vm_stat` pages; `serial-safe`, one concurrent replay. `psutil` unavailable in the local uv env; `sysctl hw.memsize` denied. Swap-ins/outs were zero.
- Prototype review (`#337`): `smoke.py --audit_only` `AUDIT PASS`; `pytest tests/test_goal_rate_blend_glm_prototype.py` `10/10 PASS`; `ruff check .` clean; `pyright` `0` errors; frozen SHA-256 `512d314026bace17639d0a1c1981d88cef47526b0e776c9e9627b22c74b05ae3`; Spec/Math + Standards/Arch Round-1 `PASS`.
- **Next:** Start Ticket `#338` (`S-1` qualification); keep production model files untouched until candidate clears required development path.
