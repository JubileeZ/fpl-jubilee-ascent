# Glossary — Dashboard, Explorer, Transfer Planning & Solver

### Dashboard and Explorer

**Planning Horizon**:
Inclusive Gameweek window used by Player Explorer. Default is the first contiguous block within the next ten open-deadline unfinished Gameweeks (starting at **Transfer Plan Start**). Each of those Gameweeks is also selectable individually. [Site horizons](../product/chatgpt-sites-dashboard.md#git-refresh-and-dream-team-setup)
_Avoid_: Optimization length, default 5 or 6, including a live deadline-passed GW after deadline, Season Window ranking, Realized Points / All Projection in product Explorer, in-play remaining-fixtures grain

**Live Gameweek**:
Deadline-passed unfinished Gameweek shown separately inside **Details & Compare**: `Actual (Live)` rows only for officially finished fixtures (partial Double Gameweeks show progress such as `(1/2)` in multi-player comparison), plus causal pre-GW `Live (Projected)` row (including `BGW` at `0.00` xP). Strictly excluded from **Planning Horizon**, **Dream Team**, and **Transfer Plan Start**.
_Avoid_: mixing live GW into Planning Horizon, showing unfinished/mid-match/provisional fixtures as Actual, hybrid Actual + remaining-xP sums, dropping Live BGW rows

**Horizon Start**:
First Gameweek of the Planning Horizon. Matches **Transfer Plan Start** (first open-deadline unfinished Gameweek in the Site snapshot). Single-Gameweek views start at the selected Gameweek.
_Avoid_: target_gw as the UI name, picking a finished or deadline-passed GW, locking Start to only the first open GW, Horizon Begins as a second clock

**Horizon End**:
Last Gameweek of the Planning Horizon. On the Site, the default window ends before the first gap or at the snapshot limit. Single-Gameweek views end at the selected Gameweek.
_Avoid_: length-only dropdown as the product control, End=38 as Full-Season, End=19 as First-Half, Horizon To as a second clock

**Projected Rate**:
Planning Horizon xP divided by (total expected minutes / 90). Equals xP per Gameweek when expected minutes average 90 per Gameweek. Explorer chart and table use the /90 label.
_Avoid_: xP per game, Event Rate, Per-90 average, Season Window rate

**xP per Gameweek**:
Planning Horizon xP divided by gameweek count in that horizon. Equals Projected Rate when minutes are 90 every Gameweek. Explorer Y-axis option (default) and table **/GW** column.
_Avoid_: xP per game, per-match xP, average points, Season Window average

**Dashboard Data Contract**:
Local projection export with player metadata, historical rates, Event Component projections, fixtures, availability, and Minutes Cascade metadata. `commands.export_dashboard` writes projections through GW38 and includes User Squad inputs only with opt-in. `dashboard_site.export_snapshot` selects Site fields and limits the published window. [Projection parity](../adr/0052-projection-parity-cli-dashboard.md) · [Export fields](../../commands/export_dashboard.py) · [Snapshot fields](../../dashboard_site/export_snapshot.py)
_Avoid_: UI state, Transfer Plan scenarios, persisted Dream Team IDs, projection drift between CLI and Dashboard.

**Dashboard Refresh**:
Scheduled or operator-triggered refresh of Site projections and saved Dream Teams. Publishes both together once the batch completes.
_Avoid_: In-page refresh job, credentialed User Squad ingest, Transfer Plan Solve.

**Dream Team**:
Standalone Site tab labeled **Dream Team**. Legal 15-player squad for `Season So Far` (realized points) or a **Planning Horizon** (projected xP). `Season So Far` defaults to **Launch Price** at fixed £100m (including departed Players who played/scored this season) and toggles to current **Price** with selectable **Budget Tiers** (`£100m` default, `£102m`, `£104m`, `£106m`, `Uncapped`). Projected horizons require **Purchase Eligible** Players at current **Price** and pre-solve all **Budget Tiers** with the projection snapshot. Offers Pitch View (single non-wrapping row per formation line with color-coded position pills on XI and bench cards plus bench auto-sub slot order `GKP`, `1`, `2`, `3`) and Table View. [Site refresh and Dream Teams](../product/chatgpt-sites-dashboard.md#git-refresh-and-dream-team-setup) · [ADR 0087](../adr/0087-site-dream-team-budget-tiers-and-launch-prices.md)
_Avoid_: FPL in_dreamteam, dreamteam_count, realized GW XI, Wildcard 15, WC badge, Transfer Plan as Dream Team, sandbox 15, Guide 15, Best 15, Load MILP Squad, Available Chip gate, --preseason £100.0m when a User Squad exists, Assume 90 in the MILP, xmin_lb 100, embedding IDs in the Dashboard Data Contract, concurrent Refresh, crawled field-average budget

**Budget Tier**:
One of five fixed Site **Dream Team** spend caps under current **Price**: `£100m` (default), `£102m`, `£104m`, `£106m`, or `Uncapped`. Selected independently on **Dream Team** and **Player Explorer**; no Official FPL entry crawling or **My Season** coupling.
_Avoid_: Average manager budget, Top-100k budget crawl, Team Value auto-cap, dynamic field budget

**Official Captain**:
Captain set on the User Squad in FPL.
_Avoid_: Auto Captain, shirt C as the FPL pick

**Primary Projection Model**:
Model selected for the Dashboard Data Contract. Site ranking and saved Dream Teams use the snapshot default model. Transfer Planner model selection runs its own preflight. [Selection rules](../adr/0070-weekly-planner-selection-and-champion-adoption.md#weekly-transfer-planner-selection)
_Avoid_: Active UI model, pitch model, MILP model, Dream Team as Champion-only when Primary differs

**Champion Trust**:
Model Champion identity and promotion metadata in the local Dashboard Data Contract. Site contextual `?` help shows active Champion model identity from the live snapshot. Signed Bias, Decision Regret, and Transfer Plan Walk-Forward ranking stay in research companions and CLI reports.
_Avoid_: research-CSV-only trust, separate Trust tab, Signed Bias / Decision Regret / Walk-forward in the Trust line, showing validated or other promotion statuses in Trust, calibrating projections from Signed Bias, treating walk-forward as a live Transfer Plan

**Player components**:
Event Component xP for the selected Player in Explorer. Player Details shows projected minutes and contributions for the selected Planning Horizon.
_Avoid_: treating Appearance xP as xMins

**Explorer**:
Site tab labeled **Player Explorer**. Interactive browsing workspace over the current Planning Horizon with a shared scoring metric (`Total xP`, `Attacking`, `Defensive`, or `Custom` component subset, per Gameweek or per 90), pool filters, and one shared multi-select player comparison tray (≤6 players) preserved across views, filters, and horizons. Pairs an elevated 3D Price × metric × Ownership chart (linear Ownership %) with three workspace views: **Overview** (sortable Player Pool with preset column lenses), **By Gameweek** (sortable GW matrix), and **Details & Compare** (single-player breakdown for 1, side-by-side comparison for 2–6). Default metric: Total xP per Gameweek. Sorting a table column leaves the chart metric unchanged. Includes an independent **Dream Team** **Budget Tier** selector (default `£100m`, always current **Price**) on **Overview** for chart outlines, `Focus Dream Team`, and `Dream` pills. UI layout and responsive mechanics live in [Site docs](../product/chatgpt-sites-dashboard.md#explorer-metrics-and-chart).
_Avoid_: Ownership Explorer (legacy tab name), Ownership Value Explorer (research HTML), Watchlist tab, Player Pool tab label, First-Half Horizon as the product band, Dual-Vector explorer xP, Official Fixture Difficulty as Explorer score, Expected Role as a rank field, Explorer-only as hiding the User Squad, live Mix vs Mix, Dream Team as the table filter, README-only legends, shipping Differentials Ranking on overall Own%, Assume 90 Explorer toggle, Top-10k EO crawl product

**By Gameweek**:
Player Explorer workspace tab: GW-by-GW projection matrix across active Planning Horizon, sticky Player column, `Horizon Total` / `Horizon / 90`, opponent/Modified FDR pills. Click any GW header to rank week via shared metric preset.
_Avoid_: Schedule Heatmap (retired Watchlist view), Watchlist matrix, full-season GW38 matrix when snapshot horizon is 10 GWs

**Club & Fixture**:
Standalone Site tab labeled **Club & Fixture**. Split & Expand workspace pairing **Club xG vs xGA** (left) with 20-club sortable **Matchup Rating** Matrix (right) above full-width **Club Details**. Matrix tracks BGW/DGW and split DGW matches across snapshot Planning Horizon; falls back to Modified FDR when no current-season xG history exists.
_Avoid_: Team Explorer placeholder, mixing individual player projections into the club fixture table

**Club xG vs xGA**:
Observed league-wide scatter plot on **Club & Fixture** plotting unshrunk per-match `xG` (up) vs inverted `xGA` (right, better defence left→right) from completed Club Fixtures across `Full Season` / `Last 6` and `All / Home / Away`. Locked `0.4–2.6` equal-unit `1:1` frame with Shift `1:1` Auto-Expand on outliers, dashed active-slice league averages, toggleable `xG = xGA` diagonal, semantic quadrant colors, and `< 6` match small-sample warning. Distinct from forward **Matchup Rating** and API **Club Strength Vector**.
_Avoid_: Club Strength Vector, Matchup Rating, shrunk rolling baseline, kit-color map

**Matchup Rating**:
Head-to-head fixture strength metric pairing Club venue-blended attacking and defensive xG rates against opponent opposing-venue rates across three lenses: Overall (Net xGD = expected xG − expected xGA), Attack (expected xG), and Defence (expected xGA). Distinct from opponent-only Modified FDR and player-level Matchup Share.
_Avoid_: Modified FDR, Matchup Share, Club Strength Vector, Dual-Vector Strength

**Club Details**:
Drill-down panel below Matchup Rating Matrix on **Club & Fixture**. Shows selected Club's completed Gameweek performance (xG vs xGA chart, venue-filtered results) and **Club Attacking Share**. Defaults to #1 ranked Club; updates on Club click or selector change.
_Avoid_: Club Profile, Team Page, mixing forward Matchup Rating with historical results

**Club Attacking Share**:
Observed percentage of Club total `xGI` (default), `xG`, or `xA` generated by each current-squad Player across completed Club Fixtures (`Season` or `Last 6` window). Denominator preserves true Club total across all Players in window. Distinct from model-side shrunk Matchup Share.
_Avoid_: Matchup Share, actual GI share, re-normalized squad-only denominator

**Reality Check Triad**:
Comparison of observed season Actuals, Opta Underlying Expected metrics, Forward Model Projections. **Overview** provides Reality Check preset; **Details & Compare** provides full breakdown.
_Avoid_: Form vs Fixture toggle, Actual / Expected string cell

**My Season**:
Dashboard workspace tracking one FPL Entry's realized Gameweek points, rank trajectory, chip usage, and Classic Mini-League standings. Entry History supplies results across finished Gameweeks.
_Avoid_: Performance (legacy label), Manager page, History tab, User Tracker, Team view

**Entry History**:
Realized per-Gameweek performance (points, total_points, overall_rank, rank, event_transfers_cost, points_on_bench, value, bank) and played chips fetched lazily from public `/entry/{entry_id}/history/`.
_Avoid_: Manager history, user archive, season picks

**Classic Mini-League**:
Joined custom classic league (`league_type == "x"`). My Season shows a page of standings for the selected league and offers rival comparisons.
_Avoid_: Mini-league, league, private league, H2H league

**Comparison Managers**:
Up to three rivals selected from Classic Mini-League standings. My Season fetches their Entry Histories on selection and overlays their trajectories.
_Avoid_: Rival squad, competitors, benchmark managers

**Global Gameweek Benchmark**:
Official FPL per-Gameweek `average_entry_score`, `highest_score`, `ranked_count`, and `chip_plays` from `bootstrap-static` `events`, retained in `gameweeks.parquet` and `dashboard_data.json`.
_Avoid_: Global mean, API benchmark, game average

**Net Gameweek Points**:
Realized Gameweek points minus `event_transfers_cost` (Hits). Used for benchmark deltas and chip timing differentials.
_Avoid_: Raw points, gross score, match points

### Transfer planning and solver

**Expected GW Score**:
One Gameweek Transfer Plan metric: expectation of Official-style GW points for that plan week. Scoring XI after probabilistic autosubs from Appearance Probability / Participation State (legal formation preserved); plan captain multiplier (2×; 3× if Triple Captain booked that week); C→VC chain onto plan vice when captain does not appear; Bench Boost weeks include bench under Official BB rules; subtract Hits × hit_cost. Distinct from Solver Objective. Direction Higher ↑. Ideal = Official FPL GW points for that plan week.
_Avoid_: Squad xP, Solver Objective, Auto Captain as the plan double, ignoring Hits, deterministic-only autosubs as the Must definition

**Transfer Plan Scenario**:
One of three solves compared by `commands.solve --scenarios`: Strategic (`weekly_hit_limit=2` with variance controls), Unconstrained (`weekly_hit_limit=1`, formerly Optimal), or No Hit (`weekly_hit_limit=0`, Free Transfers only). Every feasible arm is ranked by horizon sum of Expected GW Score. Chip variants are optional. [Ranking and arm behavior](../adr/0042-must-arms-optimal-vs-no-hit.md) · [Strategic controls](../adr/0061-strategic-variance-scenario-and-unconstrained-rename.md) · [Risk ramp](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md#decisions) · [F3 defaults](../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md) · [CLI options](../../commands/solve.py) · [Solve limits and messaging history](../adr/0043-transfer-plan-solver-gap.md) and [zero-gap default](../adr/0057-zero-gap-digest-caching-3-arm-transfer-plan.md).
_Avoid_: Transfer-count pins or chip grids as required arms, Conservative heuristics, ranking by Solver Objective or Start-week score, hiding feasible arms.

**Capped xMins Risk Ramp**:
Strategic MILP penalty that increases as projected starter minutes fall from 65 to 35 (live Strategic: `4.0` max pts incl. starting GK; frozen promotion replay: `10.0` max pts outfield-only), paired in live `outfield_unified` mode with soft outfield cover `>= 11` & `DEF>=4/MID>=3/FWD>=2` (GKPs excluded) and BB/FH/GK-injury waivers. [Coefficients, pruning, and live/replay parity](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md#decisions) · [F3 defaults](../adr/0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md).
_Avoid_: Binary $65\text{m}$ cliff, penalizing healthy $65\text{m}+$ starters, hardcoded pruning bounds ignoring caller overrides, counting GKP enablers toward outfield injury cover.

**Transfer Plan**:
MILP result across a Transfer Plan Horizon, including the 15-player squad, lineup, transfers, bank, free transfers, and hits per Gameweek. Starts at Transfer Plan Start. Local `commands.solve` writes `data/solution.json`; `--scenarios` also exports ranked Transfer Plan Scenarios. [CLI workflow](../../README.md#3-generate-transfer-plan-solve-milp) · [Model selection](../adr/0070-weekly-planner-selection-and-champion-adoption.md#weekly-transfer-planner-selection)
_Avoid_: team plan, Re-solve as the only product UI, Load MILP Squad, research chip path, Dual-Vector xP, Squad Builder, Official Fixture Difficulty as Transfer Plan score, sole live product surface, Dream Team as the plan, solving transfers for a deadline-passed gameweek, treating CLI emit as the Surface, claiming live default 1% gap (ADR 0043)

**Transfer Plan Start**:
First Gameweek of the Transfer Plan Horizon. Must be a Gameweek whose transfer deadline has not passed (defaults to first open-deadline Gameweek, fallback `is_next`, then earliest unfinished; preseason fallback GW1). Transfers cannot be made for an active or locked Gameweek. Aligned with Site **Horizon Start**.
_Avoid_: solving for a live in-play gameweek, setting Transfer Plan Start to a passed deadline, diverging from Site Horizon Start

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
Solver Objective credit for Free Transfer Bank at planning horizon end. Shared policy G across arms and replay; `terminal_ft_discount_mode` defaults to `horizon` (`decay_base ** H`), with opt-in `cap_5` and `undiscounted`. Zero after GW38. [ADR 0065](../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md). Serialized `solution.json` exposes `ft`, `ft_used`, and `ft_after`. Not part of Expected GW Score.
_Avoid_: FT bank, rollover bonus, pre-transfer terminal double-count, treating Free Transfer Value as xP, crediting spare-FT hold bonus on live WC/FH weeks

**GK Transfer Friction**:
Unscaled Strategic-arm opt-in penalty (`gk_transfer_friction`, default `0.0`; documented opt-in `1.5`) deducted on non-Wildcard/Free-Hit goalkeeper buys. Waived on `next_gw` when max owned GK projected `xMins < 65.0` (`gk_waive_if_injured=True`). Always `0.0` on Unconstrained and No Hit. [ADR 0065](../adr/0065-strategic-arm-horizon-penalty-scaling-and-ft-schedule.md).
_Avoid_: horizon-scaled GK friction, taxing injured-GK swaps, penalizing GK transfers on Unconstrained or No Hit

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

