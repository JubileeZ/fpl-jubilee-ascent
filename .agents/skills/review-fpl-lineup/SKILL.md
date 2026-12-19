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
- **Authenticated pull by default for the first open deadline:** With neither a supplied squad nor an applicable planner squad, use configured credentials and run `uv run python -m commands.refresh_data` without asking first. Follow transfer-planner's [credential and browser preflight](../transfer-planner/squad-fallback.md#credential-preflight) and verify that the current run returned matching fresh raw and processed picks. If credentials are missing or sync fails, follow the linked Entry ID or manual squad fallback. For a locked deadline, require squad evidence from that deadline.
- Use the official deadline to identify the target Gameweek. Processed picks carry the official current Gameweek at refresh, which can still be the preceding locked Gameweek. Verify freshness against the authenticated response and refresh time.
- If needed, ask for the missing or ambiguous names, season, or Gameweek in one question. Confirm two goalkeepers, five defenders, five midfielders and three forwards with 15 distinct IDs. Treat an explicitly active chip under that season's rules.

**Done when** the target deadline, squad source and all 15 player IDs are verified.

## 2. Build the evidence

Read [analysis-method.md](analysis-method.md) for source selection, calculation rules and projection comparisons.

- Calculate season, last 3, 5 and 8 completed Gameweeks for all 15. Compare team attack and defense by season, recent form, and venue. Use opposing-team strength and minutes to interpret changes in player involvement.
- Check dated team news, role, set pieces, rotation and congestion for each relevant fixture. Prioritize fresh information likely to change an XI, captaincy or bench decision.
- Compare model forecasts, an independent points source and market probabilities where available. Preserve source forecasts and show any material adjustments separately.

**Done when** each player has a traceable fixture, availability assessment and projection or an explicit data gap.

## 3. Select the lineup

- Compare all legal formations using coherent unconditional points and no-appearance probabilities when available. Reuse the repo's fixed-squad lineup scorer with the selected estimates as described in [analysis-method.md](analysis-method.md). Account for legal autosubs, goalkeeper replacement and captain fallback.
- With incomplete forecasts, compare feasible XIs using the available projections and documented judgment. State how missing values affect the choice. Evaluate close selections head-to-head on recent opponent-adjusted involvement, fixture, expected minutes, role, expected points, floor and ceiling. Ignore ownership, price and reputation as selection inputs.
- Give named pre-deadline alternatives for credible team-news changes. Recheck formation and bench eligibility for each alternative. Use the same evidence cutoff for the competing players.

**Done when** the XI and bench cover all 15 exactly once, captain and vice are distinct starters, and each material departure from the baseline is explained.

## 4. Deliver

Lead with the definitive XI by position, formation, captain, vice, goalkeeper reserve and ordered outfield bench. Include individual xPts with source labels and confidence. Follow with the close decisions and their rationale, season and recent player form, venue and team trends, and fixture implications. Link dated sources alongside the findings they support. Label reported facts, estimates and judgment. State material gaps and distinguish an exact result under fixed inputs from a judgment-based recommendation.

**Done when** the user can set the team directly from the report and verify the evidence behind the close calls.
