# Lineup review methods

## Refresh and verification

For authenticated live reviews follow the [credential preflight](../transfer-planner/squad-fallback.md#credential-preflight). Run from repo root or reuse equivalent refresh verified during current review. Keep account data local. On sync failure use the linked fallback.

```bash
uv run python - <<'PYTHON'
from datetime import UTC, datetime
from pathlib import Path
import subprocess
import sys
from commands.review_lineup import authenticated_squad

started = datetime.now(UTC)
subprocess.run([sys.executable, "-m", "commands.refresh_data"], check=True)
ids, saved, chip, pulled, gw = authenticated_squad(Path("data/raw"), Path("data/processed"), started)
print(ids, saved, chip, pulled, gw)
PYTHON
```

For supplied or planner squads refresh public data only if needed with `uv run python -m commands.refresh_data --official-only`. Check the deadline again after retrieval. Reuse completed histories only for matching season, IDs, completed fixtures and cutoff. Refresh flags, training, press reports, projected lineups, odds and congestion each time. Keep historical reviews isolated from later news.

## Independent investigation

Use official histories and fixtures or the standalone `projections.lineup_review_form.build_form_evidence` for season and last 3, 5 and 8 completed Gameweeks. Include blanks and all double fixtures. Keep a compact row per player with the evidence, source date, uncertainty and provisional verdict. Screen by fixture to cover both sides. Investigate any of these signals even for a clear favorite or deep reserve.

- Reconstruct minutes chronologically across league and cups. Explain zeros, early exits and abrupt changes using injury, suspension, selection, fatigue and substitutions. Check training, manager comments, rest, teammate absences, competition, new roles and set pieces. For returning players compare a normal start, managed start, cameo and absence. Consider whether a cameo blocks a better sub.
- Flag concentrated returns, finishing outliers, penalties, unusual opposition and distorted game states. Check dismissals on **both** teams, score, keeper changes and event timing relative to the player's minutes and returns using match reports. Compare the full window with and without an influential match, recalculating rates from totals and minutes. Distinguish removing a whole match from isolating eleven-a-side play. Show both samples, minutes and impact on selection or confidence. Avoid causal claims from small samples.
- Check player-specific advantages against the likely opponent XI. Look for replacement defenders, aerial and set-piece weaknesses, space behind a high line, defensive contribution opportunities and goalkeeper shot quality versus volume. Only use tactical explanations with supporting evidence.
- Rank sources by relevance and recency. Prefer confirmed teams and official updates, then managers and credible beat reporters, independent predicted XIs, match reports, underlying metrics and markets, then analyst speculation. Use primary event reports for past events. Trace syndicated claims to one origin. Date claims, surface conflicts and explain which evidence carries more weight. Availability does not guarantee selection. Exclude post-deadline team sheets from live decisions.

## Reconcile with the model

After the provisional selection, reuse matching dated review evidence or planner projections. Verify season, GW, player IDs, fixtures, chip, timestamp, changed inputs and minutes source. Changed saved order invalidates old scenario comparisons. Distinguish individual forecasts from an optimized lineup. If missing or stale, disclose the gap and proceed with available evidence. Give verdict without requiring optimization.

Investigate surprising minutes, forecast gaps and market disagreements even for provisional bench picks. Trace relevant features, model documentation or actual inputs when needed, including recovery curves, suspension rules and planner overrides. Classify coverage as missing, captured but possibly misestimated, adequately represented or unknown. Verify actual feature activation where possible. Avoid counting the same signal twice.

Record the verdict as likely underestimation, likely overestimation, misleading form, already accounted for, unresolved or independently supported. Explain why, including the strongest competing case. Override even a large gap when evidence warrants it. Preserve original values and avoid invented start probabilities, adjusted scores or precise gains. If evidence conflicts, still choose and state what would change the choice.

## Optional quantitative audit

Only use the optimizer or replay for a requested numerical audit or explicitly requested fresh optimization. The following options belong to `uv run python -m commands.review_lineup`, which can run optimization even on replay. Default authenticated mode also refreshes the squad.

- **Supplied squad** — pass `--squad <15 official IDs>` and optionally `--target-gw <GW>`. Resolve names to IDs before running. To compare a saved assignment, pass `--baseline <JSON>`. Assignment JSON contains `lineup_ids`, `bench_ids` (reserve GK first), `captain_id` and `vice_id`. Use `--chip` for the verified active chip.
- **Planner handoff** — pass `--planner-run <snapshot path>` and `--target-gw <GW>`. Use `--squad` and optionally `--baseline` for verified actual picks when the snapshot cannot establish them. The command reads the final planner forecast and reverses opening transfers when deriving membership. The snapshot needs `gameweeks.parquet`, `players.parquet`, `fixture_projections.parquet` and `solution.json`. Supply `--forecast-at` if only the dated receipt is missing. For an older snapshot with missing identity or deadline tables, independently verify its season, squad and timestamp, then use the saved solver CSV and supplied-squad options.
- **Retrospective or imported forecast** — use a verified pre-deadline solver CSV with `--forecast-file`, `--forecast-at` (ISO 8601 with offset), `--forecast-model` and `--forecast-revision` when known. Use the matching season's tables with `--season` and `--processed-dir`. Verify dated roster information before presenting historical availability.
- **Replay** — save with `--output data/planner/report-runs/<run>/lineup-audits/<unique-name>.json`. Run `uv run python -m commands.review_lineup --replay <evidence.json>` and compare the output. Add `--recommendation <assignment.json>` to score a judgment-based lineup on the frozen forecast. Keep external sources and their timestamps with the audit.

## Sources and timing

- Use [official FPL bootstrap](https://fantasy.premierleague.com/api/bootstrap-static/), [fixtures](https://fantasy.premierleague.com/api/fixtures/), player histories at `/api/element-summary/{id}/`, the relevant season's [FPL rules](https://fantasy.premierleague.com/help/rules), and fresh local equivalents for IDs, scoring, set-piece order, news flags and league statistics. Check IDs against the correct season. Separate unflagged status from fitness and selection certainty.
- Prefer club statements, manager press conferences and official team sheets for availability. Use dated reporting such as [Fantasy Football Scout team news](https://www.fantasyfootballscout.co.uk/team-news/) for context. Identify predicted lineups as estimates. Check illness, injury, bans, role changes, cup minutes and rest days. Attribute tactical or set-piece vulnerabilities to evidence.
- For market comparisons, check the specific round, fixture, update date and probability basis. Examples include Fantasy Football Pundit's [points predictor](https://www.fantasyfootballpundit.com/fpl-points-predictor/), [goalscorer odds](https://www.fantasyfootballpundit.com/premier-league-goalscorer-assist-odds/) and [clean-sheet odds](https://www.fantasyfootballpundit.com/premier-league-clean-sheet-odds/). Treat its points and odds as related inputs. Label bookmaker margin and whether probabilities assume a start or account for selection. Official FPL EP can serve as a secondary comparison when populated and current.

## Player and team statistics

- Use completed league fixtures before the target deadline. Define windows in Gameweeks, retaining blank weeks and including all fixtures in doubles. State sample minutes and starts. Calculate xGI/90 as `90 × (sum(xG) + sum(xA)) / sum(minutes)`. Leave it unavailable for zero minutes. Record goals, assists, xG, xA, non-penalty xG, shots, shots in the box, big chances, chances created, defensive contributions, bonus and goalkeeper saves where verified. Use source definitions for unavailable metrics and keep missing values distinct from zeros.
- Compare opponents faced using their defensive or attacking record at the relevant venue and available at the evidence cutoff. Use this as context for opponent adjustment. Compare minutes and role, per-90 involvement and goals versus xG to distinguish finishing variance from a change in opportunity. Cite direct evidence for tactical explanations.
- Calculate team goals, concessions, clean sheets, xG and xGA per fixture, with season, home, away and recent splits. When reconstructing team xG from player histories, join by fixture and side, check coverage, sum player xG, and take opponent xG for xGA. Use final scores for goals and clean sheets. Report sample sizes and treat gaps between realized and expected outcomes as regression signals.

## Same-forecast comparison for requested audits

1. Freeze one unrounded forecast for all scenarios. Record season, GW, cutoff, model revision and whether minutes are native Champion or planner overrides. Keep the active chip fixed and compare gross scores before any already-incurred hits.
2. Score the saved setup and the optimizer result. For each suggested swap, exchange starter and reserve in place, preserving other slots and armbands. Also test bench reorder, captain and vice changes individually against the saved setup. If changes depend on each other for legality, group the minimum required changes and label them. Test the combined recommendation directly. Never sum isolated gains or borrow an earlier run's sensitivity.
3. For fixed setups use `projections.expected_gw_score.expected_gw_score` with a mapping of IDs to `PlayerGw(player_id, position_id, xp, p_appear)`, where xp is unconditional and p_appear equals one minus Gameweek DNP probability. Pass lineup_ids, bench_ids (GK first), captain_id, vice_id and chip. Verify all 15 IDs have inputs and a legal assignment. Cross-check the optimized setup against the optimizer's gross score to rounding precision. Investigate discrepancies before quoting gains. With missing exact inputs, label the comparison unavailable. A player xPts gap alone cannot measure a lineup change. Never brute-force all legal XIs or bench permutations with `expected_gw_score` (each call enumerates up to `2^15` appearance masks); use it only for a handful of named candidate setups, and use `commands.review_lineup` or `projections.lineup_review_scoring.score_review` when exact optimization is needed.
4. Show each scenario's score and difference from saved. The command tests a shortlist of nearby legal changes, including candidate starters screened by individual xPts. Score any additional credible alternative with `--replay` and `--recommendation`. Treat near-ties as an assessment of the tested scenarios. Explain news-based judgments separately. A replacement forecast requires rescoring all scenarios.
5. For an audit, save a unique local JSON under `data/planner/report-runs/<run>/lineup-audits/` and check that it is gitignored. Include UTC retrieval and deadline timestamps, season, GW, model, code revision, source links, exact per-player IDs, positions, xPts, xMins and DNP probabilities, active chip, saved and recommended assignments, all scenario inputs and scores. Read back and reproduce the scores. Exclude account identifiers, tokens, credentials and raw account payloads.

## Projection and lineup selection

- For a saved planner run, use the final fixture projections and matching season, Gameweek and player lookup. Keep their original timestamps and treat new news as separate evidence. Sum fixture xPts and xMins for doubles. Handle blanks according to the verified fixture schedule.
- The command generates a one-Gameweek Champion baseline from current processed data for independent runs. Use public forecasts when local data or model tooling is unavailable. For retrospective runs, use a dated pre-deadline snapshot or forecast.
- Compare xPts on the same basis. Distinguish conditional-on-start points from unconditional points, substitute appearances from non-appearance, and minutes risk from technical scoring upside. Apply current position-specific scoring. Do not add clean-sheet or scorer odds to a points forecast that already uses them. Explain numerical overrides against their original baseline.
- The command uses the existing fixed-squad optimizer. Its result is exact for the supplied forecasts and appearance independence assumptions. The projection exporter multiplies per-fixture DNP probabilities for doubles. When an older CSV lacks explicit DNP, the scorer estimates appearance probability from expected minutes and records that fallback in the inputs.
- With incomplete probability inputs, keep the available source forecasts visible and state how you choose among legal XIs. Review substitute order with minimum formation constraints in mind. Use an armband fallback based on expected points and appearance security if the captain fails to appear.
