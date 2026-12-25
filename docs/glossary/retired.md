# Glossary — Retired Vocabulary

### Retired vocabulary

**Expected Role**:
Retired product label with values **Nailed Starter**, **Regular Starter**, **Rotation**, **Cameo**, and **Out of Contention**. Retired with **Expected Role Prior**, **XI Contention Set**, **Draft Shortlist**, **Draft Availability** (Watch/Exclude), **Role Evidence**, **Dual-Source Lineup Signals**, **Expected Role Table**, and **Expected Role Rebuild**. Participation State supplies xMins, including for the preseason MILP draft. Editorial lineups remain Research-Only Evidence. [Retirement, ingest flags, and replaced policies](../adr/0025-retire-expected-role.md) · [Former prior](../adr/0016-expected-role-prior-cold-start-minutes.md).
_Avoid_: Role-gated drafts, Role column or audit, Watch/Exclude as minutes inputs, FFS/Meerkat scrape on Refresh, required `--rebuild-roles`.

**Appearance Blend**:
Retired production mix. Was a linear appearance-count mix (weight 0 through 1 appearance, 100% current-season at 5) of Cold-Start prior and current-season observation.
_Avoid_: GW5 flip, live Feature Contract mix, dashboard-only minutes, blend_start 3 / blend_full 8

**Interactive Squad Builder**:
Retired product surface. Not a dashboard tab. A sandbox 15 is not a product object. Distinct from former Squad Board and Squad What-If.
_Avoid_: Roster picker, drag list, live tab name, treating Explorer as a draft sandbox, Squad Board, Squad What-If, Dream Team as a pitch 15

**Secondary Comparison Model**:
Retired comparison overlay with xP/Diff columns from Interactive Squad Builder. Explorer uses the Primary Projection Model. [Former overlay and its retirement](../adr/0011-multi-model-dashboard-comparison.md).
_Avoid_: Compare model, overlay model, Compare Models checkbox

**Decision Tree Planner**:
Visual branching scenario graph (React Flow canvas) with strict horizontal straight-line matrix layout (columns = Gameweeks, rows = branch lanes) replacing legacy linear strategy solvers. Canvas depth strictly locked to Planning Horizon. Allows creating multi-gameweek transfer decision paths from a pre-deadline Current User Squad origin, manually adjusting lineups on tactical pitch drawer, and optimizing forward branches via Highs MILP. Distinct from former linear Transfer Plan Surface. ADR 0058.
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

**Player Watchlist**:
Retired Site scouting list (≤15 players synced via `/api/preferences`). Replaced by **By Gameweek** matrix and multi-select **Details & Compare** (≤4 players) in **Player Explorer**.
_Avoid_: Watchlist, Wishlist, `/api/preferences` sync, Schedule Heatmap sub-tab, Watchlist cyan ring

### Retired local dashboard and planner

Historical definitions for the UI retired by [ADR 0084](../adr/0084-private-chatgpt-sites-dashboard.md). Current usage: [private Site](../product/chatgpt-sites-dashboard.md) and [local Transfer Planner](../../README.md#weekly-loop).

**Squad Board**:
Explorer panel that draws the User Squad as pitch plus number strip. Header shows ITB, Free Transfer Bank, and Hit warning. Number strip shows per-Gameweek Squad xP as what-if (Δ vs User Squad). Shirt C/VC are Auto Captain and Auto Vice-Captain. When Official Captain differs from Auto Captain, a hint names the Official Captain. No User Squad: empty board and a Refresh CTA; Explorer table still works. Same Planning Horizon and Primary Projection Model as Explorer. Not a Transfer Plan. Not Interactive Squad Builder. Not Dream Team.
_Avoid_: Squad Builder, sandbox 15, pitch planner as a second product, inventing a 15 when User Squad is missing, Load MILP Squad, Dream Team on the pitch, treating Squad Board as Transfer Plan Surface

**Squad What-If**:
Browser-only overlay on the Squad Board. One 15 and one Starting Shape for the whole Planning Horizon. Pool-onto-slot is a same-Position transfer; a wrong-Position drop does not land. Drag on the pitch is an XI↔bench sub. Reload and Reset restore the User Squad. Does not Force Keep, Force Ban, Re-solve, or change FPL. A Hit is a warning, not applied. May carry a Rule Breach. Does not load a Dream Team. Does not load a Transfer Plan or Transfer Plan Scenario.
_Avoid_: Interactive Squad Builder, sandbox 15, Re-solve, applying Hits, persisting a second 15, per-Gameweek transfers, Transfer Plan as What-If, Dream Team as What-If, populating What-If from Transfer Plan Surface

**Rule Breach**:
Squad What-If state that violates club cap, ITB ≥ 0, or Starting Shape. Banner is noticeable; Squad xP and ITB still compute. Wrong-Position drop is refused, not a Rule Breach.
_Avoid_: illegal (unqualified), hard validation, treating a Rule Breach as a refused drop, 2–5–5–3 as a flag

**Auto Captain**:
XI Player with the highest xMins-weighted Gameweek Projection in that Gameweek. Shirt shows Horizon Start’s Auto Captain. Not Official Captain. Not manual. Not Assume 90. Not a bench Player.
_Avoid_: official C, Official Captain, manual C, Assume 90 C, horizon-total C, captaining the bench

**Auto Vice-Captain**:
Second-highest xMins-weighted Gameweek Projection in the XI that Gameweek. Mark only. No appearance chain into the extra 1×.
_Avoid_: VC expected points, C/VC minutes chain, official VC

**Squad xP**:
One Gameweek: sum of Gameweek Projection xP over the Squad Board 15, plus one extra 1× Auto Captain. Bench is included; no auto-sub. Δ vs User Squad uses Auto Captain on both sides. Component Profile is the same 15 without the extra 1×.
_Avoid_: official FPL GW score, scoring 15, Expected GW Score, Transfer Plan week score, Component Profile as captained

**Component Profile**:
Squad Board table of the What-If 15: clock xMins row plus Event Component xP per Gameweek and horizon total (xMins-weighted). Appearance xP is minutes points, not clock minutes. Not Mix. Not the selected-player card.
_Avoid_: Mix, treating Appearance xP as xMins, player-row as this table, Assume 90 dual column

**Transfer Plan Draft**:
Editable proposed transfer sequence across Gameweeks; may contain pending sales and replacement vacancies. Distinct from live User Squad and solver-generated Transfer Plan recommendation; incomplete draft is not an executable 15-player squad.
_Avoid_: User Squad (for incomplete proposal), solver recommendation (for manual or unsolved draft)

**Stale Transfer Plan Scenarios**:
Last `transfer_plan_scenarios.json` kept after Dashboard Refresh but marked `meta.stale`. Still shown on Transfer Plan Surface with a re-solve banner. Cleared when Solve scenarios completes again. Not wiped on Refresh.
_Avoid_: deleting scenarios on Refresh, treating stale as current projections

**Transfer Plan Surface**:
Peer dashboard view beside Explorer (product tabs). Shows ranked Transfer Plan Scenarios (progressive while Solve runs). Expected GW Score week strip is a navigator: select a Gameweek to show that week's buys/sells, Hits, and read-only plan XI (plan captain marked). Default selected Gameweek = Transfer Plan Start. Rank key = horizon sum of Expected GW Score; Solver Objective is secondary only. Chip calendar = UI over Booked Chip and Enabled Chip (Surface only; default none enabled). Auto Captain + Auto Vice-Captain + next-best 1–2 XI by xMins-weighted xP for Transfer Plan Start only (no ownership/EO). Champion Trust echoed on the tab. Reloads last scenarios from disk; resumes an in-flight Solve. Does not load into Squad What-If. Squad What-If and Dream Team stay on Explorer only. ADR 0034.
_Avoid_: loading Transfer Plan into Squad What-If, Dream Team as the plan, plan-dock-only as Must layout, scenario-stack without peer tab, treating read-only plan XI as What-If, chip×transfer ranked arms as Must, inventing chips by default, manual C/VC, EO on next-best, requiring re-solve after every browser reload of a finished Solve, display-only week strip without GW selection
