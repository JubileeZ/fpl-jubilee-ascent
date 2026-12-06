# ADR 0078: 2026-27 Transitional Provisional Promotion and Continuous Live Capture

**Status:** Accepted  
**Date:** 2026-12-06  
**Supersedes / Amends:** Amends [ADR 0070](0070-weekly-planner-selection-and-champion-adoption.md) (`2026-27` transitional season only); leaves `2027-28+` strict live confirmation untouched.

## Context

`2026-27` cannot execute formal `GW15`/`GW30`/`GW38` `ADR 0070` live confirmation because `GW1–10` lack pre-deadline empirical `player_history` and settled outcome receipts (`#191`). Meanwhile:
- `bundle_292_minutes_goals` is `historically_qualified` (`#299`, ADR 0076) and sealed as sole `Provisional Active` (`#302`, PR `#305`).
- Scheduled `Validation evidence collector` skips `collect-and-evaluate` whenever `CHAMPION_ADOPTION_LIVE_ENABLED != 'true'`, risking missed `2027-28 GW1` capture if left off or hardcoded to `2026-27` / `default-slate`.

## Decision

### 1. `2026-27`-Only Transitional Operator-Approved Promotion
- Add `verify-transitional-promotion-pr` in `commands/manage_champion_adoption.py` and route two-file adoption PRs with `promotion_mode = "transitional_2026_27_operator_approval"` in `.github/workflows/champion-adoption-pr-checks.yml`.
- Strictly fail closed unless **all** hold:
  1. `load_season_lifecycle().season_for_role("active_validation") == "2026-27"` (**permanently rejected on `2027-28+`**).
  2. Changed files equal exact `AUTHORIZED_ADOPTION_DIFF_FILES` (`config/model_selection.json`, `config/model_selection.adoption.json`).
  3. Base `main` selection has `podium_sealed=True`, `podium_frozen_season == "2026-27"`, non-empty `provisional_active`.
  4. Proposed selection promotes exact `base.provisional_active` -> `champion` and closes slate (`podium_sealed=False`, `provisional_active=None`, `candidates=()`, `podium_frozen_season=None`, `frozen_protocol_hash=None`, `frozen_certification_digest=None`).
  5. Candidate row exists in `docs/research/candidate-ledger/candidate_ledger.csv` with `status == "historically_qualified"`, `tried_as == proposed.champion`, `baseline == base.champion`.
  6. `validation-evidence` holds matching `slate.json`, `protocol.json`, `registry.jsonl`, `development_selections/<cand>.json`, exact runtime `serving_model_closure_hash`, `evaluator_code_hash`, and `verify_certification_artifacts(..., check_evaluator_revisions=True)` `passed=True` (`243962e549d2516b2008d96f874a569e0b208cea28b2c72912d5e4889b8cfb6a`).
  7. Receipt `config/model_selection.adoption.json` records `promotion_mode == "transitional_2026_27_operator_approval"`, non-empty `approved_by`, non-empty `approval_reference`, matching model/protocol/closure/certified hashes.
- Once merged, promoted `Confirmed Champion` serves both Explorer and Weekly Transfer Planner and becomes the fixed comparator baseline for further `S-1`/`S-2` research in `2026-27`.

### 2. Continuous Capture and Auto-Rollover into `2027-28`
- Scheduled `Validation evidence collector` resolves `SEASON` dynamically from `config/season_lifecycle.json` (`active_validation`) and `SLATE_ID` from `validation-evidence/slate.json` when inputs are omitted.
- Enable `CHAMPION_ADOPTION_LIVE_ENABLED=true` so hourly `collect` captures second-half `2026-27` live empirical receipts (usable for non-authoritative shadow replay diagnostics) and seamlessly begins capturing `2027-28 GW1` upon seasonal rollover without manual toggling.
- Strict `ADR 0070` live `GW15`/`GW30`/`GW38` `empirical_admission=True` + Review Issue + Environment approval + App reserved merge governs `2027-28+` exclusively.

## Consequences

- Operator can approve `Provisional Active` -> `Confirmed Champion` on `main` via 2-file PR in `2026-27`.
- Zero edits to the 5 hashed `ADR 0070` `EVALUATOR_REVISION_PATHS` files (`243962e5...`).
- `2027-28` cannot use `verify-transitional-promotion-pr` (hard fail-closed season guard).
