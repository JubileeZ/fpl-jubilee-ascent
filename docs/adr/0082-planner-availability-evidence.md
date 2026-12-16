# Planner availability evidence and fixture-specific hard DNP exceptions

**Status** — Implemented, 2026-12-16 ([Issue #354](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/354), [Issue #357](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/357)). Implemented in `config/planner_source_registry.json`, `features/availability_evidence.py`, and `tests/test_availability_evidence.py`.

## Context

Free-form news interpretation can yield different minutes from identical reports. Official FPL flags can lag explicit team news. Unrestricted overrides risk restoring suspended or ineligible Players.

## Decision

- Record dated observations for every reviewed Player in local Availability Evidence Receipt. Python resolves availability and selection independently per fixture. Deterministic Minutes Compiler owns minute estimates.
- Use versioned source allowlist. Prefer direct official evidence, then approved first-hand club reporters, then approved injury and team-news summaries within permitted scope. Preserve uncertainty, provenance and conflicts.
- Amend [ADR 0056](0056-operational-zero-availability-hard-dnp.md) only for explicit live Transfer Planner use. Require complete review and unconditional Tier 1 confirmation for named upcoming fixture within 72 hours of evaluation to lift verified injury hard DNP. Subsequent first-hand Tier 2 setback suspends exception until reconfirmed. API fetch time cannot establish setback. Require governing authority clearance for disciplinary or eligibility restrictions. Clear each cause independently. Unknown restriction stays protected.
- Preserve [ADR 0072](0072-dashboard-minutes-cascade-and-split-backtesting.md) dashboard isolation and historical evaluation boundaries. No implicit receipt loading.

## Evidence and replay

- One factual claim per observation, with supporting excerpt, source, publication time, certainty and applicable scope. Preserve exact dates, estimates, intervals, event boundaries and unknown dates. No midpoint substitution, inferred probabilities, minute estimates or LLM-assigned source weights.
- Resolve competing claims about same fact and fixture. Prefer higher authority unless superseded by confirmed development. Within tier prefer newer evidence. Unresolved ties stay unresolved. Count syndicated copies once.
- Tier 2 first-hand reports can establish plausible selection, provisional absence and estimated return. Sustained tactical drop requires explicit Tier 1 statement or two independent Tier 2 origins. Training alone cannot reverse exclusion. Tier 3 limited to return estimates, training updates and doubts.
- Apply training and minor doubt evidence for 72 hours. Limit fixture-specific claims to named fixture. Reassess tactical changes each Gameweek. Respect stated injury boundaries and official suspension scope.
- Preserve independent findings. Disputed selection blocks automatic restoration to historical starter minutes. Confirmed exclusion survives selection dispute.
- Freeze season, Gameweek, deadline, evaluation time, fixture and availability inputs, review list, observations, schema and source-policy versions for exact replay. Refreshed inputs require separate evaluation.

## Receipt contract

- [JSON Schema 2020-12](0082/availability-evidence.schema.json) defines accepted envelope and closed vocabulary. [Resolution rules and examples](0082/resolution.md) define cross-field constraints and semantic tests.
- Versioned local JSON at `data/planner/evidence_gw{gw}.json`. Python owns metadata, immutable snapshot references and resolutions. LLM contributes observations only.
- Cover every reviewed Player. Resolve each `(player_id, gameweek_id, fixture_id)` independently. Double Gameweek produces separate findings. Blank Gameweek produces no fixture rows. Retain supporting and rejected observation IDs, reasons and any hard DNP exception.
- Distinguish `absence_expected` from confirmed exclusion. Successful review without relevant news yields `no_change`. Failed search, live concern with expired evidence only or unresolved conflict yields `unresolved`.
- Reject structurally invalid receipts, missing coverage, duplicate identities, incompatible versions, invalid snapshot references or resolutions inconsistent with recomputation. Isolate inadmissible observations with rejection reasons. Without valid receipt, report fallback to existing baseline and Broad Pool Shield.
- Compare separate semantic digests for frozen inputs and rules, normalized evidence, and fixture decisions. Ignore incidental ordering, formatting and explanatory prose.
- Permit one append-only post-solve correction revision linked by parent digest. Allow new solution Players and required counterparts with recorded triggers. Keep original observations, recompute findings, rerun once. No direct minute edits.

## Consequences

Fresh official news can correct stale injury flags. Incomplete reviews cannot authorize clearances or promotions. Preserve fixture exclusions after all minute inputs, including external CSVs. Require fixture-specific overrides for asymmetric Double Gameweeks. Block conversion to shared gameweek total until supported. Reproducibility depends on retaining evidence, applicable rules and input identity.
