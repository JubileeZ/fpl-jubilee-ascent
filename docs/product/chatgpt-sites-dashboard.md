# Private ChatGPT Sites dashboard

[Open FPL Jubilee Ascent](https://fpl-jubilee-ascent.jubileez.chatgpt.site) with owning ChatGPT account.

- **My Season** — default landing page. Enter FPL Team ID to track rank, points, hits, bench points, chips, value and bank. View Gameweek attribution, Classic Mini-League standings, and up to three rival trajectories. Field starts blank on each visit. Site preferences store Watchlist only. The `#performance` link still opens My Season.
- **Player Explorer** — browse without a Team ID. Search and filters, interactive 3D plot, sortable Player Pool and synced Watchlist metrics, Schedule Heatmap, Player Details, and Dream Team Pitch/Table View.
- **More → Research** — search and download research notes and open companion CSVs.
- **More → How Projections Work** — read the projection pipeline, model formulas, and Candidate Ledger summary.

Desktop: two primary links in the left sidebar. Narrow screens: two bottom tabs and **More** in the header.

### Find your FPL Team ID

1. Sign in to [Fantasy Premier League](https://fantasy.premierleague.com/) in a browser.
2. Open **Pick Team → Gameweek History** or your latest Gameweek in **Points**.
3. Copy the number after `/entry/` in the address bar. In `/entry/1234567/event/16`, use `1234567`.
4. Paste it into **My Season → FPL Team ID** and select **Load My Season**.

## Explorer metrics and chart

- Plot axes — X Price (£m), Y selectable scoring metric on `/ GW` or `/ 90`, Z Official Ownership (%). Metric selector offers `Total xP`, `Attacking`, `Defensive`, and `Custom` (multi-select across the 8 scoring components, inheriting the current selection). Y-axis and tooltip labels update to match.
- Chart default — Players with season minutes. Optional inclusion of zero-minute Players. Full eligible pool retained in table. Chart reports excluded rows and unavailable coordinates.
- Dot area scales with projected minutes per Gameweek up to 90. Saved Dream Team XI uses solid outlines, bench uses dashed outlines. Focus Dream Team dims other players and retains their coordinates and selection.
- Chart navigation — four animated 3D camera presets (`3D`, `Value vs Price`, `Value vs Own`, `Own vs Price`) that hide depth-collapsed axes while flat, responsive full-width stage with fullscreen expand, scroll/pinch zoom, pan (Shift/middle/right-drag or two-finger drag), double-click/double-tap reset, drag/rotate buttons, keyboard controls, and player picker. Point or picker selection pins name and synchronizes table row by FPL Player ID. Overlapping points open Player list with full names, clubs, positions and exact values.
- One-way chart → table sync — changing the chart's metric preset switches the Player Pool view and sort (`Total xP` → Overview, `Attacking` → Attacking sorted by `xP GI`, `Defensive` → Defensive sorted by `Def xP`, `Custom` → All Components sorted by `Selected / GW` or `Selected / 90`). Table-only views (`Reality Check`, `Underlying Attack`, `Underlying Defence`) stay independent of the 3D chart.
- Table views — Overview, Reality Check, Attacking, Defensive, All Components, Underlying Attack, Underlying Defence. Season totals, per-appearance and per-90 rates, and forward xP labeled by scope. Match-based actuals use completed current-club fixtures where available. Recent history includes earlier-club fixtures from the same season.
- Defensive table — average Official contributions per appearance. Player Details — threshold hits, appearances and DefCon Hit Rate. Separate observed values from projected DefCon points. Missing and inapplicable metrics display `—`.
- Player Details — Goal and assist event rates separated from projected FPL points rates, all scoring components by Gameweek, last six completed fixture rows, and FPL season points, minutes, starts and ICT rates. Component bar shows share of positive xP. Signed component table includes deductions and net xP.
- My Season Chip Swing — chip-week net-point delta versus FPL average, less regular-week mean delta times benchmark-covered chip weeks. Chip-week delta also visible independently.

## Git refresh and Dream Team setup

After activation, [Update FPL Site](../../.github/workflows/update-fpl-site.yml) fetches Official FPL twice daily at 00:15 and 12:15 GMT (UTC year-round; second run acts as daily fallback) and on `main` changes under `data/archive/` or to `config/model_selection.json`. Scheduled and push runs fetch current Official data so an older Git pin cannot replace a newer Site snapshot. GitHub Actions builds projections from the runner's Official Live Season Pin and sends them to private Site storage. Workflow has read-only Git permissions. Failed ingest leaves active Site snapshot available.

Player Explorer shows age since projection generation and flags **Refresh overdue** after 12 hours, the configured interval between scheduled runs. Age follows the displayed snapshot. Reload to check for newer projections. **Projection snapshot** shows R2 upload time as **Published to Site** and the FPL input timestamp. FPL deadline comes from the active snapshot.

Explorer offers default next ten unfinished Gameweeks and each individual Gameweek in that window. GitHub Actions runs existing HiGHS solver for those options (up to 11), using the same forecast CSV and public Official inputs. Budget £100m. Explorer shows saved Dream Team when Planning Horizon changes. Projection and Dream Team coverage publish together; failed solver batch leaves previous snapshot active. Watchlist persists separately.

Selection change on `main` triggers refresh; next completed batch supplies current model to Player Explorer and all saved Dream Teams. How Projections Work content updates on Site publication. Credentialed User Squad ingest and Transfer Planner continue through [local CLI](streamlit-planner-deployment.md#cli-transfer-solver).

Activation requires workflow on `main`, new owner-private Site deployment, and these settings:

| Location | Setting | Purpose |
| --- | --- | --- |
| GitHub Actions variable | `FPL_SITE_ORIGIN` | Private Site origin |
| GitHub Actions secret | `FPL_SITE_SERVICE_TOKEN` | Sites service access for private URL |
| GitHub Actions and Site secrets | `FPL_SITE_WRITE_KEY` | Same dedicated publishing key on both sides |

Run workflow with task `daily` once. Verify new projection timestamp and saved Dream Teams for multiple horizons in Player Explorer. Local Streamlit UI and skill are retired; credentialed Transfer Planner stays on local CLI. If a batch fails, rerun all jobs. Task `refresh` replays the current Git pin with no FPL fetch. My Season fetches Entry History on load. Research and How Projections Work update on Site publication.

## Publish UI or bundled content changes

Site source lives under `dashboard_site/`. Open existing Site source with Sites source workflow, preserve project identity and `r2: BUCKET` binding, and copy `build.mjs`, `worker.mjs`, and `public/` into Site checkout. Run exporter with Site checkout's `snapshot/` destination and omit `--projection-only` to include Research and Model Methodology. Run `node build.mjs` from Site checkout, package, and publish owner-private. Existing stored snapshot takes precedence over bundled seed. During rollout, legacy publisher can refresh projections until first complete Dream Team batch becomes active.
