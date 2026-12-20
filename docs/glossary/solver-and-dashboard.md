# Glossary — Dashboard, Explorer, Transfer Planning & Solver

### Dashboard and Explorer

**Planning Horizon**:
Inclusive Gameweek window used by Explorer, Squad Board, and Component Profile. The dashboard re-slices the export, includes full projections for a live unfinished Gameweek, and clips at GW38. [Horizon limits and solver advice](../adr/0067-planning-horizon-architecture.md) · [Explorer controls](../product/dashboard-usage.md#explorer) · [CLI arguments](../../commands/solve.py).
_Avoid_: Optimization length, 1–5 from is_next as product Explorer start, default 5 or 6, excluding the live unfinished GW after deadline from Explorer, Season Window ranking, Realized Points / All Projection in product Explorer, in-play remaining-fixtures grain

**Horizon Start**:
First Gameweek of the Planning Horizon. Any unfinished Gameweek from the earliest unfinished through 38. Finished weeks are not selectable. Default = earliest unfinished. Distinct from Transfer Plan Start.
_Avoid_: is_next as the product start, target_gw as the UI name, picking a finished GW, locking Start to only the earliest unfinished, Horizon Begins as a second clock

**Horizon End**:
Last Gameweek of the Planning Horizon, inclusive. Must satisfy Start ≤ End ≤ min(Start+18, 38). Default = min(Start+9, 38).
_Avoid_: length-only dropdown as the product control, End=38 as Full-Season, End=19 as First-Half, Horizon To as a second clock

**Projected Rate**:
Planning Horizon xP divided by (Σ expected minutes / 90). Cameo minutes do not reduce this number. Equals xP per Gameweek when every horizon Gameweek is 90 minutes (Assume 90; no Double Gameweek, no blank). Explorer Y-axis option and table **/90** column.
_Avoid_: xP per game, Event Rate, Per-90 average, Season Window rate

**xP per Gameweek**:
Planning Horizon xP divided by gameweek count in that horizon. Equals Projected Rate when minutes are 90 every Gameweek. Explorer Y-axis option (default) and table **/GW** column.
_Avoid_: xP per game, per-match xP, average points, Season Window average

**Dashboard Data Contract**:
Export of player metadata, historical rates, Event Component projections, fixtures, availability, Minutes Cascade mode, Champion Trust, and User Squad inputs for Explorer and Transfer Plan Surface. Export spans unfinished Gameweeks through GW38, with Transfer Plan Scenarios stored separately. [Projection parity](../adr/0052-projection-parity-cli-dashboard.md) · [Cascade flags, export behavior, and validation boundary](../adr/0072-dashboard-minutes-cascade-and-split-backtesting.md#decisions) · [Export fields](../../commands/export_dashboard.py).
_Avoid_: UI state, Transfer Plan scenarios, persisted Dream Team IDs, projection drift between CLI and Dashboard.

**Dashboard Refresh**:
In-page FPL ingest plus Primary Projection Model rewrite of the Dashboard Data Contract (Champion if none selected). Charts reload without restarting the server. Exclusive with Dream Team Solve and Transfer Plan Solve. `commands.dashboard` does not ingest on process start. When processed tables are newer than dashboard JSON (or JSON is missing), Open projects Primary from disk then serves. Else paints last JSON. `--models` still exports Comparison Slate. Does not scrape lineups. Does not require `commands.run_model` or a prior `refresh_data` before opening the dashboard. Does not Solve a Dream Team or Transfer Plan Scenarios.
_Avoid_: Re-solve, `--rebuild-roles`, blocking process start on ingest, table-gated Project, auto-MILP on open, Dream Team Solve as Refresh, projecting Comparison Slate on Refresh

**Squad Board**:
Explorer panel that draws the User Squad as pitch plus number strip. Header shows ITB, Free Transfer Bank, and Hit warning. Number strip shows per-Gameweek Squad xP as what-if (Δ vs User Squad). Shirt C/VC are Auto Captain and Auto Vice-Captain. When Official Captain differs from Auto Captain, a hint names the Official Captain. No User Squad: empty board and a Refresh CTA; Explorer table still works. Same Planning Horizon and Primary Projection Model as Explorer. Not a Transfer Plan. Not Interactive Squad Builder. Not Dream Team.
_Avoid_: Squad Builder, sandbox 15, pitch planner as a second product, inventing a 15 when User Squad is missing, Load MILP Squad, Dream Team on the pitch, treating Squad Board as Transfer Plan Surface

**Squad What-If**:
Browser-only overlay on the Squad Board. One 15 and one Starting Shape for the whole Planning Horizon. Pool-onto-slot is a same-Position transfer; a wrong-Position drop does not land. Drag on the pitch is an XI↔bench sub. Reload and Reset restore the User Squad. Does not Force Keep, Force Ban, Re-solve, or change FPL. A Hit is a warning, not applied. May carry a Rule Breach. Does not load a Dream Team. Does not load a Transfer Plan or Transfer Plan Scenario.
_Avoid_: Interactive Squad Builder, sandbox 15, Re-solve, applying Hits, persisting a second 15, per-Gameweek transfers, Transfer Plan as What-If, Dream Team as What-If, populating What-If from Transfer Plan Surface

**Dream Team**:
Projected legal 15 for this Planning Horizon under current budget (ITB + Selling Prices of the User Squad; £100.0m if no User Squad). Explorer overlay only (badge Dream); frozen 15, no later transfers; Primary Projection Model; session-only. Exclusive with Dashboard Refresh and Transfer Plan Solve. Serial HiGHS (parallel off, one thread). Not a played chip. Not a Transfer Plan.
_Avoid_: FPL in_dreamteam, dreamteam_count, realized GW XI, Wildcard 15, WC badge, Transfer Plan as Dream Team, sandbox 15, Guide 15, Best 15, Load MILP Squad, Available Chip gate, --preseason £100.0m when a User Squad exists, Assume 90 in the MILP, xmin_lb 100, embedding IDs in the Dashboard Data Contract, concurrent Refresh

**Rule Breach**:
Squad What-If state that violates club cap, ITB ≥ 0, or Starting Shape. Banner is noticeable; Squad xP and ITB still compute. Wrong-Position drop is refused, not a Rule Breach.
_Avoid_: illegal (unqualified), hard validation, treating a Rule Breach as a refused drop, 2–5–5–3 as a flag

**Auto Captain**:
XI Player with the highest xMins-weighted Gameweek Projection in that Gameweek. Shirt shows Horizon Start’s Auto Captain. Not Official Captain. Not manual. Not Assume 90. Not a bench Player.
_Avoid_: official C, Official Captain, manual C, Assume 90 C, horizon-total C, captaining the bench

**Official Captain**:
Captain set on the User Squad in FPL. Distinct from Auto Captain. Squad Board hint when it differs from Auto Captain. Not used in Squad xP or Δ.
_Avoid_: Auto Captain, shirt C as the FPL pick

**Auto Vice-Captain**:
Second-highest xMins-weighted Gameweek Projection in the XI that Gameweek. Mark only. No appearance chain into the extra 1×.
_Avoid_: VC expected points, C/VC minutes chain, official VC

**Squad xP**:
One Gameweek: sum of Gameweek Projection xP over the Squad Board 15, plus one extra 1× Auto Captain. Bench is included; no auto-sub. Δ vs User Squad uses Auto Captain on both sides. Component Profile is the same 15 without the extra 1×.
_Avoid_: official FPL GW score, scoring 15, Expected GW Score, Transfer Plan week score, Component Profile as captained

**Primary Projection Model**:
Selected model for Explorer ranking, Squad Board, Component Profile, and Dream Team. Explorer uses Provisional Active when available, otherwise Confirmed Champion. [Explorer default](../adr/0069-annual-rolling-validation-and-dual-tier-promotion.md#decisions) · [Independent Transfer Planner selection](../adr/0070-weekly-planner-selection-and-champion-adoption.md#weekly-transfer-planner-selection).
_Avoid_: Active UI model, pitch model, MILP model, Dream Team as Champion-only when Primary differs

**Champion Trust**:
On-product Model Champion identity for a single User Squad: Champion name and provisional flag when `promotion_status` is provisional. Shown in Explorer header and echoed on Transfer Plan Surface. Signed Bias, Decision Regret, and Transfer Plan Walk-Forward ranking stay in research companions / CLI — not Trust chrome. Does not calibrate live xP from bias (ADR 0033).
_Avoid_: research-CSV-only trust, separate Trust tab, Signed Bias / Decision Regret / Walk-forward in the Trust line, showing validated or other promotion statuses in Trust, calibrating projections from Signed Bias, treating walk-forward as a live Transfer Plan

**Component Profile**:
Squad Board table of the What-If 15: clock xMins row plus Event Component xP per Gameweek and horizon total (xMins-weighted). Appearance xP is minutes points, not clock minutes. Not Mix. Not the selected-player card.
_Avoid_: Mix, treating Appearance xP as xMins, player-row as this table, Assume 90 dual column

**Player components**:
Explorer card for the selected pool Player. Planning Horizon clock xMins and Event Component xP as horizon total and average per Gameweek. Not Component Profile. Not Mix.
_Avoid_: Squad Board 15 totals, treating Appearance xP as xMins

**Explorer**:
Live product dashboard tab (peer to Transfer Plan Surface). Ranks Feature Contract Players on the Planning Horizon. Layout: Squad Board + Component Profile, toolbar, rank table (Total · /GW · per-GW · /90 · xMins), rotatable Price × Projected Rate or xP per Gameweek × Ownership plot, Player components. Y-axis default xP per Gameweek; switchable to Projected Rate. Same Feature Contract, Primary Projection Model (default Model Champion), and Modified FDR. Dream Team is a pool overlay (chart + table), not a filter. No Role column. Mix vs Mix is not drawn. Differentials Ranking / Top-10k EO retired. Not the Transfer Plan. Champion Trust in the header. Not a Season Window ranking. Standard lead columns: `Player` → `Position` → `Club` → `Price` → `xP` → `xP / GW`, with native pinned identity columns.
_Avoid_: Ownership Explorer (legacy tab name), Ownership Value Explorer (research HTML), First-Half Horizon as the product band, Dual-Vector explorer xP, Official Fixture Difficulty as Explorer score, Expected Role as a rank field, Explorer-only as hiding the User Squad, live Mix vs Mix, Dream Team as the table filter, collapsing Transfer Plan Surface into Explorer, README-only legends, shipping Differentials Ranking on overall Own%, Assume 90 Explorer toggle, Top-10k EO crawl product

**Reality Check Triad**:
Three-layer performance comparison pairing observed season Actuals (`Goals`, `Assists`, `GI`, `Actual Mins`, `Starts`, `CS`), Opta Underlying Expected process (`xG`, `xA`, `xGI`, `xGC`), and Forward Model Projections (`xP Goals`, `xP Assists`, `xP GI`, `xMins / GW`, `xP CS`) in adjacent sortable numeric columns in Explorer and Watchlist tables. Not collapsed string cells. Not backward-only actuals.
_Avoid_: Form vs Fixture toggle, Actual / Expected string cell

**Player Watchlist**:
Session-persisted scouting panel on Explorer tracking up to 15 transfer targets. Supports multi-view comparison presets (`Schedule (Heatmap)`, `Overview`, `Reality Check`, `Attacking`, `Defensive`) with 4-tier emerald score heatmap highlighting. Selecting a row activates Top Action Bar inspection. Distinct from Explorer Squad What-If and Dream Team.
_Avoid_: Wishlist, Transfer Targets sandbox, treating Watchlist as an optimization constraint

**Performance Surface**:
Peer dashboard workspace (`Performance`, default first page) tracking an entry's realized Gameweek rank, points trajectory, chip timing, and benchmark deltas across finished Gameweeks. Default landing view; prompts for Entry ID when unset.
_Avoid_: Manager page, History tab, User Tracker, Team view

**Entry History**:
Realized per-Gameweek performance (points, total_points, overall_rank, rank, event_transfers_cost, points_on_bench, value, bank) and played chips fetched lazily from public `/entry/{entry_id}/history/`.
_Avoid_: Manager history, user archive, season picks

**Classic Mini-League**:
Joined custom classic league (`league_type == "x"`) from `/entry/{entry_id}/`. Supplies current standings metrics and the searchable Top-50 manager list via a single `/leagues-classic/{league_id}/standings/` request without bulk-crawling member histories.
_Avoid_: Mini-league, league, private league, H2H league

**Comparison Managers**:
Up to 5 rival entries selected on-demand from a Classic Mini-League Top-50 list or by manual Entry ID, whose Entry Histories are fetched one-by-one as selected.
_Avoid_: Rival squad, competitors, benchmark managers

**Global Gameweek Benchmark**:
Official FPL per-Gameweek `average_entry_score`, `highest_score`, `ranked_count`, and `chip_plays` from `bootstrap-static` `events`, retained in `gameweeks.parquet` and `dashboard_data.json`.
_Avoid_: Global mean, API benchmark, game average

**Net Gameweek Points**:
Realized Gameweek points minus `event_transfers_cost` (Hits). Used for benchmark deltas and chip timing differentials.
_Avoid_: Raw points, gross score, match points

### Transfer planning and solver

**Transfer Plan Draft**:
Editable proposed transfer sequence across Gameweeks; may contain pending sales and replacement vacancies. Distinct from live User Squad and solver-generated Transfer Plan recommendation; incomplete draft is not an executable 15-player squad.
_Avoid_: User Squad (for incomplete proposal), solver recommendation (for manual or unsolved draft)

**Expected GW Score**:
One Gameweek Transfer Plan metric: expectation of Official-style GW points for that plan week. Scoring XI after probabilistic autosubs from Appearance Probability / Participation State (legal formation preserved); plan captain multiplier (2×; 3× if Triple Captain booked that week); C→VC chain onto plan vice when captain does not appear; Bench Boost weeks include bench under Official BB rules; subtract Hits × hit_cost. Distinct from Squad xP and Solver Objective. Direction Higher ↑. Ideal = Official FPL GW points for that plan week.
_Avoid_: Squad xP, Solver Objective, Auto Captain as the plan double, ignoring Hits, deterministic-only autosubs as the Must definition, treating Auto Vice-Captain mark-only as this chain

**Transfer Plan Scenario**:
One of three ranked solves on Transfer Plan Surface: Strategic (`weekly_hit_limit=2` with variance controls), Unconstrained (`weekly_hit_limit=1`, formerly Optimal), or No Hit (`weekly_hit_limit=0`, Free Transfers only). Every feasible arm is ranked by horizon sum of Expected GW Score. Chip variants are optional. [Ranking and arm behavior](../adr/0042-must-arms-optimal-vs-no-hit.md) · [Strategic controls](../adr/0061-strategic-variance-scenario-and-unconstrained-rename.md) · [Risk ramp](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md#decisions) · [F3 defaults](../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md) · [CLI options](../../commands/solve.py) · [Solve limits and messaging history](../adr/0043-transfer-plan-solver-gap.md) and [zero-gap default](../adr/0057-zero-gap-digest-caching-3-arm-transfer-plan.md).
_Avoid_: Transfer-count pins or chip grids as required arms, Conservative heuristics, ranking by Solver Objective or Start-week score, hiding feasible arms.

**Capped xMins Risk Ramp**:
Strategic MILP penalty that increases as projected starter minutes fall from 65 to 35 (live Strategic: `4.0` max pts incl. starting GK; frozen promotion replay: `10.0` max pts outfield-only), paired in live `outfield_unified` mode with soft outfield cover `>= 11` & `DEF>=4/MID>=3/FWD>=2` (GKPs excluded) and BB/FH/GK-injury waivers. [Coefficients, pruning, and live/replay parity](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md#decisions) · [F3 defaults](../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md).
_Avoid_: Binary $65\text{m}$ cliff, penalizing healthy $65\text{m}+$ starters, hardcoded pruning bounds ignoring caller overrides, counting GKP enablers toward outfield injury cover.

**Stale Transfer Plan Scenarios**:
Last `transfer_plan_scenarios.json` kept after Dashboard Refresh but marked `meta.stale`. Still shown on Transfer Plan Surface with a re-solve banner. Cleared when Solve scenarios completes again. Not wiped on Refresh.
_Avoid_: deleting scenarios on Refresh, treating stale as current projections

**Transfer Plan Surface**:
Peer dashboard view beside Explorer (product tabs). Shows ranked Transfer Plan Scenarios (progressive while Solve runs). Expected GW Score week strip is a navigator: select a Gameweek to show that week's buys/sells, Hits, and read-only plan XI (plan captain marked). Default selected Gameweek = Transfer Plan Start. Rank key = horizon sum of Expected GW Score; Solver Objective is secondary only. Chip calendar = UI over Booked Chip and Enabled Chip (Surface only; default none enabled). Auto Captain + Auto Vice-Captain + next-best 1–2 XI by xMins-weighted xP for Transfer Plan Start only (no ownership/EO). Champion Trust echoed on the tab. Reloads last scenarios from disk; resumes an in-flight Solve. Does not load into Squad What-If. Squad What-If and Dream Team stay on Explorer only. ADR 0034.
_Avoid_: loading Transfer Plan into Squad What-If, Dream Team as the plan, plan-dock-only as Must layout, scenario-stack without peer tab, treating read-only plan XI as What-If, chip×transfer ranked arms as Must, inventing chips by default, manual C/VC, EO on next-best, requiring re-solve after every browser reload of a finished Solve, display-only week strip without GW selection

**Transfer Plan**:
MILP 15-player result over a Transfer Plan Horizon: per-gameweek User Squad, lineup, transfers in and out, free transfers, hits, Force Keep, Force Ban, Booked Chips, and Enabled Chips. Weekly planner model selection resolves remote freshness, serves `verified_scorecard_leader` on a sealed validation slate else Confirmed Champion, and supports one-plan overrides (ADR 0070). Fixture xP scale = Matchup Share → Club Strength → neutral (ADR 0037). Modified FDR is difficulty only. Starting 15 is the live User Squad when it exists, otherwise a preseason draft. Starts from Transfer Plan Start (`is_next` / earliest open deadline, not locked in-play week). Weekly product path: dashboard Solve scenarios → `data/transfer_plan_scenarios.json` (top arm also written to `data/solution.json`). CLI: `commands.solve` → `data/solution.json`. Default solver optimality gap = `0.0` (ADR 0057). Shown on the Transfer Plan Surface as ranked Transfer Plan Scenarios. Distinct from Transfer Plan Surface (object vs view). Not Explorer, not Canonical Preseason Chip Path, not a sandbox 15, not Squad What-If, not Dream Team.
_Avoid_: team plan, Re-solve as the only product UI, Load MILP Squad, research chip path, Dual-Vector xP, Squad Builder, Official Fixture Difficulty as Transfer Plan score, sole live product surface, Squad Board as the plan, Dream Team as the plan, solving transfers for a deadline-passed gameweek, collapsing into Squad What-If, treating CLI emit as the Surface, claiming live default 1% gap (ADR 0043)

**Transfer Plan Start**:
First Gameweek of the Transfer Plan Horizon. Must be a Gameweek whose transfer deadline has not passed (defaults to `is_next`, or earliest unfinished if `is_next` unset; preseason fallback GW1). Transfers cannot be made for an active or locked Gameweek. Distinct from Explorer Horizon Start.
_Avoid_: solving for a live in-play gameweek, setting Transfer Plan Start to a passed deadline, confusing with Explorer Horizon Start

**Transfer Plan Horizon**:
The Gameweek window [Transfer Plan Start, Transfer Plan Start + horizon - 1] over which the MILP solver optimizes squad transfers.
_Avoid_: including passed deadline weeks, optimizing transfers during in-play gameweek

**Force Keep**:
User override. A Player who must be in that gameweek’s scoring 15 (Free Hit 15, Wildcard 15, or the owned 15). Specified per gameweek in the Planning Horizon. Owned or unowned (unowned is a forced buy). Hits are allowed; an infeasible Keep fails the solve. Not FPL deadline freeze of a passed gameweek. Not the rolled 15 under a Free Hit.
_Avoid_: lock, locked, deadline lock, preference pin, requiring Keep in the FH backing 15

**Force Ban**:
User override. A Player who must not be in that gameweek’s scoring 15. Owned: must leave that gameweek and may return later. Unowned: do not buy that gameweek. Hits are allowed; an infeasible Ban fails the solve.
_Avoid_: lock, exclude, availability flag as a projection edit

**Solver Objective**:
The decayed quantity the MILP maximises over the Planning Horizon. Distinct from undiscounted Gameweek Projection xP in the solver report.
Live vice-captain credit = captain Gameweek DNP probability × vice xP (twice on Triple Captain). Gameweek DNP = product of fixture DNP probabilities under independence. Missing DNP forecast falls back to appearance estimated from Gameweek xMins. Explicit fixed weight supported for historical comparisons.
_Avoid_: xP, score, total_xp, research total_6gw_xp, Explorer Total column

**Free Transfer Value**:
Solver Objective credit for Free Transfer Bank at planning horizon end. Shared policy G across arms and replay. Zero after GW38. [ADR 0065](../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md). Serialized `solution.json` exposes `ft`, `ft_used`, and `ft_after`. Not part of Expected GW Score.
_Avoid_: FT bank, rollover bonus, pre-transfer terminal double-count, treating Free Transfer Value as xP, crediting spare-FT hold bonus on live WC/FH weeks

**Purchase Eligible**:
Per-player boolean eligibility (`can_select=True` and `not removed`, fallback `status != "u"`) gating new buys (`native_strategic_solve` / `transfer_squad`) independently from season universe registration (`eligible_since`) and owned-squad hold/sell validity (`ReplayState` allows holding or selling owned `purchase_eligible=False` players).
_Avoid_: Blocking universe admission when `can_select=False`, forcing owned `status="u"` players out without valid transfer accounting

**Certified Quality Policy**:
Promotion replay solve policy requiring proven optimality, deterministic execution, and failure on uncertified solutions. [Certified limits, defaults, and proof requirements](../adr/0071-certified-solver-budget-and-milp-qualification-calibration.md#decisions) · [Replay policy and safeguards](../adr/0066-backtesting-and-promotion-foundation.md#decisions) · [Replay implementation](../../backtesting/rolling_replay.py).
_Avoid_: Treating `"time_capped"` solves as promotion authority, equating MIP objective gap percentage to realized FPL points delta, falling back to `heuristic_zero_transfer_solve`

**Shared Chip Calendar**:
Predeclared model-independent `chip_calendar` per season fixed deterministically from causal `season_rules.py` windows, locked GW1 ownership anchor, and pre-deadline published fixtures before inspecting any Candidate forecast or replay trace; eliminates per-model chip-timing confounding (`#178`, `#179`). Active-season `S` confirmation uses one predeclared Shared Chip Calendar; historical `S-1`/`S-2` qualification uses `K=3` predeclared non-GW4-Wildcard calendars in the Multi-Calendar Rolling Guardrail (`ADR 0074`).
_Avoid_: Optimizing chips dynamically per model in primary replay, choosing chip weeks from realized outcomes or post-deadline postponements, relying solely on a GW4-Wildcard historical anchor

**Risk Preset**:
A named configuration of MILP optimization hyperparameters balancing immediate floor vs multi-gameweek upside: Safe (`decay_base: 0.75, bench_weight: 0.20, hit_cost: 4.5, weekly_hit_limit: 0`), Default (`decay_base: 0.85, bench_weight: 0.10, hit_cost: 4.0, weekly_hit_limit: 1`), Optimistic (`decay_base: 1.00, bench_weight: 0.03, hit_cost: 4.0, weekly_hit_limit: 1`), and High Risk (`decay_base: 0.92, bench_weight: 0.05, hit_cost: 3.5, weekly_hit_limit: 2`). Formerly DDP Preset.
_Avoid_: DDP, unconstrained hit limit in Safe mode

