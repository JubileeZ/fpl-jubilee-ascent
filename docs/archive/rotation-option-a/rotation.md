# Rotation Option A | 2026-12-24

Closed. Retain Phase 2 multiplier 0.65 only for verified player-specific rotation risk. Schedule congestion, double fixtures and recent minutes alone trigger no reduction. LLM verifies claims. Python applies existing rules.

Exploratory, inconclusive. Lowest MAE at 0.65, lowest RMSE at 1.00. Statistical alerts cannot validate evidence quality or establish optimal multiplier. No live test, confirmation, production change or Historical Filter scoring. Prior lock schedule_congestion_challenger covers short-rest logit shifts. Here scale minutes only on recent selection signals.

Reproduce from 567c33b0 with local development mirror. Run commands.run_stage_a_and_b._forecast_for_gw per eligible origin with _prepare_filtered_seed("2024-25"), horizon 6, retain first GW glm_def_l10_sup_k8 projected_minutes. Join on player_id and fixture_id to data/archive/2025-26/processed/player_performances.parquet. See [scores](scores.csv). MAE = mean absolute forecast error, RMSE = square root of mean squared error, bias = mean forecast minus actual. Ideal zero, lower absolute values better.

1–3 PASS for GW2–7 only. config/dev_mirror_2025_26_manifest.json bootstrap and fixture capture before deadline, prior settled history finalized before deadline, local blob digests checked. GW1 lacks prior game. GW8–38 lack complete timely local inputs. 29,747 unique outcome keys, minutes 0–90 and starts binary. Available purchase-eligible outfield players with chance 100% or missing and previous GW non-start or under 60 minutes. Eligible = matched per GW 310/318/270/288/267/267. No missing matches. Includes five zero baselines.
4 PASS for native replay repeatability only. Two separate standard runs per deadline within 1e-10 minutes. No external overrides or verified evidence.
5 PASS descriptive minimum 100 forecasts, 50 players, five deadlines. Observed 1,720 forecasts, 479 players, six deadlines. Repeated players, limited independent weeks. Formal precision BLOCKED.
6 PASS descriptive arithmetic only. Multiply identical baseline rows by each rate, 1,715 nonzero forecasts affected per alternative. Rank by MAE. Regular = started at least half prior GWs. Played = positive minutes previous GW. 60+ = projected minutes at least 60. 7–8 BLOCKED for implementation or adoption.

DGW outcome audit only. Group fixtures by club and GW, order by kickoff and match first starters to second appearance records including zero minutes. GW26, 33, 36 repeat starts 16/22, 56/66, 12/22. Never use first fixture outcomes for predeadline forecasts. No usable replay origin with league kickoff gap at most 96 hours.
