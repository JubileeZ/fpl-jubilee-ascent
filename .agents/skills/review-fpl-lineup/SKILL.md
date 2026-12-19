---
name: review-fpl-lineup
description: Recommend a no-transfer Fantasy Premier League starting XI, formation, bench order, captain and vice-captain for one Gameweek. Use after transfer-planner for a requested deadline review or independently with a supplied squad.
---

# Review FPL Lineup

Maximize expected FPL points for one deadline with a fixed 15-player squad. Deliver a recommendation in chat. Keep squad and account changes outside this workflow.

## 1. Resolve Gameweek and squad

- Use the requested season and Gameweek. Otherwise use the first open official deadline. Check the UTC timestamp and show the deadline with its time zone. For a locked Gameweek, label the review retrospective and use only evidence available before its deadline. Mark sources with unknown timing as unavailable for that review.
- **Supplied squad:** Resolve player IDs or names against the season's official player and position data. Use club or position to disambiguate. Use an explicit squad ahead of all saved squad data. This path needs public data only.
- **After transfer-planner:** Use the named run or the matching run from the current thread. Read its `solution.json`, player lookup and fixture projections from `data/planner/report-runs/`. Prefer the live authenticated squad when fresh and authorized. Otherwise recover the pre-transfer squad by undoing the opening week's buys and sells from that week's permanent squad. For Free Hit, use a verified permanent squad source. For a later week with intervening hypothetical moves, use a fresh or supplied squad. Use a modeled squad only if the user explicitly asks to review it.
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
