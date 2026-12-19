---
name: review-fpl-lineup
description: Recommend a no-transfer Fantasy Premier League starting XI, formation, bench order, captain and vice-captain for one Gameweek. Use a supplied squad, reuse a verified transfer-planner squad, or pull the authenticated FPL squad.
---

# Review FPL Lineup

Maximize expected FPL points for one deadline with a fixed 15-player squad. Read FPL account data only. Deliver recommendations in chat for the user to apply. Never submit transfers, lineups, bench order, captaincy, or chip changes.

## 1. Resolve Gameweek and squad

- Use the requested season and Gameweek. Otherwise use the first open official deadline. Check the UTC timestamp and show the deadline with its time zone. For a locked Gameweek, label the review retrospective and use only evidence available before its deadline. Mark sources with unknown timing as unavailable for that review.
- **Supplied squad first:** Resolve IDs or names against official player and position data for the season. Use club or position to disambiguate. Use public data only.
- **Transfer-planner handoff second:** Use the named run or matching run from the current thread. Read its `solution.json`, player lookup and fixture projections from `data/planner/report-runs/`. Reuse the verified input squad when it applies to the requested deadline. If needed, recover it by undoing the opening buys and sells from the opening week's permanent squad. For a modeled Free Hit, use a verified permanent squad source. Use the post-move squad only when the user confirms the moves were made or explicitly requests review of the modeled squad. If intervening moves make the squad uncertain, verify it for the requested deadline.
- **Authenticated pull by default for the first open deadline:** With neither a supplied squad nor an applicable planner squad, follow transfer-planner's [credential and browser preflight](../transfer-planner/squad-fallback.md#credential-preflight). Run the evidence command in Step 2, which refreshes and verifies the fresh authenticated squad. If credentials are missing or sync fails, follow the linked Entry ID or manual squad fallback. For a locked deadline, require squad evidence from that deadline.
- Use the official deadline to identify the target Gameweek. Processed picks carry the official current Gameweek at refresh, which can still be the preceding locked Gameweek. Verify freshness against the authenticated response and refresh time.
- If needed, ask for the missing or ambiguous names, season, or Gameweek in one question. Confirm two goalkeepers, five defenders, five midfielders and three forwards with 15 distinct IDs. Treat an explicitly active chip under that season's rules.
- Capture the saved XI, formation, ordered bench, armbands and active chip from the fresh authenticated picks when available for this squad and deadline. Compare positions and armbands even when membership matches a screenshot. Otherwise label any supplied or planner baseline by source. With only 15 names, mark saved lineup unavailable and proceed.

**Done when** the target deadline, squad source and all 15 player IDs are verified and baseline availability is explicit.

## 2. Build the evidence

Run `uv run python -m commands.review_lineup` to produce the evidence JSON. Read [analysis-method.md](analysis-method.md) for command variants and source checks. Use the command's calculations in the report.

- On reruns, reuse dated form only for matching season, IDs, completed fixtures and cutoff. Refresh the saved setup, flags, role news, independent forecasts and odds for the target deadline. Identify reused evidence and stale or missing sources. Preserve the full report unless the user explicitly requests a shorter update.
- Use the command's season, last 3, 5 and 8 completed Gameweeks for all 15, plus team and opponent season, recent and venue splits. Use opponent strength and minutes to interpret changes in involvement.
- Check dated team news, role, set pieces, rotation and congestion for each relevant fixture. Prioritize fresh information likely to change an XI, captaincy or bench decision.
- Compare model forecasts, an independent points source and market probabilities where available. Preserve source forecasts and show any material adjustments separately.

**Done when** each player has a traceable fixture, availability assessment and projection or an explicit data gap.

## 3. Select the lineup

- Read the command's model optimum, baseline, individual scenarios and combined score. The fixed-squad scorer accounts for legal autosubs, goalkeeper replacement and captain fallback. Score any different final recommendation using `--replay` and `--recommendation` before quoting its cost.
- With incomplete forecasts, compare feasible XIs using the available projections and documented judgment. State how missing values affect the choice. Evaluate close selections head-to-head on recent opponent-adjusted involvement, fixture, expected minutes, role, expected points, floor and ceiling. Ignore ownership, price and reputation as selection inputs.
- Run the [same-forecast comparison](analysis-method.md#same-forecast-comparison). Show the model optimum in the comparison table. Give a different final selection only with specific evidence and the model cost where measurable. Flag any gain below 0.10 xPts as a near-tie by reporting convention. Larger margins can also be uncertain. Never infer confidence from solver precision.
- Give named pre-deadline alternatives for credible team-news changes. Recheck formation and bench eligibility for each alternative. Use the same evidence cutoff for the competing players.

**Done when** the XI and bench cover all 15 exactly once, captain and vice are distinct starters, and each material departure from the baseline is explained.

## 4. Deliver

Use these sections in order for every full review, including authenticated reruns. Lead with the final call. In the comparison section present the optimizer result before discretionary adjustments.

1. **Deadline and recommendation** — season, GW, deadline, pull time and time zone, squad source, active chip, formation, XI by position, captain, vice, reserve GK and ordered substitutes. Explain a differing processed GW stamp.
2. **Saved versus recommended** — changes and scenario table with absolute expected scores, gains and confidence. Identify model, revision, forecast time and minutes source.
3. **All 15 players** — fixture and venue, xMins, model and independent xPts, scoring and clean-sheet odds where relevant, availability, role, rotation risk and selection confidence. Give source dates and explain forecast disagreements.
4. **Form and team matchups** — show season and 3/5/8 xGI per 90 with minutes, last-five returns, xG, xA, defensive contributions and bonus. Include goalkeeper saves. Show team and opponent venue splits and recent versus season trends with sample sizes. Explain regression and fixture-specific tactical implications.
5. **Close calls and captaincy** — compare credible alternatives for the final places, including formation switches. Explain the floor, ceiling and recommendation strength for each contest. Include armband and bench reasoning and named team-news contingencies.
6. **Evidence and limitations** — cite sources beside claims, distinguish reported facts, estimates and judgment, and identify unavailable metrics. For audit requests include the local replay record.

**Done when** the user can set the team directly from the report and verify the evidence behind the close calls.
