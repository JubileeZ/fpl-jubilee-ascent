# Availability Evidence Receipt v1.0

Companion to [ADR 0082](../0082-planner-availability-evidence.md) · [Schema](availability-evidence.schema.json) · [Decision ticket](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/354)

## Extraction

Classify meaning across paraphrases and languages. Preserve subject, negation, modality, event time and fixture scope. Examples illustrate semantics. No phrase matching, sentiment inference or guessed probability. Split compound reports into independent facts. Preserve short verbatim support for each. Use `ambiguous` for relevant assertions without safe interpretation.

| Equivalent meanings | Claim | Limit |
|---|---|---|
| Will miss match / won't feature | `fixture_ruled_out` | Confirmed exclusion |
| Expected to miss / unlikely to feature | `absence_expected` | Provisional |
| Aiming to be back next month | `return_timeline` | Forecast only |
| Working alone / with squad / full unrestricted training / back on grass | `training_individual` / `training_group` / `training_full` / `training_unspecified` | No implied clearance |
| Still unavailable / cannot play yet | `not_ready` | Explicit exclusion |
| In contention / could be available | `availability_possible` | No clearance |
| Available for selection / cleared to play | `available_for_selection` | No start guarantee |
| Workload will be limited / minutes managed | `workload_restricted` | Explicit participation restriction |
| Fully match fit / cleared for normal workload | `fully_fit` | No selection implication |
| Late test / decision tomorrow | `assessment_pending` | No numeric probability |
| Explicit 25%, 50%, 75% chance of playing | `chance_25`, `chance_50`, `chance_75` | Appearance only |
| Fit enough to start / capable of starting | `start_ready` | Capability only |
| Will start / named in starting XI | `start_confirmed` | Named fixture |
| Expected to start / likely starter | `start_expected` | Credible first-hand evidence |
| Explicit rotation risk / named substitute / displaced as first choice | `rotation_risk` / `bench_confirmed` / `role_lost` | One benching cannot establish sustained displacement |
| Suspended / ineligible / restriction formally lifted | `suspended` / `ineligible` / `restriction_lifted` | Governing authority controls scope |

## Admissibility

- Python records review completion separately from findings. Freeze exact bounded list plus reasons for inclusion. One review per Player, including blank weeks. Retain normalized observations and rejection log. Quarantine malformed submissions separately by raw SHA-256. Unknown fields on receipt invalidate envelope. Invalid submitted claim, source, identity, time or scope rejects individual submission before assembly.
- Preserve affected dimension and fixture IDs on observations and rejections. Use `both` for coupled facts such as lineup inclusion. Python verifies claim scope. For rejected evidence, retain identifiable review target independently of malformed submission. Empty fixture list on rejection denotes review-wide issue. Use `unbound` and null Player only when attribution impossible. Never apply unbound facts to guessed Players.
- Require known season Player and applicable Club Fixtures. Parse actual calendar dates, UTC timestamps and HTTPS URLs with valid host explicitly. JSON Schema format support varies. Require publication by evaluation, evaluation strictly before deadline. Use statement time when known (no later than publication), otherwise original publication. Republishing cannot refresh claim. Count same originating assertion once via origin ID. Timezone for football calendar dates Europe/London.
- Use original reporting identity, publication and canonical source URL. Attribute direct quotes to primary record when verifiable. Group repeated reports by original statement or reporting event independently of phrasing. Without verified independence, count once. Test corroboration before discarding older, still-applicable testimony within same tier.
- Snapshot versioned allowlist by publisher, approved author or authority, club/competition scope and valid dates. Match HTTPS URL and identity. No automatic trust by domain for reporters. Exclude unverified leaks, predicted lineups and unsourced aggregation.
- Assign official team sheet distinct `source_id` with registry kind `official_lineup`, separate from general club news or manager forecasts. Verify fixture and official publication before granting lineup precedence.

| Authority | Permitted scope |
|---|---|
| Tier 1 — direct club, manager, official lineup, competition authority | Direct facts within remit. Only governing authority can clear eligibility or discipline |
| Tier 2 — named approved club beat reporters | First-hand training, return, availability, doubt and selection reporting. At most provisional absence or plausible start. Two independent origins for sustained role loss |
| Tier 3 — Premier Injuries, Fantasy Football Scout | Estimated return, training status and doubts. No independent hard exclusion, clearance or selection |

## Normalization

Use source meaning for certainty. Apply authority ceilings before admitting normalized observations. Unsupported combinations → reject with `invalid_claim`. Store original excerpt. Never upgrade by repetition.

| Claims | Certainty | Tier and interpretation |
|---|---|---|
| `fixture_ruled_out`, `not_ready`, `start_confirmed`, `bench_confirmed` | confirmed | Tier 1. Tier 2 first-hand exclusion or start report supports at most `absence_expected` or `start_expected`. No bench inference |
| `suspended`, `ineligible`, `restriction_lifted` | confirmed | Competent Tier 1 authority only |
| `available_for_selection`, `fully_fit`, `start_ready`, `workload_restricted` | confirmed | Tiers 1–2. Hard DNP exception has stricter gate below |
| `absence_expected`, `start_expected` | expected | Tiers 1–2 |
| `rotation_risk`, `role_lost` | possible or expected for risk, confirmed for loss | Tiers 1–2, corroboration required for Tier 2 loss |
| `training_*`, `chance_*`, `assessment_pending` | confirmed fact of training, stated chance or pending test | Tiers 1–3. Training alone cannot establish clearance or exclusion |
| `availability_possible`, `ambiguous` | possible | Tiers 1–3 within remit. Conditional availability → unspecified doubt. Ambiguous evidence alone → unresolved |
| `return_timeline` | confirmed, expected or possible | Tiers 1–3. Tier 3 estimates only. Timeline retained separately from exclusion |

## Time and precedence

1. `named` covers only identified fixtures. For short-lived claims without named fixture, bind `next` once to next identifiable Club Fixture after statement using frozen schedule. Reject ambiguous binding. Never roll forward on replay. Reserve `continuing` (empty fixture list) for explicit ongoing conditions, sustained roles or timelines. Never expand one-fixture claim to second fixture. Restrict training, doubts and injury exceptions to inclusive 72 hours before evaluation. Reassess tactical role each GW.
2. Exact and single estimated dates store equal endpoints. Intervals retain both inclusive bounds in ascending order. Anchor relative weeks on statement date. Month denotes full calendar month. Event-relative windows retain frozen event ID. Unknown dates retain null endpoints. No window means no timeline assertion. No automatic readiness at boundary. Forecast window may inform future recovery. Once earliest boundary arrives without clearance, mark concern unresolved for review.
3. Compare applicable assertions per fact. Higher authority wins unless later confirmed development changes underlying condition. Within tier use latest statement. Equal-ranked simultaneous compatible estimates intersect. Disjoint estimates or incompatible tied assertions yield unresolved on affected dimension. Preserve superseded and rejected IDs. No ordering by prose or ingestion sequence.
4. Keep FPL status and chance in frozen availability inputs. For live immediate hard DNP apply [ADR 0082 exception rules](../0082-planner-availability-evidence.md#decision). Require complete review, verified injury, named fixture and unconditional Tier 1 `available_for_selection`, `fully_fit`, `start_confirmed` or official lineup inclusion. Capability, training or conditional language never qualifies. Later credible first-hand Tier 2 setback suspends clearance pending fresh confirmation. Retain original restriction without treating report itself as confirmed exclusion.
5. Store one `absence_reason` per cause observation, null for unrelated facts. Use `unknown` for unspecified cause. Resolution lists remaining distinct causes, plus separate `hard_dnp_exception` array of applied clearance types. Empty arrays mean none. Link supporting IDs for each exception. Governing clearance must match cause and fixture. Enforce every remaining binding restriction after all overrides. An expected absence or projected return alone cannot create hard DNP.

## Fixture decisions

- Confirmed exclusion with known return boundary → `ruled_out_until`, otherwise `ruled_out_unknown`. Training plus explicit continuing unavailability → `training_not_ready`. Training alone preserves prior exclusion within scope. Expected absence → `absence_expected`. Late assessment → `doubt_unspecified`. Explicit chance → matching `minor_doubt_*`.
- Apply confirmed exclusions first. Tactical rest excludes named fixture only, preserves underlying role and never triggers injury recovery. Possible rest → rotation risk only. Keep speculative timelines distinct from confirmed absence. Never extend exclusion beyond stated scope.
- Available with explicit restriction → `comeback_managed`. Explicit normal workload clearance after injury → `comeback_ready`. Other confirmed availability → `available`. Start readiness alone cannot establish starting selection or lift hard DNP. Training or a forecast alone leaves active concerns unresolved absent continuing exclusion.
- Confirmed start, probable start, explicit rotation, confirmed bench or sustained loss of place → `starter_confirmed`, `starter_plausible`, `rotation_risk`, `bench_confirmed` or `tactical_dropped`. Require explicit Tier 1 or corroborated Tier 2 for sustained loss. No injury-cover inference for any position.
- Prefer official lineup over earlier selection forecasts. Fixture-specific confirmation overrides sustained role assessment for that fixture alone. If binding exclusion survives, conflicting start or bench claim stays in evidence, selection becomes `unresolved` and exclusion wins.
- Review goalkeeper rivals together. Two consecutive league starts ahead of available incumbent support plausible start. Starts during rival absence never establish displacement. Uncertain incumbent fitness or unresolved contest → disputed selection. Resolve competing confirmed keeper starts by official lineup then applicable precedence. Unbroken tie → both unresolved. Never confirm two starting goalkeepers for one club fixture.
- Review `complete` requires all prescribed checks. Record `failed` for unavailable search and `incomplete` for partial coverage. Both preserve restrictions and confirmed exclusions, withhold positive clearance and starter promotion, and mark uncovered concerns unresolved. Rejecting sole relevant evidence leaves concern unresolved. Successful empty search without concern yields no change.
- Unaffected dimension → `unchanged`. Outstanding concern without adequate evidence → `unresolved`. Preserve independent findings. Disputed selection blocks automatic restoration to historical starter minutes. Confirmed exclusion remains binding.
- Fixture outcome precedence — any unresolved dimension → `unresolved`, both unchanged → `no_change`, otherwise `resolved`. Player summary prioritizes unresolved, then resolved, then no change. Failed review or outstanding concern without usable evidence → unresolved. Blank GW contributes no fixture rows. No invented news for successful empty review.

## Replay

- Freeze canonical input snapshots locally by SHA-256. Require matching schema, resolver version, source policy, availability (including restriction cause), fixtures, review list and role history. Recompute and compare all results and coverage. Validate every in-horizon Player–fixture pair exactly once. Never read fresh news during replay.
- Reject duplicate JSON keys, reused observation or rejection IDs, dangling references, overlapping supporting and rejected IDs, repeated Player reviews, mismatched review sets and duplicate fixture keys. Require supporting IDs to reference accepted observations for same Player. Rejected IDs may also reference inadmissible submissions. Enforce fixture membership and snapshot integrity independently of schema checks.
- Semantic digests use SHA-256 over canonical UTF-8 JSON with keys sorted, compact separators, UTC instants normalized and set-valued arrays sorted by canonical bytes. Preserve chronological sequences in history.
  - Input covers run context (season, GW, horizon, evaluation, deadline), snapshots and versions.
  - Evidence covers Player-keyed search coverage, normalized observations and semantic rejections (`player_id`, `dimension`, `fixture_ids`, `reason`). Retain stable authority and origin identities. Exclude incidental IDs, raw digests, URLs, excerpts and prose.
  - Resolution covers fixture keys, both states, outcome, causes, window and exceptions, plus Player outcomes. Exclude evidence references and explanatory text.
- Revision zero has null parent and `added_for=initial`. One corrective revision points to SHA-256 of complete prior receipt bytes. Preserve parent, original observations and original review membership. Append evidence and only newly surfaced `solution_player` or `required_counterpart` reviews. Record trigger in review-list snapshot, refresh digest and recompute all findings at new pre-deadline cutoff. Freeze other snapshots, season, GW, horizon, deadline and policy. No backdating or second scouting cycle.
- No direct minutes. Require fixture-specific compilation for asymmetric Double Gameweeks. Until supported, block conversion to shared GW totals and report limitation. Preserve protected exclusions after all overrides, including external CSVs.

## Acceptance examples

| Scenario | Required result |
|---|---|
| Manager rules Player out indefinitely, later full training photos | Exclusion retained, no clearance |
| Manager says training resumed but still unavailable | Training not ready |
| Return estimate arrives without update | Renew review, no inferred fitness |
| Four goalkeeper starts while incumbent injured | No promotion from cover alone |
| Manager says 2–3 weeks, aggregator names day 18 | Preserve manager interval |
| Healthy Player reviewed, no relevant news | Both unchanged, no change |
| Fit enough to start vs will start | Only latter confirms selection |
| Out Saturday, available Wednesday | Two independent fixture resolutions |
| Fresh club injury clearance vs FPL zero | Record narrow exception only with verified injury cause |
| Three syndicated copies of one reporter claiming displacement | Insufficient for tactical drop |
| Tied contradictory selection with confirmed exclusion | Preserve exclusion and disputed selection |
| Identical claims in different order or phrasing | Equal semantic digests with same inputs and origins |
| "He can start" and "He is fit enough to start" | Same capability claim |
| "He hasn't been ruled out" | No exclusion or clearance inferred |
| "He'll return to training in two weeks" | No match return date inferred |
| "In contention" vs "available for Saturday" | Only latter eligible for injury exception |
| Tier 1 clearance followed by first-hand Tier 2 setback | Suspend exception pending fresh confirmation |
| Unnamed late test before two fixtures | Next identifiable fixture only |
| Demoted starter confirmed for Saturday | Confirm Saturday, preserve underlying role afterward |
| Confirmed rest Saturday | No injury ramp, no sustained displacement |
| Injury cleared, suspension active, manager promises start | Keep suspension, disputed selection, zero minutes |
| Incomplete review with positive clearance | Withhold exception, preserve restrictions |
| Two confirmed keepers without tie-break | Both selections unresolved |
| New Free Hit keeper in correction | Add keeper and required rival with provenance |
| Saturday excluded, Wednesday cleared | Never split positive GW total across both |
| Empty completed review vs sole relevant claim rejected | Different evidence digests, no change vs unresolved |
| Official team sheet contradicts earlier club forecast | Distinct source identities, team sheet wins selection |
