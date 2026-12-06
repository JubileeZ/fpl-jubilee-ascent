# Active Task: AFK Trials for the Layer 1 Champion (Map #310)

- **Status:** In Progress (`#314` verified; advancing to `#312`)
- **Objective:** Run one AFK batch of 3–5 new eligible Layer 1 Champion improvement ideas against `bundle_292_minutes_goals` under ADR 0074/0075/0076, advancing the strongest qualifying standalone or complementary bundle to an evidence-backed operator proposal (or recording no-win).
- **Acceptance:** `#311`, `#313`, `#314`, `#312` independently verified, resolved, and closed; `bash tests/verify.sh` passes; consolidated handoff delivered; `config/model_selection.json`, `models/`, and `2026-27` sealed holdout untouched.
- **Issue/Ticket:** https://github.com/JubileeZ/fpl-jubilee-ascent/issues/310

## Pinned Baseline & Season Roles
- **Baseline HEAD:** `e70a2b47ed806b22735a1b9651ca1f6ecf30297f`
- **Pinned Champion:** `bundle_292_minutes_goals` (`config/model_selection.json`, `promotion_status=provisional`)
- **Champion source SHA-256:** `2543223142eebc695176492d6e67cf2d63fd24f1afc6563ab8c244737ab27aa3`
- **`core_closure_hash`:** `d9994370a9ad51e952bd32333cd7a83d4272d144aa56c8df660997ffb062ae95`
- **Season Roles (`config/season_lifecycle.json`):**
  - `S-1` (`development`): `2025-26` (seed `2024-25`, excluding `position_id==5`)
  - `S-2` (`historical_filter`): `2024-25` (seed `2023-24`, excluding `position_id==5`, single untuned look per family)
  - `S` (`active_validation`): `2026-27` (**SEALED** — zero access)

## Work Packet (SFDBN)
- **Status:** Step 3 (`#314`) verified & ready to close (`bundle_310_all3` `historically_qualified`, podium `+19.7905`); Step 4 (`#312`) starting.
- **Files:** `.agents/work-packets/explore-candidate-layer1-champion-310.md`, `docs/research/layer1-champion-afk-310/*`, `docs/research/candidate-ideation/prototypes/afk310_bundles/prototypes.py`, `docs/research/candidate-ledger/candidate_ledger.csv`, `docs/research/INDEX.md`
- **Decisions:** `bundle_310_all3` (`ext20_t15_k800_g20 + bps_rule_pure + ns_cameo_d85_k2`) cleared `S-1` paired (`+24.785`), LOO (`+7.980/+14.150/+8.860`), `S-1 K=3` (`+25.333`), untuned `S-2` Path 1 (`+17.650` / `+6.0`), `14/14` guards, GW1 prefix, and `S-2 K=3` (`t=-0.5194`).
- **Blocked:** None.
- **Next:** Commit & close `#314`, claim `#312`, produce `operator-proposal.md` + draft Proposed ADR, clean Work Packet, run final `verify.sh`, close `#312`, push branch, open PR, and merge after CI passes.

## Todo
- [x] Step 0: Initialize coordinator state and Work Packet
- [x] Step 1 (#311): Reproduce Layer 1 audit and freeze 3–5 Candidate ideas
- [x] Step 2 (#313): Run individual Candidate checks and pick same-component winners
- [x] Step 3 (#314): Test complementary bundles and complete historical qualification
- [ ] Step 4 (#312): Propose next operator decision and consolidated handoff

## Human Queue
- [ ] Pending final `#312` recommendation: operator approval required for any Champion adoption (`config/model_selection.json`), freezing into `models/`, `git push`, holdout access, or Dead Lever overrides.
