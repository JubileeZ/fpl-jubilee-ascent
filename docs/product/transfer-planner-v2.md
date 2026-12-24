# Transfer Planner V2 — research design and handoff

Five maps charted. Keep three Minutes Cascade responsibilities. Map closure means design ready. Track delivery separately.

## Resume here

Read [five-phase minutes research plan](../research/transfer-planner-v2/transfer-planner-v2.md) for methods, metrics, evidence boundaries and delivery checks.

Phase 2 [shared refresh, live review and audit](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/423) decisions `2A.1`–`2C.5` are **9/9 resolved** and core modules shipped (`features/live_snapshot.py`, `features/live_sync.py`, `features/live_review_audit.py`, `commands/sync_live_data.py`, `--queue-policy v2|legacy` default `v2`). Remaining Phase 2 follow-through: 2–4 live GW post-launch blinded audit and optional Actions workflow wiring. Next design maps: Phase 3 ([role persistence](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/424)), Phase 4 ([team XI](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/425)), Phase 5 ([rotation](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/426)).

Phase 1 decisions

1. [Which role changes deserve review before points ranking?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/412)
2. [How should the shadow shortlist balance coverage and review cost?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/414)
3. [What evidence warrants moving discovery into live review?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/413)

Check current ticket status on GitHub. Follow “Blocked by” links across maps. Design can proceed ahead of delivery. Keep incumbent whenever upstream alternative fails qualification.

## Wayfinder decision index

### [Transfer Planner V2 — Phase 2: Shared refresh, live review and audit](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/423)

| Decision | Prerequisites at charting |
|---|---|
| [2A.1 — When can the Site and planner share one official fetch?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/427) | None |
| [2A.2 — What makes a snapshot safe for independent consumers?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/428) | [2A.1](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/427) |
| [2B.1 — Which data belongs on the live branch and how long should it stay?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/429) | None |
| [2B.2 — How should two devices sync, recover and handle conflicting updates?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/430) | [2A.2](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/428), [2B.1](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/429) |
| [2C.1 — How should blinded review test whether discovery genuinely improves?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/431) | None |
| [2C.2 — Which players and rivals earn an on-demand review?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/432) | None |
| [2C.3 — Which evidence can change a player’s minutes or a rival’s?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/433) | [2C.2](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/432) |
| [2C.4 — How should verified facts reconcile with external minutes and the compiler?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/434) | [2C.3](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/433) |
| [2C.5 — What permits live rollout and how do we undo it?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/435) | [2B.2](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/430), [2C.1](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/431), [2C.4](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/434) |

### [Transfer Planner V2 — Phase 3: Role persistence across Gameweeks](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/424)

| Decision | Prerequisites at charting |
|---|---|
| [3.1 — What distinguishes a lasting role change from temporary cover?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/436) | None |
| [3.2 — What should persist across forecast horizons?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/437) | [3.1](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/436) |
| [3.3 — What evidence qualifies persistence for the team forecast?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/438) | [3.2](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/437) |

Phase 3 resolutions: [classification](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/436#issuecomment-8025962983), [persistence](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/437#issuecomment-8026303334), [qualification](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/438#issuecomment-8026621446). [Implementation handoff and evidence status](../research/transfer-planner-v2/role-persistence.md). Phase 4 uses incumbent fixture forecasts pending Phase 3 qualification and adoption.

### [Transfer Planner V2 — Phase 4: Team XI and fixture-level minutes](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/425)

| Decision | Prerequisites at charting |
|---|---|
| [4.1 — What counts as a feasible XI for a club fixture?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/439) | None |
| [4.2 — How do competing lineups produce coherent minutes?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/440) | [4.1](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/439) |
| [4.3 — Which XI constraints win when evidence conflicts?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/441) | [4.1](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/439), [2C.4](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/434) |
| [4.4 — When does joint selection improve on individual forecasts?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/442) | [4.2](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/440), [4.3](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/441), [3.3](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/438) |

### [Transfer Planner V2 — Phase 5: Rotation and workload across competitions](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/426)

| Decision | Prerequisites at charting |
|---|---|
| [5.1 — What workload history is trustworthy before a deadline?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/443) | None |
| [5.2 — When may prior workload change selection expectations?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/444) | [5.1](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/443) |
| [5.3 — How should unknown future minutes affect later fixtures?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/445) | [5.2](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/444), [4.2](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/440) |
| [5.4 — When is rotation useful enough to retain?](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/446) | [5.3](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/445), [4.4](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/442) |

## Why discovery comes first

At checkout `97371805`, `.agents/skills/transfer-planner/minutes-review.md` describes scenario-delta prioritization. In `commands/transfer_scouting.py`, production `review_queue` prioritizes supplied role events then positive projected points within position quotas. Standard invocation supplies no role-event file. Recent-role impact influences shadow comparator. Existing `tests/test_live_transfer_scouting.py` covers sourced zero-point replacement.

Separate detection from admission. Current detector compares last two fixture rows with preceding four rows. Intermittent bench use can hide sustained promotion. A detected player can still miss review. A review alone must never raise projected minutes.

## Delivery sequence and proposed checks

### 1. Shadow discovery and review transparency

Scan all clubs locally before points ranking. Pair challenger with incumbent. Distinguish temporary cover, displacement while fit, returning competition and uncertain formation changes. Test synthetic zero-xP challenger without supplied evidence, interrupted starting run, missing availability, blank and double Gameweeks. Debate protected review capacity, transfer sensitivity and overflow. No fixed quotas agreed.

Compare production and proposed queues on identical inputs. Research union once using approved sources. Independently sample outside both queues to detect shared misses. Retain local inclusion, exclusion and incomplete-search reasons. Compare verified misses, extra searches, time and hypothetical first-action differences. Require unchanged production receipt, fixture CSV and solution. Define acceptance thresholds before comparison.

### 2. Live review and audit

Planner hydrates fresh shared Official tables into run directory with local squad files. V2 `candidate` drives review. Protected checks survive discretionary limits. Local audit keeps separate immutable revisions per scouting report. Live blinded audit and shared branch publication verification pending.

Integrate qualified queue with squad and injury obligations. Deduplicate paired reviews. Record dated facts only. Reconcile affected fixtures through Deterministic Minutes Compiler. Explain external CSV coverage, zeros, fallback and protected exclusions. Require deterministic replay, explicit unresolved cases, append-only audit, at most one changed-CSV rerun and rollback to prior queue. Preserve Site isolation.

### 3. Role persistence

Compare Layer 1 learned start adjustment against current weight `0.70^h` at Gameweek offset h. Weight applies to learned-minus-baseline difference. Opening forecast unchanged by decay alone. Assess persistent gains and losses separately from temporary cover. Check start, cameo, DNP, duration and 60-minute probabilities by horizon. Retain benchmark unless qualified.

### 4. Team XI

Evaluate Layer 2 fixture-level reconciliation across plausible formations and competing players. Preserve availability guards, external input precedence and uncertainty. Check eleven expected starters, one goalkeeper and feasible substitutions per club fixture. Show likely XI for inspection. Retain participation distributions for scoring.

### 5. Rotation

Assess prior minutes, rest, alternative players and manager selection across league and cup fixtures. Require timestamped coverage and fallback for missing non-league data. Propagate possible future workloads without using realized future lineups. Respect locked blanket congestion penalty. Review solver risk separately after calibration.

## Evidence boundaries

Consult `.agents/skills/transfer-planner/SKILL.md`, ADRs 0072, 0082 and 0083. Keep squad data and receipts local. Before model work read `docs/research/EVAL-CANON.md`, `docs/testing/archive-testing.md` and `docs/research/candidate-ledger/candidate-ledger.md`. Screen matching ledger rows and locks. Use development season for design, untuned historical filter for confirmation and sealed active season only per protocol. Compare calibration, minutes error and decision value separately. No production adoption implied.
