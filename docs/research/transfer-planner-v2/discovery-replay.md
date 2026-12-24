# Phase 1 discovery replay

## Protocol fixed before scoring

Development 2025–26 only. Replay GW1–38 from official archive, current production, legacy shadow, proposed queue at 30 and 18 places. Same market inputs per deadline. Preserve actual queue sizes and flag underfill. No private ownership or reconstructed manager statements. Separate discovery from confirmed news. Never substitute current squad, availability or future prices for missing history.

Primary diagnostic population: market player-deadlines with ten prior and three subsequent recorded fixture rows. Compare earliest six of those ten with next three starting at deadline. Gain = at most two earlier starts and at least two subsequent starts. Loss = at least four earlier starts and at most one subsequent start. Also report immediate six-prior baseline without lag as sensitivity. Count starts, including doubles and recorded zero-minute rows. Skip blanks. No future match outcomes in selection. Missing windows excluded and reported. Repeated deadlines count separately.

Score every eligible outcome, including outside all queues. Report gain and loss separately. Report signed paired recall difference with descriptive 95% interval from 2,000 paired non-wrapping five-deadline block bootstrap draws, seed 413. Avoid independent-player significance claims. Stop on leakage, broken replay or production changes. No fixed improvement threshold. Role outcomes cannot establish pre-deadline discoverability or transfer value.

## Scope and limits

Run `uv run python -m commands.evaluate_discovery` from repo root with 2025–26 archive and local compressed bootstraps from [mirror manifest](../../../config/dev_mirror_2025_26_manifest.json). No live fetches. Check receipt digest, deadline and active event before use. Reproduce current 10-Gameweek scouting horizon clipped to season end. No external minutes or role-event file. Rebuild historical price, club and availability from each dated bootstrap. Filter past matches before origin deadline. Preserve only aggregate CSVs.

**Retrospective comparison.** Archived schedule contains final fixture rearrangements and difficulty ratings. Completed performance rows can include corrections or data unavailable at issue time. Temporary packages use bootstrap timestamps to supply historical availability to feature builder. Those timestamps do not certify schedule or publication lag. Manifest admits only GW1–7 as contiguous complete origins. No claim of strict point-in-time performance. No verified squad, news adjudications, search cost, transfer plan or solver delta in this experiment.

Use historical market only. Hold mandatory tier flags outside discretionary capacity in every arm. Exclude unavailable market statuses as in production. No estimate of private squad coverage. Replay production ranking and legacy comparator, then allocate 30 and 18 extra places respectively in V2. Verify selected groups repeat exactly and protected market players survive. Compare same eligible player-deadlines per arm. Current club alerts can differ from player-level outcome windows after transfers.

## Metric definitions

| Measure | Formula | Direction and ideal |
|---|---|---|
| Recall | Sum of selected gain and loss labels divided by all gain and loss labels | Higher, 100% |
| Signed difference | 100 × (shadow recall − same-capacity control recall), percentage points | Higher, maximum 100 × (1 − control recall) |
| Precision among observable picks | Hits / selected player-deadlines with complete windows | Higher, 100% |
| Missed by all | Changed player-deadlines outside union of all four selections | Lower, zero |
| Underfilled | Deadline with fewer discretionary selections than capacity | Diagnostic only, zero for full queues |

Bootstrap same contiguous deadline blocks for numerator and denominator, discarding draws with no labeled changes. Intervals describe sampling variation under overlapping windows. They cannot correct missing historical evidence. A sustained role alert can appear at multiple deadlines. Counts measure review opportunities, not unique players.

## Independent review protocol

Live shadow reports include a shuffled list for blinded review. Add up to twelve extra checks from outside all queues. Sample club × position × next-minutes strata uniformly without replacement, then one player uniformly per selected stratum. Hold scoring key separately. Inclusion probability equals sampled fraction of strata divided by members in that stratum. Weight adjudicated outside cases by inverse probability, count union cases once. Keep incomplete evidence unknown and report sensitivity. Historical outcome comparison instead scores all observable rows including every shared miss.

Replay writes `discovery_manifest.json` with input and policy hashes, per-Gameweek cutoffs, and settings. Use [agreed live review criteria](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/413#issuecomment-7983626234). Require credible discovery improvement, unchanged production outputs, protected coverage and no increase in material incomplete reviews. Cost diagnostic only. Without dated independent verification retain production.

## Interpretation

Both capacities improve overall recall at equal queue size. Strongest improvement in role gains. With immediate prior window, shadow30 catches slightly fewer losses than production. Most changes remain outside every queue. Check displaced incumbents during blinded review. Retain live workflow pending that review.

Primary lag 4 compares starts before recent four fixtures with subsequent outcomes. Lag 0 uses immediate prior window. Compare shadow30 with production and shadow18 with legacy. Every queue filled across all deadlines.

## Replay results

Source [summary](discovery_summary.csv) by `lag` and `policy`. See [deadlines](discovery_deadlines.csv) for `underfilled` and protected counts.

| Lag | Queue | Gain hits | Loss hits | Hits / changes | Recall | Difference in pp (95% interval) |
|---|---|---:|---:|---:|---:|---:|
| 4 | legacy | 116 | 13 | 129 / 2781 | 4.64% | Control |
| 4 | production | 68 | 51 | 119 / 2781 | 4.28% | Control |
| 4 | shadow18 | 168 | 55 | 223 / 2781 | 8.02% | +3.38 (+2.88 to +3.81) |
| 4 | shadow30 | 272 | 112 | 384 / 2781 | 13.81% | +9.53 (+8.24 to +11.01) |
| 0 | legacy | 109 | 31 | 140 / 2535 | 5.52% | Control |
| 0 | production | 20 | 74 | 94 / 2535 | 3.71% | Control |
| 0 | shadow18 | 180 | 36 | 216 / 2535 | 8.52% | +3.00 (+2.20 to +4.02) |
| 0 | shadow30 | 271 | 71 | 342 / 2535 | 13.49% | +9.78 (+8.86 to +10.80) |
