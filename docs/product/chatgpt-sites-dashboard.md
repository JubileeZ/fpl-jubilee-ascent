# Public ChatGPT Sites dashboard

[Open FPL Jubilee Ascent](https://fpl-jubilee-ascent.jubileez.chatgpt.site) without signing in to ChatGPT. Snapshot publishing requires the publishing key.

- **My Season** — default landing. Enter FPL Team ID for rank, points, hits, bench points, chips, value, bank, Gameweek attribution, Classic Mini-League standings, ≤3 rival trajectories. Blank input per visit. `#performance` still opens My Season.
- **Dream Team** — legal 15-player squad within £100m for the selected Scoring Period. Pitch View (non-wrapping single row per formation line, color-coded `GKP`/`DEF`/`MID`/`FWD` pills on XI + bench cards, bench auto-sub order `GKP`, `1`, `2`, `3`) and Table View. Player click opens **Player Explorer → Details & Compare**.
- **Player Explorer** — browse without Team ID. Always-visible 2-row desktop control rail (Planning Horizon, shared metric preset + `/ GW` vs `/ 90`, searchable multi-select ≤6 players, pool filters + Reset) compacts on scroll to show search, Horizon, active metric pill, and active filter chips; hover or click expands it in place. Narrow screens toggle filters via button. Interactive elevated 3D plot and 3-tab workspace (**Overview**, **By Gameweek**, **Details & Compare**).
- **Past Gameweek Performance** — grouped xG/xGA bars per fixture, Gameweek, opponent, venue, club-first score and signed Net xGD. Result and Net xGD colors independent. Venue filter precedes chart window (last 5/10/15/all matches, default 10). Horizontal scroll starts at latest fixture. Match log retains full venue history.
- **Club & Fixture** — 20-club sortable **Matchup Rating** Matrix across snapshot Planning Horizon using head-to-head venue-blended xG & xGA (3-way toggle: **Overall / Net xGD**, **Attack / Exp xG**, **Defence / Exp xGA**), 2 summary columns (active toggle metric `Net xGD` / `Exp xG` / `Exp xGA` + `Avg FDR`), fixed data-backed color thresholds (Net xGD `±0.40`, Attack `1.20/1.70`, Defence `1.20/1.70`), and BGW/DGW tracker strip with DGW match splits (summing `Net xGD` & `Exp xG`, averaging `Exp xGA` per match; Cold-Start falls back to Modified FDR only). **Club Details** panel below matrix (default #1 ranked club; click row or dropdown) shows completed GW performance (**All / Home / Away** filter, xG vs xGA chart, scrollable results) and **Club Attacking Share** (**`xGI` / `xG` / `xA`** and **`Season` / `Last 6`** toggles, true club-total denominator, actual `G / A`, `xMins / GW`, `Horizon xP`, top 8 + Show all). Clicking any player name focuses that player in **Player Explorer → Details & Compare** with smooth scroll; clicking **`+`** adds to floating sticky **Compare Bar** (removable chips, Clear, **`View Details →` / `Compare (N) →`**).
- **Contextual `?` help** — compact circular `?` buttons inline on major section headers (**Club & Fixture**: Matchup Rating Matrix, Club Attacking Share; **Player Explorer**: page header projection pipeline, 3D Landscape, Reality Check & DefCon; **Dream Team**: optimization rules; **My Season**: Chip Swing & Net Points) opening a native `<dialog>` with plain-English summaries, exact formulas, edge cases, and live snapshot metadata (`meta.default_model`, `league_xg`, `league_xgc`).

Desktop header with Ascent brand mark and four primary links (**My Season**, **Dream Team**, **Player Explorer**, **Club & Fixture**). Narrow screens retain 4-column bottom tabs. Black dashboard theme with Inter typography (Google Fonts CSP-allowed), 3D-axis My Season hero, and reduced-motion support. My Season Team ID instructions expand on demand.

### Find your FPL Team ID

1. Sign in to [Fantasy Premier League](https://fantasy.premierleague.com/) in a browser.
2. Open **Pick Team → Gameweek History** or your latest Gameweek in **Points**.
3. Copy the number after `/entry/` in the address bar. In `/entry/1234567/event/16`, use `1234567`.
4. Paste it into **My Season → FPL Team ID** and select **Load My Season**.

Mini-league **Compare** overlays up to three rivals on Season Trajectory. Chip markers use each manager’s line color and show the chip code in Overall Rank, Cumulative Pts, and GW Points.

## Explorer metrics and chart

- Shared Explorer rail — Row 1: `Planning Horizon`, shared metric preset (`Total xP`, `Attacking`, `Defensive`, `Custom` multi-select across 8 components in Row 3 when active), `/ GW` or `/ 90`, searchable multi-select picker (≤6 players; cyan rings on 3D plot, full pool retained). Row 2 (always visible on desktop `≥1050px`): `Position`, `Club`, `Max £m`, `Min xMins`, `Hide unavailable`, `Reset (N)`. On scroll, compacts to a single bar showing search, Horizon, active metric pill, and removable active filter chips; hover or click expands full rail in place.
- Plot axes — X Price (£m), Y shared scoring metric (`/ GW` or `/ 90`), Z Official Ownership (%) on linear scale.
- Chart default — Elevated 3D angle (`yaw: 0.20, pitch: 0.24`), players with season minutes; optional zero-minute toggle; full eligible pool retained in tables; reports excluded rows and unavailable coordinates.
- Dot area — scales with projected mins / GW (≤90). Dream Team XI uses solid outlines, bench dashed. Focus Dream Team dims other players while keeping coordinates and all selected compare players visible.
- Chart navigation — four animated camera presets (`3D`, `Value vs Price`, `Value vs Own`, `Own vs Price`), workspace-width expand/restore, scroll/pinch zoom, pan, double-click reset, orbit buttons, keyboard controls, clickable points (toggle multi-select ID; overlapping points open picker list).
- Decoupled metric sync — shared metric updates 3D chart, **By Gameweek** matrix values/ranking, and **Overview** dynamic xP columns/default sort without changing the selected table preset.
- Workspace tabs:
  - **Overview** — 5 wrapping compact-pill presets (`Summary`, `Reality Check`, `All Components`, `Underlying Attack`, `Underlying Defence`) with zero horizontal scrollbar. Locks `Player`, `Pos`, `Club`, and `Price` as sortable sticky-left columns on desktop (`Player` only below `720px`). Season totals, per-app/per-90 rates, forward xP labeled by scope.
  - **By Gameweek** — GW-by-GW matrix across active Planning Horizon, sticky Player column, `Horizon Total` / `Horizon / 90`, opponent/Modified FDR pills. Click any GW header to rank week.
  - **Details & Compare** — 1 player: full breakdown (availability banner, verdict badges, component share bar, signed component table by GW, GW xP bars + Modified FDR table, Per-90 Reality Check cards with independent scales + season variance pills + event vs FPL-point rates table, DefCon hit rate, season totals, last 6 completed fixtures). 2–6 players: side-by-side cards, best-per-row highlighted metrics/all-8-components table, GW-by-GW comparison synced to shared metric.
- Defensive table — average Official contributions per appearance. Details — threshold hits, appearances and DefCon Hit Rate. Separate observed values from projected DefCon points. Missing and inapplicable metrics display `—`.
- My Season Chip Swing — chip-week net-point delta versus FPL average, less regular-week mean delta times benchmark-covered chip weeks. Chip-week delta also visible independently.

## Git refresh and Dream Team setup

[Update FPL Site](../../.github/workflows/update-fpl-site.yml) checks every two hours at minute 17 UTC. Scheduled runs and manual task `check` inspect last 20 completed main runs for successful **Publish the complete snapshot** step. Age measured from start of **Generate projections and plan Dream Team batches** in that run. Keep both step names stable. Skip batches younger than six hours. Missing history or failed lookup forces refresh. Failed refresh retries at next check. Immediate refresh on `main` changes under `data/archive/` or to `config/model_selection.json`. Scheduled and push runs fetch current Official data so an older Git pin cannot replace a newer Site snapshot. GitHub Actions builds projections from the runner's Official Live Season Pin and sends them to private Site storage. Only alert job has issue-write permission. After failed check-triggered refresh at least 12 hours since last published batch (or 12 hours of observed history without publish), open one GitHub issue. Successful main publish closes it. GitHub notification settings control delivery. Timer outages also delay alerts. Failed ingest leaves active Site snapshot available.

Player Explorer, Dream Team, and Club & Fixture show age since projection generation and flag **Refresh overdue** in red after 24 hours (1 day). Age follows displayed snapshot. Reload checks for newer projections. FPL deadline comes from active snapshot.

Dream Team defaults to **Season So Far** under **Scoring Period**. Snapshot export uses official season points, current prices, and purchase eligibility to maximize starting XI points, including captain bonus, within a legal £100m squad. The snapshot's forward Planning Horizon starts at the next open-deadline Gameweek (`Transfer Plan Start`) and covers up to 10 unfinished open-deadline Gameweeks. Select the full projected window or an individual projected Gameweek for xP. GitHub Actions solves up to 11 projected options from the forecast CSV and official inputs. Player Explorer uses the projected teams for its selected Planning Horizon. Actual and projected teams publish with the snapshot. A failed refresh leaves the previous snapshot active.

Selection change on `main` triggers refresh; next completed batch supplies current model to Player Explorer and all saved Dream Teams. Contextual `?` help displays the live snapshot's `meta.default_model` and league averages. Credentialed User Squad ingest and Transfer Planner continue through [local CLI](../../README.md#weekly-loop).

Initial setup requires workflow on `main`, public Site deployment, and these settings:

| Location | Setting | Purpose |
| --- | --- | --- |
| GitHub Actions variable | `FPL_SITE_ORIGIN` | Private Site origin |
| GitHub Actions secret | `FPL_SITE_SERVICE_TOKEN` | Sites service access credential used by the refresh workflow |
| GitHub Actions and Site secrets | `FPL_SITE_WRITE_KEY` | Same dedicated publishing key on both sides |

To verify immediately on main, dispatch `check` with overdue snapshot, verify newer Explorer timestamp and saved Dream Teams, then repeat `check` and confirm prepare, solve and publish skipped. For a manual live refresh, run the workflow with task `daily`. Verify new projection timestamp and saved Dream Teams for multiple horizons in Player Explorer. If a batch fails, rerun all jobs. Task `refresh` replays the current Git pin with no FPL fetch. My Season fetches Entry History on load.

## Publish UI or bundled content changes

Site source lives under `dashboard_site/`. Open existing Site source with Sites source workflow, preserve project identity and `r2: BUCKET` binding, and copy `build.mjs`, `worker.mjs`, and `public/` into Site checkout. Run `uv run python -m commands.export_dashboard`, then `uv run python -m dashboard_site.export_snapshot data/dashboard_data.json <site-checkout>/snapshot`. Snapshot exports `projections.json` only (research notes and static methodology JSON are no longer bundled). Run `node build.mjs` from Site checkout, package, and publish public. Existing stored snapshot takes precedence over bundled seed.

Contextual help uses muted question marks beside the text they explain across My Season, Dream Team, Player Explorer, and Club & Fixture.

**Contextual help sync rule:** Whenever projection math, Champion model behavior, Matchup Rating, Dream Team optimization, or Site metric calculations change, update `dashboard_site/public/help.js` in the same change.

Local `data/dashboard_data.json` is gitignored and reflects the last export in that checkout. Its model and timestamp can be stale. Regenerate it before packaging a fresh bundled snapshot. For the model and timestamp currently served, sign in and check `meta.default_model` and `meta.projection_generated_at` in the [live projection snapshot](https://fpl-jubilee-ascent.jubileez.chatgpt.site/projections.json).

### Player Explorer interaction

Keep Overview, By Gameweek, Details & Compare in order. Overview opens in resizable **Split** (`55/45`, drag divider `30%–70%`, double-click resets `55/45`): 3D scatter plot left, sortable table right. Both Chart and Table panels provide symmetric `⤢ Expand` / `⤡ Split` buttons (`Esc` restores split); preserve chart settings, filters, sorting, selection. Link hover highlights across panels. Stack chart above table on narrow screens.

Keep 5 wrapping compact-pill presets (`Summary`, `Reality Check`, `All Components`, `Underlying Attack`, `Underlying Defence`) and manual column sorting. Shared metric changes update dynamic xP columns (`xP`, `Att xP`, `Def xP`, `Custom xP`), `/ GW` vs `/ 90`, default sort without changing active preset. Show custom components in controls and tooltip. Lock `Player`, `Pos`, `Club`, `Price` on desktop (`≥720px`) with right-edge divider shadow on horizontal scroll (`Player` only below `720px`).

Desktop (`≥1050px`) keeps 2 control rows always visible: Row 1 (`Planning Horizon`, shared metric, `/ GW` vs `/ 90`, search), Row 2 (all 5 pool filters + `Reset`). On page or table scroll, compact smoothly to single row (search, Horizon, active metric pill, removable active filter chips); expand on hover/click/focus without chevron button or `<select>` metric dropdown. Chart gestures leave controls unchanged.

Player names, plus buttons, search results, scatter points toggle same selection in place. Preserve picks across filters, horizons, tabs. At 6, explain limit on 7th pick and keep all 6. Remove duplicate scatter actions. Keep floating bar visible for nonempty selection: removal, Clear, View Details (1) or Compare (2–6). Within Details & Compare show Back to Overview instead. On mobile keep actions visible while chips scroll horizontally.
