# Current Implementation State

Next work → [ROADMAP.md](../../ROADMAP.md).

## Active now

- **Champion:** `glm_def_l10_sup_k8` active `Confirmed Champion` (`2026-27`, [ADR 0080](../adr/0080-champion-glm-def-l10-sup-k8.md), [ADR 0078](../adr/0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md)); slate closed (`podium_sealed: false`, `provisional_active: null`). Explorer & Planner serve `glm_def_l10_sup_k8`. [Selection](../../config/model_selection.json) · [Model](../../models/glm_def_l10_sup_k8.py)
- **Season roles:** `2025-26` Dev (`S-1`), `2024-25` Historical Filter (`S-2`), `2026-27` sealed Active Validation (`S`). Live confirmation targets `2027-28 GW1`. [Lifecycle](../../config/season_lifecycle.json) · [Operator workflow](../testing/operator-workflow.md)
- **Adoption pipeline:** Scheduled `collect` enabled (`CHAMPION_ADOPTION_LIVE_ENABLED=true`); `2026-27`-only transitional PR gate active (off `2027-28+`). [Preflight](../testing/production-preflight-report.json)

## Open gaps

- **Checkpoint replay (`2026-27` vs `2027-28`):** `2026-27` lacks `GW1–10` v2 receipts ([Issue #191](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/191)); live captures feed shadow diagnostics until `2027-28 GW1` `bootstrap-s1-baseline`.
- **Automation & rollover:** Collector is scheduled; replay/adoption requests stay manual ([Collector](../../.github/workflows/validation-collector.yml), [Request](../../.github/workflows/champion-adoption-request.yml)). GW38 carryover rule & `2027-28` official rules/hash pending ([ADR 0069](../adr/0069-annual-rolling-validation-and-dual-tier-promotion.md)).
- **Availability calibration:** Snapshot-backed nonzero-chance Feature Contract calibration pending; hard DNP applies next-GW 0% chance ([ADR 0056](../adr/0056-operational-zero-availability-hard-dnp.md)).

## What exists

- **Data & projections:** Official Live Season Pin, self-heal, Club Fixture shrinkage, Trailing Start Window, Matchup Share → Club Strength → neutral, Modified FDR ([Data dictionary](../data_dictionary.md), [ADR 0040](../adr/0040-calibrated-matchup-share-shrinkage.md)).
- **Minutes Cascade:** Dashboard/CLI parity for `SP_Soft_Shield_M1`, Causal Availability History, sparse overrides. Experimental Layer 2 buckets default `False` ([ADR 0072](../adr/0072-dashboard-minutes-cascade-and-split-backtesting.md), [ADR 0073](../adr/0073-internal-minutes-baseline-v2-and-causal-availability-history.md)). Layer 3a receipts, compiler + `fixture_diagnostics`, fixture overrides, `/transfer-planner` shipped ([ADR 0082](../adr/0082-planner-availability-evidence.md), [ADR 0083](../adr/0083-deterministic-minutes-compiler.md#rollout-verification)). Phase 2 V2 queue. LLM verifies selection and rotation. Python adjusts minutes. Shared Official staging, scoped fact reuse, local audit/rollback. `--queue-policy legacy` reverts. Live audit pending.
- **Dashboard & solver:** [ChatGPT Sites dashboard](../product/chatgpt-sites-dashboard.md): 4 tabs (My Season, Dream Team Pitch, Player Explorer unified rail/`Overview`/`By Gameweek`/`Details & Compare`, Club & Fixture FDR matrix), Watchlist retired, twice-daily refresh ([ADR 0084](../adr/0084-private-chatgpt-sites-dashboard.md)); HiGHS 0%-gap MILP, digest cache, 3-arm solver ([ADR 0057](../adr/0057-zero-gap-digest-caching-3-arm-transfer-plan.md), [ADR 0065](../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md), [ADR 0081](../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md)); `/transfer-planner` CLI.
- **Backtesting & scaling:** Causal forecasts, empirical admission, Common-State Paired Decision Value, `K=3` guardrail, `10/5` Guard Tiers ([Eval Canon](../research/EVAL-CANON.md), [Ledger](../research/candidate-ledger/candidate_ledger.csv)); CPU/RAM concurrency probe ([compute-scaling.md](compute-scaling.md)).

## References

- [Docs map](../README.md) · [Models](../model_name.md) · [Tests](../testing/README.md) · [AGENTS](../../AGENTS.md) · Windows: `configure_utf8_stdio()`; subprocesses: `sys.executable`; preserve `pythonpath = ["."]`.
