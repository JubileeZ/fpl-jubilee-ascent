# Active Task: Goals blended-rate GLM candidate

- **Status:** Paused for handoff
- **Objective:** Finish, independently review, and qualify the frozen blended Goal-rate GLM candidate; record pass/no-win without changing Champion.
- **Acceptance:** Prototype audit and both reviews pass; current S-1 evaluation and applicable K=3/guards complete; any S-2 look is single and untuned; ledger/evidence recorded.
- **Issue/Ticket:** [Wayfinder Map #336](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/336); [prototype task #337](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/337); [qualification task #338](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/338)

## Work Packet (SFDBN)

- **Status:** Paused for handoff; isolated prototype is incomplete and unreviewed
- **Files:** `docs/research/goals-rate-blend-glm/ideas/goals-rate-blend-glm.md`; `docs/research/goals-rate-blend-glm/prototypes/goal_rate_blend_glm/prototypes.py`; `docs/research/goals-rate-blend-glm/wayfinder-tickets.json`
- **Decisions:** One fixed lambda-10 pooled Ridge Poisson quasi-GLM; 50/50 realized Goals + official xG target; retain shrunk xG and finishing priors; position-by-threat and position-by-minute-band effects; average across existing minute states; replace OOP threat uplift and EXT38 correction; update Goals through Assist-equivalent projection seam and rebuild BPS/bonus.
- **Blocked:** Static audit fails because the prototype reads terminal `penalties_order` and omits declared inputs from `FEATURES`. Unused imports found by the first delivery-gate run were removed; no focused test, review, or historical evaluation has run. Pre-existing Season Archive edits and untracked `docs/issues/` are user data and must remain untouched/uncommitted.
- **Next:** Resume ticket #337. Resolve penalty isolation without silently changing the frozen design; complete the feature manifest and Ruff cleanup; add focused seam checks; pass audit; obtain Spec/Math and Standards/Architecture reviews. Only then start ticket #338 and S-1 qualification.

## Human Queue

- [ ] If candidate qualifies, review the frozen evidence bundle and separately authorize any slate freeze/adoption. Champion/config remains unchanged meanwhile.

## Todo

- [x] Ground: confirm Champion, seasons, repository state, and prior ledger rows
- [x] Freeze one candidate specification
- [ ] Complete prototype with TDD at the agreed public seam (draft exists; audit currently fails)
- [ ] Obtain both independent review passes; remediate findings
- [ ] Run static audit and ADR 0074 S-1/K=3 qualification; record exact verdict
- [ ] If S-1 qualifies, register and execute one untuned S-2 filter look
- [ ] Record evidence, update candidate ledger, and complete or pause at Human Queue

## Blockers / Notes

- Champion: `glm_def_l10_sup_k8`.
- `S-1` development: `2025-26`; `S-2` historical filter: `2024-25`; `S` active validation `2026-27` remains sealed.
- Legacy `smoke.py` result has diagnostic-only authority.
- Host probe: 8 physical cores; estimated available memory ~5.2 GiB from 16-KiB `vm_stat` pages; `serial-safe`, one concurrent replay. `psutil` unavailable in the local uv env; `sysctl hw.memsize` denied. Swap-ins/outs were zero.
- Static audit command: `PYTHONPATH=. UV_CACHE_DIR=/private/tmp/uv-cache-goal-rate uv run --offline python .agents/skills/explore-candidate/smoke.py docs/research/goals-rate-blend-glm/prototypes/goal_rate_blend_glm/prototypes.py --audit_only`. Failing findings: `penalties_order` is terminal; manifest omits `base_rate`, `club`, `duration_band`, `home`, `opp_def`, `position`, `residual`, `team_att`, `threat_rate`, and `y`.
- First delivery-gate run stopped at Ruff for unused `math` and `cast` imports. After removing them, `bash tests/verify.sh` passed (30 checks; includes Ruff and near-term projection parity).
- **Next:** Complete and review the prototype before any S-1 work; keep production model files untouched until the candidate clears the required development path.
