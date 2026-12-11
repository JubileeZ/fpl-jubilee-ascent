# Glossary — Retired Vocabulary

### Retired vocabulary

**Expected Role**:
Retired product label with values **Nailed Starter**, **Regular Starter**, **Rotation**, **Cameo**, and **Out of Contention**. Retired with **Expected Role Prior**, **XI Contention Set**, **Draft Shortlist**, **Draft Availability** (Watch/Exclude), **Role Evidence**, **Dual-Source Lineup Signals**, **Expected Role Table**, and **Expected Role Rebuild**. Participation State supplies xMins, including for the preseason MILP draft. Editorial lineups remain Research-Only Evidence. [Retirement, ingest flags, and replaced policies](../adr/0025-retire-expected-role.md) · [Former prior](../adr/0016-expected-role-prior-cold-start-minutes.md).
_Avoid_: Role-gated drafts, Role column or audit, Watch/Exclude as minutes inputs, FFS/Meerkat scrape on Refresh, required `--rebuild-roles`.

**Appearance Blend**:
Retired production mix. Was a linear appearance-count mix (weight 0 through 1 appearance, 100% current-season at 5) of Cold-Start prior and current-season observation.
_Avoid_: GW5 flip, live Feature Contract mix, dashboard-only minutes, blend_start 3 / blend_full 8

**Interactive Squad Builder**:
Retired product surface. Not a dashboard tab. A sandbox 15 is not a product object. Squad Board is the User Squad plus Squad What-If, not this. Dream Team is an Explorer overlay, not this.
_Avoid_: Roster picker, drag list, live tab name, treating Explorer as a draft sandbox, Squad Board, Squad What-If, Dream Team as a pitch 15

**Secondary Comparison Model**:
Retired comparison overlay with xP/Diff columns from Interactive Squad Builder. Explorer uses the Primary Projection Model. [Former overlay and its retirement](../adr/0011-multi-model-dashboard-comparison.md).
_Avoid_: Compare model, overlay model, Compare Models checkbox

**Decision Tree Planner**:
Visual branching scenario graph (React Flow canvas) with strict horizontal straight-line matrix layout (columns = Gameweeks, rows = branch lanes) replacing legacy linear strategy solvers. Canvas depth strictly locked to Planning Horizon. Allows creating multi-gameweek transfer decision paths from a pre-deadline Current User Squad origin, manually adjusting lineups on tactical pitch drawer, and optimizing forward branches via Highs MILP. Distinct from linear Transfer Plan Surface. ADR 0058.
_Avoid_: Solio clone, legacy Strategy Solver, linear-only transfer plan, free-form dragging, staggered-Y diagonal branches

**Plan Node**:
Discrete scenario state in Decision Tree Planner locked on straight-line grid representing specific Gameweek lineup (15 players, captain, vice-captain), transfers in/out, remaining bank, available free transfers, and evaluation metrics. Tracks dual state: `solverRecommendation` (cached MILP solution) and `lineup` (manual edits), with instant reset to solver. Child nodes inherit parent node squad and bank state. ADR 0058.
_Avoid_: leaf-only planning, resetting squad on each branch, floating canvas coordinates

**Branch Solve**:
On-demand Highs MILP optimization starting from specific parent Plan Node squad, bank, and free transfer state over remaining horizon (Horizon End - Target GW + 1), generating or updating child Plan Nodes along that straight-line branch lane without mutating sibling branches. Scored by Model Champion under chosen Risk Preset. ADR 0058.
_Avoid_: re-solving from live squad on mid-tree nodes, linear baseline solve, overwriting sibling branches

**Effective Ownership**:
Retired from product. Was Top-10k Overall captain-adjusted ownership via Official standings + entry picks crawl on Refresh. Crawl unreliable; Differentials Ranking removed with it. Research notes on Official path remain under `docs/archive/wayfinder-transfer-plan-spec/`. Not overall `selected_by_percent`.
_Avoid_: selected_by_percent as EO, shipping Top-10k EO product, pinning 10k picks

**Differentials Ranking**:
Retired from Explorer. Was EO-backed table of unowned Players. Do not fake from overall Own%.
_Avoid_: differential (bare), Mix, EO/top-10k panel, overall Own% stand-in

**Assume 90**:
Retired from Explorer product UI. Was a view-only full-90 rescale; charts/table now use xMins-weighted projections only. Switch Y-axis between xP per Gameweek (default) and Projected Rate instead.
_Avoid_: explorer Assume 90 toggle, Component Profile dual xMins|Assume 90 column

**Meaningful Live Lead**:
Retired label for the pre-ADR-0066 5% four-Gameweek lead rule. [Current active-season superiority and guard requirements](../adr/0070-weekly-planner-selection-and-champion-adoption.md) · [Certified checkpoint alphas and advisory settings](../testing/champion-adoption-pilot-report.md) · [Historical qualification rules](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md#decisions).
_Avoid_: Single-week win, 5% live promotion threshold, uncentered MBB `OR` gate, hardcoded point/guard tables, automatic promotion threshold
