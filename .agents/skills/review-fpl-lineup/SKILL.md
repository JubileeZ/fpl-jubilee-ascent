---
name: review-fpl-lineup
description: Independently challenge projections with current team news, match context and tactics. Recommend a no-transfer Fantasy Premier League starting XI, formation, bench order, captain and vice-captain for one Gameweek. Use a supplied squad, reuse a verified transfer-planner squad, or pull the authenticated FPL squad.
---

# Review FPL Lineup

Maximize expected FPL points for one deadline with a fixed 15-player squad. Read FPL account data only. Deliver recommendations in chat for the user to apply. Never submit transfers, lineups, bench order, captaincy, or chip changes.

## 1. Resolve Gameweek and squad

- Use the requested season and Gameweek. Otherwise use the first open official deadline. Check the UTC timestamp and show the deadline with its time zone. For a locked Gameweek, label the review retrospective and use only evidence available before its deadline. Mark sources with unknown timing as unavailable for that review.
- **Supplied squad first:** Resolve IDs or names against official player and position data for the season. Use club or position to disambiguate. Use public data only.
- **Transfer-planner handoff second:** Use the named run or matching run from the current thread. Read its `solution.json`, player lookup and fixture projections from `data/planner/report-runs/`. Reuse the verified input squad when it applies to the requested deadline. If needed, recover it by undoing the opening buys and sells from the opening week's permanent squad. For a modeled Free Hit, use a verified permanent squad source. Use the post-move squad only when the user confirms the moves were made or explicitly requests review of the modeled squad. If intervening moves make the squad uncertain, verify it for the requested deadline.
- **Authenticated pull by default for the first open deadline:** With neither a supplied squad nor an applicable planner squad, follow transfer-planner's [credential and browser preflight](../transfer-planner/squad-fallback.md#credential-preflight). Use the [refresh and verification procedure](analysis-method.md#refresh-and-verification). If credentials are missing or sync fails, follow the linked Entry ID or manual squad fallback. For a locked deadline, require squad evidence from that deadline.
- Use the official deadline to identify the target Gameweek. Processed picks carry the official current Gameweek at refresh, which can still be the preceding locked Gameweek. Verify freshness against the authenticated response and refresh time.
- If needed, ask for the missing or ambiguous names, season, or Gameweek in one question. Confirm two goalkeepers, five defenders, five midfielders and three forwards with 15 distinct IDs. Treat an explicitly active chip under that season's rules.
- Capture the saved XI, formation, ordered bench, armbands and active chip from the fresh authenticated picks when available for this squad and deadline. Compare positions and armbands even when membership matches a screenshot. Otherwise label any supplied or planner baseline by source. With only 15 names, mark saved lineup unavailable and proceed.

**Done when** the target deadline, squad source and all 15 player IDs are verified and baseline availability is explicit.

## 2. Select independently

Read [analysis-method.md](analysis-method.md). Work in this order even when a projection or saved XI is already visible. Reuse verified evidence. Skip solver by default.

1. Screen all 15, including low projections and reserves, before consulting rankings. For each, record fixture, likely role, start and cameo risk, recent minutes and form in context, team news, tactical matchup and evidence gaps. Refresh time-sensitive sources. Flag anomalies automatically using the method below.
2. Investigate flagged cases, close calls and credible captains. Reconstruct influential matches, check independent sources and compare plausible minutes scenarios. Record provisional XI, bench and armbands with reasons before comparing model outputs.
3. Challenge provisional picks against existing projections. For each material difference, check model coverage, weigh strongest opposing argument and state impact on selection. Investigate large projection gaps in either direction. Preserve original forecast.
4. Choose one final setup now. Give separate high, medium or low confidence for starting likelihood and selection in each material call. High means consistent strong evidence, medium a preference with meaningful uncertainty, low a marginal call or conflicting evidence. Give named legal alternative and specific trigger for reversal. Use only pre-deadline triggers.

## 3. Check before reporting

- [ ] Verified 15 distinct players, deadline, baseline source and chip. Screened everyone for availability, injury returns, changed roles, rotation, recent opposition and unusual match conditions.
- [ ] Checked current news and relevant match reports. Contextualized exceptional performances and explained missing evidence and its impact.
- [ ] Investigated material disagreements and possible double-counting. Tested the strongest counterargument for each close call, override and captain choice.
- [ ] Reviewed bench and captaincy independently. Verified XI and every proposed switch against season and chip rules. In standard play use one GK, 3–5 DEF, 2–5 MID and 1–3 FWD totaling 11, two distinct starting armbands, reserve GK and three ordered outfield subs. Cover all 15 exactly once and check legal autosub priority.

## 4. Report in decision order

1. **Final XI** with season, GW, deadline and pull time with zone, squad source, chip, formation, captain, vice and ordered bench. Explain a different processed GW if present.
2. **What the model missed** or where it held up. Lead with the findings that affect decisions. Separate facts, forecasts and judgment.
3. **Saved / model / final** comparison when available. Explain each material difference, including where the model won. Label unavailable baselines. Preserve original xPts with model, revision, time and minutes source when known.
4. **Close calls** with evidence for both sides, floor, upside, confidence and verdict.
5. **Captaincy and bench** with alternatives and autosub consequences.
6. **Deadline watchlist** with actionable triggers and fallback if no update arrives.
7. **Supporting evidence** with dated citations alongside claims, limitations and only decision-relevant tables. Keep comprehensive screening behind the report. Mention recurring model gaps separately as possible research only when justified. Never launch research, create records or modify forecasts as part of this review.
