# Transfer Planner V2 — minutes research plan

**Updated** 2026-12-23T14:07:00+07:00
**Data stamp** Design baseline `97371805`, 2026-12-23. [Development replay](discovery-replay.md) covers 2025–26.
**Season** Multi-season
**Status** Phase 1 [shadow replay](discovery-replay.md). [Live review criteria agreed](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/413#issuecomment-7983626234). Phase 2 shared refresh design agreed in principle, implementation pending.
**Purpose** Determine whether better discovery, team selection and workload estimates improve Transfer Plans.
**Scope** Participation forecasts, review selection, evidence reconciliation and decision value.
**Related** [Roadmap](../../../ROADMAP.md) · [Operational handoff](../../product/transfer-planner-v2.md) · [Phase 1 map](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/411)
**Artifacts** No runs yet. Keep future aggregate evaluation companions beside this note. Keep player evidence, private squads and live reports local.

## Sources and findings

- [Scouting](../../../commands/transfer_scouting.py), [tests](../../../tests/test_live_transfer_scouting.py) and [review guide](../../../.agents/skills/transfer-planner/minutes-review.md). Guide describes scenario impact priority. Production position quotas prioritize supplied events then positive projected points. Standard command omits role events. Recent-role ordering affects shadow comparator. Existing zero-point test supplies evidence explicitly.
- [Participation model](../../../models/learned_start_challenger.py) and [current inherited decay](../../../models/bundle_310_all3.py). Learned start adjustment shrinks over horizon. [Earlier screen](../candidate-ideation/e1-layer1-minutes-screen.md) and [bundle filter](../non-minutes-legacy-retest/minutes-goals-historical-filter.md) support comparison against current baseline. Bundle qualification cannot isolate optimal decay.
- [Internal baseline](../../../features/internal_xmins.py), [compiler](../../../features/minutes_compiler.py) and [compiler contract](../../adr/0083-deterministic-minutes-compiler.md). Preserve availability exclusions, fixture keys and evidence precedence.
- [Candidate Ledger](../candidate-ledger/candidate_ledger.csv). Nearest mechanisms include standalone 0.70 horizon decay (open), roster-share shrinkage (inconclusive) and uniform short-rest penalty (dead, revisit date 2027-09-30). Recheck matching rows and locks before testing.

## System design at a glance

**Recommendation** Keep the three Minutes Cascade responsibilities. Test whether looking for selection changes across every club before ranking transfer targets catches cases that individual exceptions miss. Keep web checks selective. A player can qualify for investigation without earning more minutes or a transfer.

| Responsibility | Current input and output | Proposed extension | Evidence needed |
|---|---|---|---|
| Layer 1 · Player participation | Player history → chances of starting, coming on or missing out, conditional durations, 60-minute probabilities and scoring rates | Let credible gains and losses persist for different lengths of time | Better calibration by horizon and decision value with scoring assumptions fixed |
| Layer 2 · Minutes baseline | External minutes when supplied, otherwise internal availability, recovery and goalkeeper adjustments with native fallback | Test team selection per fixture, then conditional workload | Feasible lineups, better forecasts and safe fallback when inputs conflict |
| Layer 3 · Evidence | Bounded review → dated facts → deterministic fixture overrides | Discover uncertainty before ranking and revisit affected competitors together | Verified changes, reproducible outcomes and manageable search cost |

The solver consumes final projections. Keep its objective and risk treatment fixed for these comparisons. Review any double counting of minutes risk separately after participation forecasts qualify.

### Current behavior and the two ways to miss a player

1. **Detection.** [Recent-role logic](../../../commands/transfer_scouting.py#L53) compares the last two fixture rows with up to four preceding rows. A substitute appearance can depress the recent average even after several starts. A first start may trigger an alert without establishing a lasting promotion.
2. **Admission.** [Market ranking and queue](../../../commands/transfer_scouting.py#L82) compute the signed change in three-Gameweek expected points under a temporary minutes scenario. Only the opening two Gameweeks receive explicit adjustments, at full then half weight. Absolute impact orders role signals. The standard position-based queue gives priority to supplied events by minutes impact, then fills from positive projected points in market order. A calculated role signal alone gets no reserved place. The [standard command](../../../.agents/skills/transfer-planner/SKILL.md#L56) omits the optional role-event file.

Production market limits are four goalkeepers, ten defenders, ten midfielders and six forwards. The existing shadow comparator has 18 places and lets recent role signals take up to half before filling from points. A straight comparison mixes two effects, queue size and selection policy. Add an equal-capacity comparison to isolate ordering. Keep the original comparison visible.

### Proposed weekly sequence after validation

The [current skill](../../../.agents/skills/transfer-planner/SKILL.md) has six steps. The following eight steps describe a possible end state across all five deliveries. Phase 1 runs discovery alongside the existing path. It cannot write production inputs.

```mermaid
flowchart TD
    A[Freeze deadline inputs] --> B[Player participation]
    B --> C[Minutes baseline and eligible team forecasts]
    C --> D[Find changing roles across clubs]
    D --> E[Review selected players and direct rivals]
    E --> F[Compile facts by fixture and reconcile affected selections]
    F --> G[Solve and audit the plan]
    G --> H[Save forecast and compare with outcomes later]
```

| Step | Owner | Result to retain locally |
|---|---|---|
| 1. Sync | Python | Deadline, squad, schedule, availability, source timestamps, optional CSV and run settings |
| 2. Forecast players | Layer 1 | Participation distribution and expected points before overrides |
| 3. Resolve minutes | Layer 2 | Source per player and fixture, conflicts and fallback reasons. Use team and workload forecasts only after qualification |
| 4. Discover | Python | Role signals, counterpart candidates, uncertainty, transfer sensitivity and queue decisions |
| 5. Verify | Reviewer | Dated claims from approved sources, affected fixtures, unresolved searches and contradictions. No numerical minutes guesses |
| 6. Compile | Layer 3 | Protected exclusions, evidence precedence, affected competitors, revised distributions and points where supported |
| 7. Optimize and audit | Solver and reviewer | Initial decision, new evidence and at most one rerun if compiled CSV changes |
| 8. Report and retain | Python and reviewer | Deadline recommendation, horizon, unresolved risk and replayable forecast snapshot. Join settled outcomes later under evaluation rules |

Preserve existing invocation, horizon, chip controls and external CSV option. Keep normal planning usable when experimental inputs are absent. The diagram shows information flow. Late evidence must pass through the compiler again before any permitted rerun.

## Method and delivery order

Keep three responsibilities. Layer 1 predicts participation and scoring. Layer 2 supplies external or internal minutes and may later reconcile team selections. Layer 3 applies verified evidence deterministically. Separate review eligibility, numerical forecasts and solver selection. A missed review alone cannot establish forecast error or lost transfer value.

[Phase 1 · Discovery](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/411) · [Phase 2 · Live review](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/423) · [Phase 3 · Persistence](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/424) · [Phase 4 · Team XI](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/425) · [Phase 5 · Rotation](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/426)

[Decision index](../../product/transfer-planner-v2.md#wayfinder-decision-index). Maps charted upfront. Resolve design questions before delivery. Retain prior baseline if proposed change fails. No automatic promotion.

### 1. Shadow discovery and transparency

**Question** Can a bounded review find overlooked changes without sacrificing existing coverage?

- [Role eligibility](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/412). Compare current last-two versus previous-four fixture detector with proposed club-level review. Separate promotion, loss of role, temporary cover, unresolved availability and tactical rotation. Pair direct competitors. Use synthetic examples with zero projected points and no supplied event, intermittent starts, a fit incumbent returning, missing history, blanks and doubles.
- [Coverage and cost](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/414). Freeze identical inputs, compare current queue with independent role discovery before points ranking. Examine protected squad and injury checks, counterpart expansion, deduplication, tie breaks, capacity and overflow. Record eligibility, rank, exclusion reason and search outcome separately. No quota split agreed.
- [Live review criteria](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/413). Predeclare thresholds and sampling plan. Review union once against approved pre-deadline facts, blind reviewers to queue origin where feasible. Independently sample outside union by position and forecast band. Report sampling weights, missing evidence and unresolved searches. Never count unknowns as negatives. Compare paired misses and search cost. Keep hypothetical solves isolated.

**Exit** Reproducible comparison, unchanged production receipt, override CSV and solution. Hand off verified gaps and unsupported evidence states. Stop if production outputs change.

#### Agreed shadow eligibility

[Recorded decision](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/412#issuecomment-7981861845). Screen every club before projected-points filtering. Include zero-point candidates even without a supplied event. Keep supplied events distinct from detected changes.

| Route | Test setting | Interpretation |
|---|---|---|
| Sudden opportunity or loss | Retain current recent-role alerts | One change can justify investigation |
| Sustained gain | At most one start in earlier four club fixtures, then at least four in latest six | Intermittent benchings need not erase a change |
| Sustained loss | At least four starts in earlier six, then at most one in latest four | Reversed sequence catches displacement |

Use adjacent completed club fixtures in kickoff order before the deadline. Count each double separately and skip blanks. A missing row is unknown. An incomplete sustained window cannot suppress a separate sudden alert. Thresholds are provisional for shadow testing only.

**Synthetic example.** Let S mean start and B mean confirmed bench. Sequence `B B S B | S S S S B S` passes the gain test with one earlier and five later starts. The final two results alone cannot explain the change. Pair the challenger with the incumbent when a direct rival is identifiable. Confirmed absence suggests temporary cover. Selection over a fit incumbent suggests possible displacement. Unknown fitness leaves both unresolved. Never infer a rival solely from the same FPL position.

#### Agreed review priorities and comparison baseline

[Review budget decision](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/414#issuecomment-7982811084). Check freshness across all clubs. Protect squad risks, mandatory injury triage and material transfer decisions first. Then review changing roles and rivals, minutes-sensitive alternatives, finally remaining high-value players. Group rivals at highest applicable priority, deduplicate players and reuse sources. Break ties by decision impact, stale evidence first, then player ID. Log deferrals and unresolved protected checks at configurable ceiling.

Earlier illustrative split below retained only for comparison. Test adaptive review against production position quotas at equal cost. No fixed allocation adopted.

| Primary reason | Example places | Evidence to look for |
|---|---:|---|
| Transfer value | 12 | Competitive short-term points and horizon value |
| Emerging starter | 6 | Sustained promotion or sudden opportunity |
| Displaced starter or returning rival | 4 | Incumbent fitness, temporary cover and return timing |
| Rotation uncertainty | 4 | Known schedule pressure or changed formation. No unverified workload penalty |
| Transfer sensitivity | 4 | Plausible minutes uncertainty changes transfer attractiveness |

Record multiple reasons per player and count each review once. Test redistribution of unused places. Report squad, flagged players and required counterparts separately, including overlap and total searches. Thirty market candidates do not imply thirty searches. Compare verified misses at equal cost before choosing a split. A formation change or disagreement between forecasts can identify several rivals for one club-level check.

### 2. Live review and audit

**Question** Which verified facts warrant changing minutes for player and counterpart?

Compare current compiler with revised review inputs while freezing model, squad, horizon, chips and solver options. Trace availability, role evidence, external CSV positives, missing or zero cells and protected exclusions through final fixture minutes. Test unilateral and paired changes, conflicting sources, expired evidence, incomplete searches, blank and asymmetric double Gameweeks. Preserve local-only receipts and Site isolation.

**Exit** Same inputs reproduce same compiled digest. Incomplete search alone cannot promote a player. Append-only revision, at most one rerun on changed CSV, explicit residual uncertainty and tested rollback to original queue. Compare changed first actions and realized value separately. Hand off forecast errors remaining after evidence corrections.

#### Shared refresh and data storage

**Phase 2 direction.** Keep production code and scheduled workflows on personal repository `main`. Share one official ingestion per refresh across Site and planner. Separate downstream jobs, freshness clocks and failure handling. Preserve historical archives on `main`. Avoid routine live-data commits there. No deployment or storage changes in this research phase.

**Current baseline.** [Site workflow](../../../.github/workflows/update-fpl-site.yml) checks every two hours, normally skips successful batches younger than six hours and runs [official-only refresh](../../../commands/refresh_data.py) on runner. Manual `refresh` replays Git pin. [Site Worker](../../../dashboard_site/worker.mjs) reads published projections from private R2 object `dashboard/projections.json`. That object serves Site output. Runner-local raw and processed files do not automatically sync to other devices. [Validation collector](../../../.github/workflows/validation-collector.yml) maintains separate availability and validation histories.

| Proposed owner | Contents and boundary |
|---|---|
| Personal GitHub Actions | Fetch official FPL data once when due. Validate completeness. Prepare deterministic role alerts, schedule context and outstanding research questions. No scheduled Codex or background LLM calls. |
| Dedicated live storage | Prefer data-only `live-football-data` branch for compact official tables, manifest, derived alerts and reusable public football facts. Compare Git growth and retention with versioned object storage before choosing backend. Public facts describe source material, not permission to publish private data. |
| Existing data branches | Keep `availability-snapshots` and `validation-evidence` isolated for historical evidence and validation. Never overwrite them with latest planner state. |
| Private Site | Generate projections and Dream Teams from validated official snapshot. Publish complete output independently. Exclude planner research, personal overrides and squad data. |
| Local planner | Download changed public inputs, verify freshness, sync private squad locally, run targeted Codex research on demand. Keep credentials, picks, preferences, external CSVs, receipts, overrides and plans local. |

**Snapshot lifecycle**

1. Record season, observation time, fixture coverage, schema version, producing commit and content hashes. Write immutable files first. Advance latest manifest only after validation. Skip unchanged payloads while retaining last successful freshness check.
2. Let Site and planner preparation independently consume same snapshot ID. Record source ID and consumer revision with outputs. A failed Dream Team solve retains previous complete Site snapshot. Failed planner preparation must not block Site publication. Neither failure should force another official fetch when data remains fresh.
3. On any device, verify manifest, hashes, season and deadline before reuse. If missing, stale or incompatible, refresh official inputs locally or flag incomplete state. Recheck late news without forcing a Site rebuild. Keep private squad refresh separate from public hydration.
4. Sync only allowlisted public observations with source URL, publication and retrieval times, player, club, fixture scope, expiry and supersession. Revalidate each Gameweek and invalidate on new facts. Preserve prior versions for as-of replay. Merge concurrent updates by stable observation identity, prevent older writes replacing newer evidence and retain unresolved conflicts.

**Phase 2 decisions and checks.** Specify backend, retention, access controls, write ownership, expiry by evidence type and deadline freshness thresholds. Test two devices consuming identical hashes, stale and corrupt inputs, failed publication, concurrent evidence writes and recovery from last known good snapshot. Verify no private fields enter shared artifacts. Compare official fetch count and elapsed time against separate refreshes. Keep fallback until parity and rollback demonstrated.

#### Phase 2 milestones

- **2A — Shared ingestion.** Initially check every two hours and reuse validated official inputs for up to six hours for Site and planner. Generate deterministic alerts after refresh. Keep independent consumer retries. Preserve [collector](../../../.github/workflows/validation-collector.yml) checks at minutes 17 and 47 each hour, existing deadline windows and independent validation sources. Never wait for Site refresh to capture evidence.
- **2B — Cross-device sync.** Plan data-only `live-football-data` for latest official state and reusable public observations. Test storage growth, retention, stale manifests and recovery on second device. Retain `availability-snapshots` for historical availability as observed before deadlines. Retain `validation-evidence` for protected receipts, frozen slates, protocols and scorecards. Never backfill either history from latest planner state.
- **2C — Live calibration.** Trigger targeted research on demand. Compare blinded reviews against production, including role losses and incomplete checks. Require dated evidence, reproducible overrides and rollback before switching defaults. No scheduled LLM calls.

#### Champion adoption and season rollover

Separate [Wayfinder map](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/416). Planning direction only. Coordinate A1 and A2 with 2A and 2B. Preserve [annual quarantine](../../adr/0069-annual-rolling-validation-and-dual-tier-promotion.md) and [weekly selection and confirmation](../../adr/0070-weekly-planner-selection-and-champion-adoption.md).

Missing GW1–10 evidence motivated [2026–27 exception](../../adr/0078-2026-27-transitional-provisional-promotion-and-continuous-capture.md). Keep exception closed from 2027–28 onward. Preserve Provisional Active serving for qualified finalists under existing guards. Require independent live confirmation for promotion. No tuning on active validation season.

| Decision | Proposed direction and unresolved checks |
|---|---|
| [A1 Evidence coverage](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/417) | Audit capture windows, completeness, retention and gap alerts. Distinguish recoverable source gaps from missing pre-deadline evidence. |
| [A2 Season selection](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/418) | Resolve season via [lifecycle](../../../config/season_lifecycle.json) and matching frozen slate. Replace [request defaults](../../../.github/workflows/champion-adoption-request.yml) tied to 2026–27. Reject stale requests. |
| [A3 Checkpoint automation](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/419) | After settlement, automate eligible GW15, GW30 and GW38 replays and passing adoption PR requests. Define retries, deduplication, revalidation and rollback. Keep final human approval. |
| [A4 GW38 carryover](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/420) | Decide expiry, re-registration, provisional fallback and admissible evidence reuse before season end. No extra unregistered looks. |
| [A5 GW1 readiness](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/421) | Register native rules when official, freeze protocol hash before evaluation, rehearse rollover and verify capture, alerts and recovery before 2027–28 GW1. Keep collection available when promotion blocked. |

### 3. Role persistence

**Question** Does persistence conditioned on role evidence improve future starts beyond global decay?

Benchmark `p_start(h) = p_base(h) + 0.70^h × (p_learned(h) − p_base(h))` after existing mass adjustment. Offset h counts Gameweeks. Decay alone leaves opening forecast unchanged. Compare persistence of promotions and demotions separately from incumbent absences. Define cohorts only from information available at forecast time. Freeze durations and scoring rates for first comparison.

Report opening, offsets 1–2, 3–5 and 6–9 separately. Check start, substitute and DNP probabilities sum to one. Track `xMins = p_start × E[minutes|start] + p_sub × E[minutes|sub]` and analogous total probability of reaching 60 minutes. Avoid applying availability twice.

**Exit** Record historical verdict and horizon errors. Retain current model absent qualification and adoption. Hand off fixed player probabilities to team evaluation.

**Synthetic horizon example.** Hold baseline at 50% and learned estimate at 85%. The adjustment starts at 35 percentage points. After two Gameweeks the estimate is 50% + 35% × 0.49 = 67.15%. A change in decay can alter the attractiveness of a multiweek transfer while leaving the opening start probability untouched. Check whether a returning rival explains the decline before treating it as forecast error.

### 4. Team XI per fixture

**Question** Does joint selection across plausible formations improve forecasts over independent player estimates?

Compare unchanged player forecasts with feasible competing lineups per club fixture. Allow multiple tactical roles per player, unique players per lineup, eleven starters and one goalkeeper. Model substitutions consistently. Document short squads, dismissals and missing role data. Preserve external input authority and flag incompatible constraints. Keep uncertainty for scoring even when displaying a most likely XI. Distinguish from prior roster-share shrinkage.

**Exit** Check probability mass, lineup feasibility, fixture isolation and paired forecast and decision value. Retain independent fallback for unsupported fixtures. Hand off unresolved rotation errors.

#### Team selection and evidence reconciliation

Use one forecast per club and actual fixture. Twenty clubs playing once each week over ten Gameweeks would yield 200 club forecasts. Derive actual count from schedule. A postponed match has no forecast in a blank week. A double has two independently keyed selections.

For each formation, map tactical roles to plausible starters and alternatives. A winger can cover either flank but cannot occupy both simultaneously. Weight feasible lineups and sum weights of lineups containing each player to recover starting probabilities. For a single shared role, hypothetical weights of 0.70, 0.20 and 0.10 sum to one. If the first choice is unavailable, reassess remaining formations and alternatives before redistributing starts. A team may switch shape instead of promoting a direct backup.

On verified news, identify affected player, fixture and competitors. Apply eligibility and recovery constraints, reconsider feasible lineups, rebuild substitution and duration probabilities and recompute points. Check other clubs and unrelated fixtures remain unchanged except where explicitly linked by later workload. If evidence conflicts with protected exclusions or external inputs, expose the conflict and follow documented precedence. Keep a most likely XI for inspection alongside probabilities for scoring.

### 5. Workload and rotation

**Question** Does conditional workload improve selection estimates beyond team competition alone?

Audit timestamped league, cup and European minutes coverage before specifying a candidate. Separate missing appearances from confirmed rest. Use known prior workload, rest intervals, depth and managerial selection history. For later fixtures propagate plausible earlier selection and duration scenarios using only pre-deadline information. Never substitute realized future workloads. Exclude locked uniform congestion adjustment.

**Exit** Compare against same team model without workload by rest and source coverage. Report fallback frequency, uncertainty and decision value. Require missing-data fallback and historical qualification. Assess potential overlap with solver risk penalties separately, holding solver fixed throughout minutes experiments.

**Synthetic workload example.** Before Saturday, suppose a player has a 60% chance of a heavy Saturday workload and 40% chance of light use. Suppose Tuesday start probabilities are 45% after heavy use and 80% after light use. Tuesday marginal start probability is `0.60 × 0.45 + 0.40 × 0.80 = 59%`. These numbers illustrate conditional forecasting only. Test whether manager history, tactical importance, recovery restrictions and available replacements add information beyond rest alone. If cup appearances are missing, report unknown workload and retain the validated fallback.

## Forecast interpretation and proposed reporting

**Worked example, synthetic.** With start probability 0.80, substitute appearance 0.15 and no appearance 0.05, a player averaging 65 minutes per start and 20 per cameo projects for `0.80 × 65 + 0.15 × 20 = 55` minutes. If 70% of starts and no substitute appearances reach 60 minutes, the overall probability is `0.80 × 0.70 = 56%`. High start probability and modest expected minutes can coexist. Check duration separately before blaming role discovery.

For each material decision, retain an explanation with the following fields. These are proposed audit outputs, not new production receipt fields.

| View | What the next reviewer should be able to reconstruct |
|---|---|
| Role change | Previous selection pattern, competing players, evidence dates, temporary or sustained interpretation, uncertainty and missing facts |
| Queue | Signal, rank, inclusion or exclusion reason, search status and effect of the capacity limit |
| Fixture | Opponent, kickoff, baseline minutes, source, selection and workload scenarios if available, evidence correction, final minutes, start and 60-minute probabilities |
| Transfer | Expected points under baseline and alternative, changed opening move if any, principal downside and late-news sensitivity |
| Optional team appendix | Likely XI by fixture, alternatives and reasons for changes through the horizon |

Use the same inputs for each comparison. Label unavailable components explicitly. Sequential changes depend on ordering and should not be presented as independent causal effects. Keep forecasts timestamped and separate from realized outcomes.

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

Resume from [Phase 2 live review](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/423). Recheck dependencies and assignments before claiming one decision. Refresh source paths, lifecycle, ledger locks and evidence coverage before each phase. Record resolutions on tickets. For future results cite companion path and named columns, regenerate summaries from those cells and update [research index](../INDEX.md).
