# Phase 3 role persistence

[Role classification](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/436#issuecomment-8025962983) · [Forecast persistence](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/437#issuecomment-8026303334) · [Evidence and qualification](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/438#issuecomment-8026621446)

## Forecast contract

Layer 1 experiment. Screen every eligible player as of forecast issuance. Ten completed current-spell club fixtures with reliable start records enable statistical alerts. Direct competition needs admissible selection and fitness evidence or credible explicit manager confirmation. Track temporary cover, supported return boundary, disputed competition and unresolved fallbacks. Reset tactical evidence at spell or manager changes. Reassess after three completed club fixtures without support.

After existing pre-decay start-mass adjustment, compare shared rates 0.80, 0.90 and 0.95 with Champion 0.70. Apply to signed adjustment in confirmed promotion and demotion, or positive temporary-cover adjustment through supported absence. Gameweek offset starts at zero, advances during blanks and applies to both fixtures of doubles. Retain conditional durations and other Minutes Cascade behavior.

## Historical evidence

Development comparison requires paired forecast origins, timestamps, fixture IDs, input hashes and settled outcomes. Candidate B requires admissible Python-only role facts. Optional C needs matched Phase 2 evidence with published and effective timestamps, status and relevant counterpart identities. Retain unsupported cases in coverage and route to incumbent forecasts.

[Preflight report](role-persistence-preflight.json) records mirror coverage and available local replay origins. [Discovery replay](discovery-replay.md#scope-and-limits) documents finalized fixture times and uncertified publication lag. Historical current-spell histories and verified tactical competition and fitness facts were unavailable for a matched role comparison. Retained planner receipt belonged to active season. No Phase 2 enrichment comparison, historical filter look or active-season tuning.

Verdict: inconclusive pending admissible development coverage and frozen inference rules. Calibrate support, material-harm margins and Gameweek block length on development before comparing. Use 1% relative start Brier reduction as provisional practical floor. Apply [Evaluation Canon](../EVAL-CANON.md) for paired decision value, rolling and projection gates before qualification. No completed Candidate Ledger evaluation.

Future summary uses canon weights `0.85**h` at offsets 1–5, normalized by sum of weights over paired rows with a known metric. Report offsets 6–9 separately with equal weights. Check aggregate start drift on the full forecast pool independent of realized-outcome coverage.

## Prospective capture

Retain pre-deadline Official inputs, club-spell and manager changes, actual fixture IDs and settled starts. Capture supported direct contests, affirmative fit and selectable facts, unavailable incumbent and expected return boundaries. Preserve all eligible player coverage, reviewed and unreviewed status, timestamps and evidence lifecycle. Match optional Phase 2 observations to same issuance and input snapshot.

## Phase 4

Use versioned incumbent Layer 1 fixture forecasts and retain input/configuration identity. Integrate with existing Minutes Cascade precedence. Treat candidate handoffs as research artifacts. Phase 4 may proceed with incumbent inputs while Phase 3 qualification remains pending.

## Replay commands

Run from repository root. Preflight records retained origin and mirror provenance. Comparison consumes one versioned forecast object per line, settled fixture outcomes and frozen protocol JSON.

```bash
uv run python -m commands.evaluate_role_persistence \
  --replay-origins data/reports/replay-admission/v1/2025-26/origins \
  --output docs/research/transfer-planner-v2/role-persistence-preflight.json
uv run python -m commands.evaluate_role_persistence \
  --benchmark champion.jsonl --python-arms rate080.jsonl rate090.jsonl rate095.jsonl \
  --outcomes settled-fixtures.csv --protocol frozen-development-protocol.json \
  --output diagnostic-report.json
```

Add `--phase2 enriched.jsonl --phase2-rate <rate>` for matched enrichment diagnostics. A comparative diagnostic does not complete historical qualification.

Use `backtesting.role_persistence_replay.replay_role_persistence_origin` on each admitted origin to generate matched arms. Supply fixture features tagged with `issue_gameweek`, pre-deadline context, performance kickoff and finalization timestamps, complete issue-time roster, and independently documented role facts. Optional manager confirmation requires the Phase 2 shared observation boundary with explicit continuing scope, manager-statement flag and counterpart. Stock fixture-specific receipts cannot confirm a continuing change.

For incumbent handoff use `projections.fixture_forecast.build_fixture_forecast` with fitted model, issuance timestamp, snapshot ID and common feature/history hash. Research handoffs bind a separate role-evidence hash so matched comparisons can hold other inputs fixed. Use `FixtureForecast.to_json()` and `FixtureForecast.from_json()` for deterministic serialization and validation.
