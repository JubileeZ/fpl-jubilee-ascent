# Bounded Review, Source Rubric & Deterministic Minutes Compiler

Reference for Step 3 (`injury_triage`, `transfer_scouting`, closed-enum observation emission, deterministic compilation) and Step 5 revision-1 append-only updates.

## 1. Bounded Deterministic Shortlist

Omit open 20-club scans and free-form minute guesses. Build exact bounded review set per deadline from Python outputs:

1. **`commands.injury_triage`** (`--target_gw <gw> --horizon <h> [--base-csv <path>] --json`):
   - `squad_flagged` (flagged User Squad members)
   - `squad_rotation_risk` (unflagged User Squad members with `< 60m` / non-start recent games, `> 25m` gap vs Layer 2, or multi-week cliffs)
   - `market_flagged_by_tier` (top flagged market assets by Position × Price tier)
2. **`commands.transfer_scouting`** (`--target-gw <gw> --horizon <h> [--base-csv <path>]`, omitting `--model` so scouting uses Confirmed Champion):
   - `candidate` is the active V2 review queue. Include protected checks first, then bounded role and minutes-sensitive reviews. `--queue-policy legacy` restores position quotas (`4 GKP`, `10 DEF`, `10 MID`, `6 FWD`).
3. **Required Counterparts (`required_counterpart`):** Include directly competing clubmates when role shift or lineup contest needs paired evaluation (e.g., rival club GKPs).

Deduplicate by `player_id`. For revision `0`, tag every initial shortlist member `added_for: "initial"` in `review_list` (including Blank GW players and completed searches yielding no news -> Python resolves `no_change`). In Step 5 revision `1`, keep all revision-0 reviews immutable and tag only newly surfaced additions `"solution_player"` or `"required_counterpart"`. Record `search: "complete" | "incomplete" | "failed"` honestly; failed or partial searches preserve restrictions and block clearances/promotions.

## 2. Proactive Source-Tier Rubric

Validate every source against [planner_source_registry.json](../../../config/planner_source_registry.json) (`source_policy_version: "1.0"`) and [ADR 0082 normalization/precedence rules](../../../docs/adr/0082/resolution.md). Unlisted domains, unverified leaks, predicted XIs, and unsourced aggregators are rejected and quarantined by `admit_observations`.

| Tier | Registry `kind` | Permitted Facts & Ceilings |
|---|---|---|
| **Tier 1** | `official_lineup`, `official_club`, `official_authority` | Direct facts within remit. Only `official_authority` emits `suspended`, `ineligible`, `restriction_lifted` (clearing each cause independently). Only `official_lineup` or unconditional Tier 1 clearance (`available_for_selection`, `fully_fit`, `start_confirmed`) within `72h` on verified injury + complete review qualifies for `hard_dnp_exception`. |
| **Tier 2** | `beat_reporter` | First-hand training, return timelines, doubts, provisional absence (`absence_expected`), `available_for_selection` / `fully_fit` / `start_ready` / `workload_restricted`, `start_expected`, `rotation_risk`, `role_lost`. Never emit `fixture_ruled_out`, `not_ready`, `start_confirmed`, or `bench_confirmed`. Two independent `origin_id`s (or explicit Tier 1) required for sustained `role_lost`. Later first-hand Tier 2 setback suspends prior Tier 1 injury clearance pending reconfirmation. |
| **Tier 3** | `injury_aggregator` (`premier_injuries`, `fantasy_football_scout`) | `return_timeline` estimates, `training_*`, `chance_*`, `assessment_pending`, `availability_possible`, `ambiguous`. Zero independent hard exclusions, clearances, or selection claims. |

**Timing, Scope & Deduplication Rules:**
- **Stated vs Published:** Set `published_at` and `stated_at` (when quote/event predates article) as UTC `YYYY-MM-DDTHH:MM:SSZ` strictly before `evaluated_at < deadline_at`. Republishing never refreshes expiry.
- **Syndication (`origin_id`):** Derive `origin_id` from original press conference, club statement, or beat report so syndicated copies count once.
- **72-hour window:** Training updates, minor doubts (`chance_*`, `assessment_pending`), and `hard_dnp_exception` clearances require `stated_at` / `published_at` within `72h` before `evaluated_at`.
- **Fixture scope:** `scope: "named"` + explicit `fixture_ids` when fixtures named (DGW fixtures resolve independently); `scope: "next"` + single upcoming Club Fixture `fixture_id` for unnamed immediate match doubts/tests; `scope: "continuing"` + `fixture_ids: []` only for continuing conditions, `return_timeline`, `suspended`/`ineligible`, or sustained `role_lost`.
- **Zero prose guesswork:** Map paraphrased claims accurately (`"could be involved"` -> `availability_possible`; `"will miss Saturday"` -> `fixture_ruled_out`; `"expected back in 2–3 weeks"` -> `return_timeline` with `interval`; never substitute midpoints or invent numeric minutes). Split compound quotes into one factual claim per observation with verbatim `excerpt`.

### Team selection

For each shortlisted player with a contested place, check the incumbent and direct challengers as required counterparts. Apply source, timing and fixture rules above in both review passes.

- Check whether recent starts covered an absence, whether the incumbent is available again and whether a reported shape change lets both play. A return to training, shared FPL position or one benching alone establishes no displacement.
- Verify each player separately. A dated Tier 1 or 2 expectation supports `start_expected` with `certainty: "expected"` for the relevant fixture. Reserve `start_confirmed` and `bench_confirmed` for explicit Tier 1 evidence. Apply sustained `role_lost` requirements above. Never infer the second fixture of a double from the first.
- If a manager confirms a full-back is fit again, record supported availability alone. Do not promote the returnee or demote the deputy without selection evidence.
- Keep incomplete pairs unresolved. One-sided rival changes allowed only for official lineups or mutually exclusive single-slot goalkeeper competition. Preserve conflicting claims for Python. Never force eleven starters, assign a formation or redistribute minutes manually.
- Explain material contests in the final report with fixture, competing players, dated sources, unresolved questions and compiler outcome. Keep narrative out of observation JSON.

### Rotation evidence

For shortlisted players, use short rest, midweek cup or European appearances, and recent benchings as search leads only. Missing coverage means unknown. Never infer rest, reduced minutes or a replacement starter from schedule alone.

- Verify original dated manager statement or first-hand report against registry, tier, timing and scope rules above. Check player, competition and target fixture. Do not carry cup selection into league fixtures or extend one claim across both legs of a Double Gameweek.
- Explicit risk of being rested for named fixture → `rotation_risk` (selection). Explicit limit on playing time → `workload_restricted` (availability). Record both only for separate supported claims. Generic “we may rotate” supports neither.
- Without qualifying evidence, record actual search outcome and omit unsupported claims. Preserve conflicting observations for Python reconciliation. Never assign minutes, stack a congestion penalty or edit CSV. Python applies existing fallback and protection rules.

## 3. Observations Payload Format (`.tmp/agent/observations_gw{gw}.json`)

Read [availability-evidence.schema.json](../../../docs/adr/0082/availability-evidence.schema.json) for closed enums before writing `.tmp/agent/observations_gw{gw}.json`:

```json
{
  "evaluated_at": "YYYY-MM-DDTHH:MM:SSZ",
  "review_list": [
    {"player_id": 10, "search": "complete", "added_for": "initial"}
  ],
  "observations": [
    {
      "id": "obs_10_gw17_clear",
      "player_id": 10,
      "source_id": "club_official_arsenal",
      "source_url": "https://www.arsenal.com/...",
      "origin_id": "arsenal_presser_2026_12_18",
      "published_at": "2026-12-18T13:30:00Z",
      "stated_at": "2026-12-18T13:15:00Z",
      "fixture_ids": [161],
      "claim": "available_for_selection",
      "certainty": "confirmed",
      "return_window": null,
      "excerpt": "Verbatim short quote supporting claim",
      "absence_reason": null,
      "scope": "named",
      "dimension": "availability"
    }
  ]
}
```
Optional top-level key `"role_history"` (`list[dict]`) tracks GKP/role incumbent vs challenger counts (`player_id`, `club_id`, `position_id`, `consecutive_starts_over_available_incumbent`, `starts_during_incumbent_absence`, `incumbent_id`, `incumbent_fit`) when GKP contest exists; preserve unchanged in rev-1.

Required per-claim constraints enforced by Python:
- `start_confirmed`, `bench_confirmed`, `fixture_ruled_out`: `certainty: "confirmed"` and non-empty `fixture_ids`.
- `fixture_ruled_out`, `not_ready`, `absence_expected`: non-null `absence_reason`.
- `suspended` -> `absence_reason: "suspension"`; `ineligible` -> `absence_reason: "ineligible"`.
- `return_timeline`: `return_window` object (`kind`: `"exact" | "estimate" | "interval" | "event" | "unknown"` with `earliest`/`latest` ISO dates for dated kinds, `event_id` for `"event"`, nulls for `"unknown"`).

## 4. Deterministic Compilation, Precedence & Revision-1 Rules

Python compiles fixture-grained `data/planner/xmins_override.csv` (`player_id,gameweek_id,fixture_id,xmins`) deterministically per [ADR 0083](../../../docs/adr/0083-deterministic-minutes-compiler.md):
- **Precedence:** `Tier 0 Protected 0m exclusions` (survives all inputs including `--base-csv`) -> `Tier 1 Receipt-compiled trajectories` (`hard_dnp_exception` lifts Layer 2 immediate `0.0m`) -> `Tier 2 Layer 3a dated-injury continuity` (fringe `has_tenure=False` never exceeds baseline `B`; tenured post-return monotonicity) -> `Tier 3 Layer 2/1 fallback` (`--base-csv > 0`, else `SP_Soft_Shield_M1`, else native Champion; `unresolved` concerns cap at `B`).
- **Ramp clock & BGW/DGW:** Recovery steps advance per playable Club Fixture (Blank GWs emit zero rows; Double Gameweek fixtures compile independently; unequal DGW fixtures block shared GW-total conversion).
- **Command:** Assemble and compile with `--observations-file` + `--emit-evidence` (and `--parent-evidence-file` for Step 5 rev-1), or replay with `--evidence-file`. Omit `--set` and `--set-gw`.
- **Fallback:** If live receipt verification fails, run `uv run python -m commands.injury_triage --target_gw <gw> --horizon <h> [--base-csv <path>] --output data/planner/xmins_override.csv --json` (`broad_pool_shield_fallback`) and report fallback mode in Section 1.

## 5. Shadow Comparison (Only When Requested)

When requested, run `uv run python -m commands.transfer_scouting --target-gw <gw> --horizon <h> [--base-csv <path>] --shadow [--shadow-budget 30]`. Budget counts extra players after protected checks. Inspect `shadow.v2.rows` for fixture evidence, counterpart hypotheses, priority and deferrals. Flag unresolved protected checks explicitly. Signals and sensitivity estimates authorize review only.

Review `shadow.audit.blind_ids` once with approved pre-deadline sources. Give reviewer only shuffled list and player identities. Keep `outside` sampling key separate until adjudication. Record verified, unresolved and incomplete checks locally. Log searches, source reads, elapsed time and available usage. Report overlap, missed changes, forecast and first-action differences only where measured. Never feed shadow-only observations into production receipt, overrides or solution. See [replay protocol](../../../docs/research/transfer-planner-v2/discovery-replay.md).
