# Zero-Gap Default and Deterministic Digest Caching for 3-Arm Transfer Plans

Default MILP solver relative gap across live Transfer Plans (`commands.solve`, `commands.transfer_plan_scenarios`, and `/api/solve`) transitions from 1% (`gap=0.01`) to exact mathematical optimality (`gap=0.0`). The 20-minute HiGHS execution clock (`secs=1200`) remains the failsafe backstop. To prevent redundant computation when underlying inputs remain identical, a deterministic SHA-256 digest hashes operational input parquet files (`players.parquet`, `user_picks.parquet`, `user_state.parquet`) along with target gameweek, horizon, chip bookings, and champion model. If the digest matches the cached payload in `data/transfer_plan_scenarios.json`, the solution is instantly served with zero re-solve delay. CLI `commands.solve` and Decision Tree Planner `/api/solve` default to solving all 3 canonical arms (**Optimal**, **No Hit**, and **Conservative**) concurrently, streaming progressive results as each arm completes.

**Status:** Accepted. Supersedes ADR 0043.

**Considered:** Retaining 1% gap with caching (rejected: user requested exact 0% proof by default); caching solely on gameweek deadlines (rejected: misses squad edits or injury status updates); keeping CLI as single-arm only (rejected: breaks alignment with the 3-arm Transfer Plan surface and ADR 0053).

**Consequences:** `LIVE_SOLVER_REL_GAP` set to `0.0`. `commands/transfer_plan_scenarios.py` stores `data_digest` in `meta` and bypasses execution on cache hit unless `--force` is passed. `commands/solve.py` executes all 3 arms by default, streams completed arms to stdout, mirrors the Rank 1 arm to `data/solution.json`, and supports `--single` for legacy single-plan execution. `/api/solve` in `commands/dashboard.py` and `DecisionTreeCanvas.jsx` support multi-arm branch generation.

## Experimental expected FPL scoring

Run `uv run python -m commands.solve --expected-fpl-scoring --horizon 6` with HiGHS. Add `--single` for one arm. Writes `data/solution_expected_fpl.json` and, for scenarios, `data/transfer_plan_scenarios_expected_fpl.json`. Default objective and certified native replay retain existing revision.

Experimental objective credits legal ordered autosubs and probability-weighted captaincy. Bench Boost scores all 15 while submitting legal XI and ordered bench. Free Hit scores temporary squad. Existing transfer-policy terms apply. Scenario cache binds objective revision and projection CSV.

Probability flow assumes independent binary whole-Gameweek participation and signed unconditional xP. Uses explicit `<gw>_p_dnp` when present and existing xMins-based fallback otherwise. Zero-minute cards require separate forecast contract for full rules parity. Domination pruning disabled in experimental mode pending proof. Default adoption pending six-Gameweek runtime and memory validation.

Six-Gameweek comparison on 2026-12-18 used saved squad, GW16–21 `glm_def_l10_sup_k8.csv`, Strategic arm, 398 candidates after input filters, no booked chips, one thread, zero target gap, 45s HiGHS limit. Forecast used xMins fallback. Current objective returned feasible incumbent in 45.6s wall, 0.164% gap, 530 MiB peak RSS. Experimental build took 40.6s, generated 606,053 columns and 1,576,074 rows, and reached limit without incumbent in 86.3s wall, 3.33 GiB peak RSS. Wall spans model assembly and solve. Keep opt-in.

Compression rerun on same inputs and budget uses position-ordered starter flow, shared mass constraints, and only eligibility probabilities needed by remaining reserve slots. Build took 6.5s with 181,543 columns and 256,595 rows. Limit reached without incumbent at 52.2s wall, 905 MiB peak RSS. Exact scoring parity against appearance-mask enumeration across all eight formations and all six outfield bench orders per formation.

Separate warm-start probe builds a roll-only seed from owned squad with 3s seed limit, then passes 22,290 named integer values as partial hint with 42s exact solve limit. HiGHS accepted hint input, reached limit without incumbent. Warm start excluded from implementation.

Longer cold rerun of compressed model on same inputs raised HiGHS limit to 180s. Build took 6.7s. Limit reached without incumbent at 187.4s wall, 919 MiB peak RSS.

Paired full-budget rerun on same GW16–21 Strategic inputs used HiGHS 1.15.0, one thread per physical core, seed 42, 1,200s per solve. Flat weights found first incumbent at 25.9s wall, proved optimum at 88.9s, peaked at 514 MiB RSS. Shared Expected GW Score 392.5679, four transfers, zero hits. Exact flow ended at 1,208.4s wall and 1,533 MiB RSS without incumbent. Gap and Expected GW Score unavailable for exact flow. Wall figures include model assembly. Shared scorer sums undiscounted weekly expected FPL points after hits using frozen forecasts.

### Single-pass bench swap proxy

Live CLI and dashboard default to single-pass bench coefficients followed by exact fixed-squad lineup selection. Run `uv run python -m commands.solve --single --flat-bench-weights` for legacy scoring. Each week builds reference XI and bench from owned squad forecasts. Propagates whole-Gameweek availability outside optimization to estimate legal call-up probability by position and slot, conditional on appearing. Multiplies unconditional bench xP by that probability. Existing captaincy and transfer policy apply. Falls back to flat weights when no legal reference squad exists. Coverage approximation uses reference XI and earlier reserves. Native certified replay retains existing policy.

Paired GW16–21 Strategic rerun, same 398-player input, one thread, 120s solve cap, zero target gap. Both models had 24,829 columns and 15,421 rows. Flat weights proved optimum in 88.8s build plus solve. Proxy proved optimum in 22.1s. Shared exact rescoring favored proxy 392.9453 vs. 392.5679 (+0.3774 xP), with five vs. four transfers and zero hits for both. Single snapshot only.

Two-pass probe on same inputs recalculated bench coefficients from first plan's actual weekly XI and bench order. First pass 22.176s, second solve 5.399s, cumulative 27.599s including coefficient refresh, excluding shared rescoring. Both surrogate gaps zero. Shared Expected GW Score 392.9453 single pass vs. 393.2362 after second pass (+0.2909), identical transfers and zero hits. Probe only, existing single-pass implementation applies.

Additional GW16–21 comparisons, Strategic arm, one thread per case, 90s combined solve budget per method. Two-pass starts with single-pass plan and reweights from its submitted XI and bench. All solves proved surrogate optimality and took zero hits. Times include build and reweighting, exclude shared mask rescore (~6s per plan).

| Case | Flat time / EGS | Single-pass time / EGS | Two-pass time / EGS |
|---|---:|---:|---:|
| Alternate saved forecast, 347 candidates | 51.43s / 400.2619 | 30.44s / 400.4941 | 78.13s / 399.3342 |
| Rotation stress, 398 candidates | 3.90s / 375.8700 | 13.32s / 375.5947 | 20.42s / 375.4803 |
| GW16 Wildcard, 398 candidates | 43.58s / 381.8922 | 46.09s / 382.8653 | 87.77s / 380.9215 |

Alternate source `data/planner/report-runs/gw16-25-20261217T155554Z/projections.csv`. Rotation stress scaled forecast minutes and xP to 65% for six highest-GW17-xP owned outfielders across GW17–19. Wildcard forced six highest-GW16-xP owned outfielders out; flat/single/two booked 10/10/9 first-week moves. Same horizon and starting squad across cases, no realized-outcome comparison. Keep flat default and single-pass opt-in. Second pass spent more time and reduced shared EGS in all three added cases.

Fixed-squad exact lineup probe reran flat and single-pass under same case settings. Enumerated legal XI, reserve orders, captain and vice on single-pass weekly squads. Expected-score maximization under independent binary appearances; retained transfers, hits and chip decisions. Independent appearance-mask rescore matched each selected lineup. No manual lineup overrides in cases. Post-process optimized FPL score directly, without Strategic lineup penalties.

| Case | Flat solve / EGS | Single-pass solve / EGS | Exact lineup time / final EGS |
|---|---:|---:|---:|
| Alternate forecast | 51.46s / 400.2619 | 30.91s / 400.4941 | 0.80s / 402.9492 |
| Rotation stress | 3.98s / 375.8700 | 13.45s / 375.5947 | 0.91s / 377.0995 |
| Wildcard | 42.63s / 381.8922 | 46.51s / 382.8653 | 0.83s / 384.0974 |

Times exclude independent verification. All transfer solves proved surrogate optima and took zero hits. Flat squads did not receive same lineup optimization; probe measures two pipelines, cannot attribute gain to transfer selection. No planner integration.

Matched post-processing follow-up ran same exact lineup selection on flat-weight squads. Flat vs. single-pass, both with exact lineup selection (build + solve + lineup time / shared EGS): alternate 53.23s / 401.7876 vs. 31.71s / 402.9492; rotation 4.80s / 377.0995 vs. 14.37s / 377.0995; Wildcard 43.93s / 382.6032 vs. 47.34s / 384.0974. Shared EGS verification excluded from time. Supports testing combined single-pass and exact lineup pipeline on independent deadlines. Single-pass alone remains opt-in.

Live pipeline runs exact weekly lineup selection after transfer solve. Fixed effective squads, chip bookings, transfers and hits. Preserve force-bench and armband overrides. Bench Boost counts all 15 and submits legal XI. Free Hit uses temporary squad. Explicit hard opposition, double-defense, or fixed-goalkeeper constraints retain solver lineup. Exact lineup stage maximizes FPL score; Strategic audit and optimality certificate describe original transfer solve. Cached outputs bind objective revision and projections.

Promotion check used saved GW15–20 internal forecast, 356 prepared candidates, and GW15 saved Free Hit selection as counterfactual starting squad (nine players different from GW16 benchmark). Both methods received exact lineup selection and reached zero gap. Single-pass 84.01s total, 389.0146 EGS. Flat 114.89s total, 388.3278 EGS after longer budget; 90s limit returned same EGS at 0.217% gap. Both zero hits. Archived forecasts and starting-squad stress fixture, no realized-outcome trial.
