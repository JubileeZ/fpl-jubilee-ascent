# Transfer Planner V2 — minutes research plan

**Updated** 2026-12-23T13:04:00+07:00
**Data stamp** Repository baseline `97371805`, 2026-12-23. No experimental results.
**Season** Multi-season
**Status** Draft protocol. Phase 1 decisions open.
**Purpose** Determine whether better discovery, team selection and workload estimates improve Transfer Plans.
**Scope** Participation forecasts, review selection, evidence reconciliation and decision value.
**Related** [Roadmap](../../../ROADMAP.md) · [Operational handoff](../../product/transfer-planner-v2.md) · [Phase 1 map](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/411)
**Artifacts** No runs yet. Keep future aggregate evaluation companions beside this note. Keep player evidence, private squads and live reports local.

## Sources and findings

- [Scouting](../../../commands/transfer_scouting.py), [tests](../../../tests/test_live_transfer_scouting.py) and [review guide](../../../.agents/skills/transfer-planner/minutes-review.md). Guide describes scenario impact priority. Production position quotas prioritize supplied events then positive projected points. Standard command omits role events. Recent-role ordering affects shadow comparator. Existing zero-point test supplies evidence explicitly.
- [Participation model](../../../models/learned_start_challenger.py) and [current inherited decay](../../../models/bundle_310_all3.py). Learned start adjustment shrinks over horizon. [Earlier screen](../candidate-ideation/e1-layer1-minutes-screen.md) and [bundle filter](../non-minutes-legacy-retest/minutes-goals-historical-filter.md) support comparison against current baseline. Bundle qualification cannot isolate optimal decay.
- [Internal baseline](../../../features/internal_xmins.py), [compiler](../../../features/minutes_compiler.py) and [compiler contract](../../adr/0083-deterministic-minutes-compiler.md). Preserve availability exclusions, fixture keys and evidence precedence.
- [Candidate Ledger](../candidate-ledger/candidate_ledger.csv). Nearest mechanisms include standalone `hdecay_070` (open), roster-share shrinkage `tsw_prior_s025` (inconclusive) and uniform short-rest penalty `schedule_congestion_challenger` (dead through lock period, revisit date 2027-09-30). Recheck all matching rows before design or testing. No lock override.

## Method and delivery order

Keep three responsibilities. Layer 1 predicts participation and scoring. Layer 2 supplies external or internal minutes and may later reconcile team selections. Layer 3 applies verified evidence deterministically. Separate review eligibility, numerical forecasts and solver selection. A missed review alone cannot establish forecast error or lost transfer value.

One Wayfinder map per delivery. Resolve design questions, deliver separately, then chart next map using retained evidence. Each later phase can retain prior baseline if proposed change fails. No automatic promotion.

### 1. Shadow discovery and transparency

**Question** Can a bounded review find overlooked changes without sacrificing existing coverage?

- [Role eligibility](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/412). Compare current last-two versus previous-four fixture detector with proposed club-level review. Separate promotion, loss of role, temporary cover, unresolved availability and tactical rotation. Pair direct competitors. Use synthetic examples with zero projected points and no supplied event, intermittent starts, a fit incumbent returning, missing history, blanks and doubles.
- [Coverage and cost](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/414). Freeze identical inputs, compare current queue with independent role discovery before points ranking. Examine protected squad and injury checks, counterpart expansion, deduplication, tie breaks, capacity and overflow. Record eligibility, rank, exclusion reason and search outcome separately. No quota split agreed.
- [Live review criteria](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/413). Predeclare thresholds and sampling plan. Review union once against approved pre-deadline facts, blind reviewers to queue origin where feasible. Independently sample outside union by position and forecast band. Report sampling weights, missing evidence and unresolved searches. Never count unknowns as negatives. Compare paired misses and search cost. Keep hypothetical solves isolated.

**Exit** Reproducible comparison, unchanged production receipt, override CSV and solution. Hand off verified gaps and unsupported evidence states. Stop if production outputs change.

### 2. Live review and audit

**Question** Which verified facts warrant changing minutes for player and counterpart?

Compare current compiler with revised review inputs while freezing model, squad, horizon, chips and solver options. Trace availability, role evidence, external CSV positives, missing or zero cells and protected exclusions through final fixture minutes. Test unilateral and paired changes, conflicting sources, expired evidence, incomplete searches, blank and asymmetric double Gameweeks. Preserve local-only receipts and Site isolation.

**Exit** Same inputs reproduce same compiled digest. Incomplete search alone cannot promote a player. Append-only revision, at most one rerun on changed CSV, explicit residual uncertainty and tested rollback to original queue. Compare changed first actions and realized value separately. Hand off forecast errors remaining after evidence corrections.

### 3. Role persistence

**Question** Does persistence conditioned on role evidence improve future starts beyond global decay?

Benchmark `p_start(h) = p_base(h) + 0.70^h × (p_learned(h) − p_base(h))` after existing mass adjustment. Offset h counts Gameweeks. Decay alone leaves opening forecast unchanged. Compare persistence of promotions and demotions separately from incumbent absences. Define cohorts only from information available at forecast time. Freeze durations and scoring rates for first comparison.

Report opening, offsets 1–2, 3–5 and 6–9 separately. Check start, substitute and DNP probabilities sum to one. Track `xMins = p_start × E[minutes|start] + p_sub × E[minutes|sub]` and analogous total probability of reaching 60 minutes. Avoid applying availability twice.

**Exit** Record historical verdict and horizon errors. Retain current model absent qualification and adoption. Hand off fixed player probabilities to team evaluation.

### 4. Team XI per fixture

**Question** Does joint selection across plausible formations improve forecasts over independent player estimates?

Compare unchanged player forecasts with feasible competing lineups per club fixture. Allow multiple tactical roles per player, unique players per lineup, eleven starters and one goalkeeper. Model substitutions consistently. Document short squads, dismissals and missing role data. Preserve external input authority and flag incompatible constraints. Keep uncertainty for scoring even when displaying a most likely XI. Distinguish from prior roster-share shrinkage.

**Exit** Check probability mass, lineup feasibility, fixture isolation and paired forecast and decision value. Retain independent fallback for unsupported fixtures. Hand off unresolved rotation errors.

### 5. Workload and rotation

**Question** Does conditional workload improve selection estimates beyond team competition alone?

Audit timestamped league, cup and European minutes coverage before specifying a candidate. Separate missing appearances from confirmed rest. Use known prior workload, rest intervals, depth and managerial selection history. For later fixtures propagate plausible earlier selection and duration scenarios using only pre-deadline information. Never substitute realized future workloads. Exclude locked uniform congestion adjustment.

**Exit** Compare against same team model without workload by rest and source coverage. Report fallback frequency, uncertainty and decision value. Require missing-data fallback and historical qualification. Assess potential overlap with solver risk penalties separately, holding solver fixed throughout minutes experiments.

## Metric definitions and direction

| Metric | Definition | Direction | Ideal benchmark |
|---|---|---|---|
| Verified review recall | Weighted eligible verified changes reviewed / weighted eligible verified changes in audit sample, inverse inclusion probabilities | Higher | 100% |
| Review precision | Verified relevant reviews / adjudicated reviews | Higher | 100% |
| Incomplete share | Unresolved reviews / assigned reviews | Lower | 0% |
| Review cost | Unique searches and elapsed seconds per deadline, reported separately | Lower at fixed coverage | No increase vs baseline |
| Event Brier score | Mean squared probability error against binary outcome, separately for start, cameo, DNP and 60+ | Lower | 0 |
| Minutes MAE | Mean absolute predicted minus realized minutes per player-fixture | Lower | 0 min |
| XI overlap | Correct predicted starters / 11 per club fixture | Higher | 100% |
| Fallback frequency | Fixtures reverting to baseline / eligible fixtures | Lower at fixed quality | 0% with complete inputs |
| First-action disagreement | Deadlines with different opening moves / paired deadlines | Descriptive | 0% for production parity |
| Net points delta | Candidate realized points after hits minus baseline after hits on identical evaluation window | Higher | Positive, subject to canon |

Report denominators, exclusions and uncertainty. Undefined ratios stay missing. Separate workflow diagnostics from promotion metrics.

## Decision rules and risks

Follow [Evaluation Canon](../EVAL-CANON.md), [archive rules](../../testing/archive-testing.md) and [ledger workflow](../candidate-ledger/candidate-ledger.md). Current split uses 2025-26 development, untuned 2024-25 filter and sealed 2026-27 validation. No active-season tuning or ideation. Missing historical news limits claims to reproducible inputs. Avoid hindsight labels, selection bias, double-counted risk and attributing bundled gains to one component.

Before evaluation register comparison, thresholds, calendar guards, cohort definitions and stopping rules. Apply applicable Layer 1 or Layer 2 gates, paired decision value and projection guards. Record every attempt. Keep adoption separate. No model evaluation performed for this plan.

## Agent Prompt and refresh checklist

Resume from [Phase 1 map](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/411). Recheck dependencies and assignments before claiming one decision. Refresh source paths, lifecycle, ledger locks and evidence coverage before each phase. Record resolutions on tickets. Link subsequent maps from roadmap after preceding delivery. For future results cite companion path and named columns, regenerate summaries from those cells and update [research index](../INDEX.md).
