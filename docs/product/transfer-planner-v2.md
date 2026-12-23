# Transfer Planner V2 — research design and handoff

Planning proposal · 2026-12-23 · one Wayfinder map per delivery phase. Keep three Minutes Cascade responsibilities. Chart next map after preceding delivery. Map closure means design ready for implementation. Track delivery separately.

## Resume here

Read [five-phase minutes research plan](../research/transfer-planner-v2/transfer-planner-v2.md) for methods, metrics, evidence boundaries and delivery checks.

Open [Transfer Planner V2 — Phase 1: Shadow discovery and review transparency](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/411) with `$wayfinder`. Check current blockers and assignees. Claim first available decision before work. Resolve one decision with user per session. Record resolution on ticket and link from map. Keep design questions open until resolved.

1. [Which role changes deserve review before points ranking?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/412)
2. [How should the shadow shortlist balance coverage and review cost?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/414)
3. [What evidence warrants moving discovery into live review?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/413)

Each decision depends on preceding decision. Later maps and tickets pending prior delivery evidence.

## Why discovery comes first

At checkout `97371805`, `.agents/skills/transfer-planner/minutes-review.md` describes scenario-delta prioritization. In `commands/transfer_scouting.py`, production `review_queue` prioritizes supplied role events then positive projected points within position quotas. Standard invocation supplies no role-event file. Recent-role impact influences shadow comparator. Existing `tests/test_live_transfer_scouting.py` covers sourced zero-point replacement.

Separate detection from admission. Current detector compares last two fixture rows with preceding four rows. Intermittent bench use can hide sustained promotion. A detected player can still miss review. A review alone must never raise projected minutes.

## Delivery sequence and proposed checks

### 1. Shadow discovery and review transparency

Scan all clubs locally before points ranking. Pair challenger with incumbent. Distinguish temporary cover, displacement while fit, returning competition and uncertain formation changes. Test synthetic zero-xP challenger without supplied evidence, interrupted starting run, missing availability, blank and double Gameweeks. Debate protected review capacity, transfer sensitivity and overflow. No fixed quotas agreed.

Compare production and proposed queues on identical inputs. Research union once using approved sources. Independently sample outside both queues to detect shared misses. Retain local inclusion, exclusion and incomplete-search reasons. Compare verified misses, extra searches, time and hypothetical first-action differences. Require unchanged production receipt, fixture CSV and solution. Define acceptance thresholds before comparison.

### 2. Live review and audit

Integrate qualified queue with squad and injury obligations. Deduplicate paired reviews. Record dated facts only. Reconcile affected fixtures through Deterministic Minutes Compiler. Explain external CSV coverage, zeros, fallback and protected exclusions. Require deterministic replay, explicit unresolved cases, append-only audit, at most one changed-CSV rerun and rollback to prior queue. Preserve Site isolation.

### 3. Role persistence

Compare Layer 1 learned start adjustment against current weight `0.70^h` at Gameweek offset h. Weight applies to learned-minus-baseline difference. Opening forecast unchanged by decay alone. Assess persistent gains and losses separately from temporary cover. Check start, cameo, DNP, duration and 60-minute probabilities by horizon. Retain benchmark unless qualified.

### 4. Team XI

Evaluate Layer 2 fixture-level reconciliation across plausible formations and competing players. Preserve availability guards, external input precedence and uncertainty. Check eleven expected starters, one goalkeeper and feasible substitutions per club fixture. Show likely XI for inspection. Retain participation distributions for scoring.

### 5. Rotation

Assess prior minutes, rest, alternative players and manager selection across league and cup fixtures. Require timestamped coverage and fallback for missing non-league data. Propagate possible future workloads without using realized future lineups. Respect locked blanket congestion penalty. Review solver risk separately after calibration.

## Evidence boundaries

Consult `.agents/skills/transfer-planner/SKILL.md`, ADRs 0072, 0082 and 0083. Keep squad data and receipts local. Before model work read `docs/research/EVAL-CANON.md`, `docs/testing/archive-testing.md` and `docs/research/candidate-ledger/candidate-ledger.md`. Screen matching ledger rows and locks. Use development season for design, untuned historical filter for confirmation and sealed active season only per protocol. Compare calibration, minutes error and decision value separately. No production adoption implied.
