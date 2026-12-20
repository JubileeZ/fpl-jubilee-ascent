# Private ChatGPT Sites dashboard

[Open FPL Jubilee Ascent](https://fpl-jubilee-ascent.rockysage8192.chatgpt.site) with owning ChatGPT account.

- **Performance** — enter FPL Entry ID once. KPI strip (Overall Rank + arrow + Top %, Cumulative Points + league gap, Hits & Bench drag, Chip Swing, Value & Bank), interactive inline-SVG Season Trajectory (Rank w/ log scale, Cumulative Pts, GW Pts + up to 3 mini-league rival overlays), Weekly & Cumulative Δ vs FPL Average combo chart, Set 1/2 Chip Inventory & global chip adoption chart, full GW Attribution table, and enhanced Classic Mini-Leagues.
- **Explorer** — filter by Search, Position, Club, Max Price, Min xMins, and Availability. Value & Differential scatter plot (`Price` / `Ownership %` × `xP / GW` / `xP / 90`), Table View presets (`Overview`, `Reality Check`, `Attacking`, `Defensive`), 4-tier emerald xP heat cells, FDR fixture pills, Watchlist Schedule Heatmap matrix, Player Detail modal (Selection Verdict, 100% stacked component bar, GW projection bars, actual vs xG/xA bullet bars, `/90` Reality Check), and Dream Team Tactical Pitch View (Starting XI, C/VC, Bench 4, Formation, Budget bar; Pitch/Table toggle).
- **Research** — search repository research notes with GFM table rendering, status pills, download Markdown, and companion CSV links.
- **Model Methodology** — build-time 4-layer pipeline flow diagram, expandable formulas, and Candidate Ledger shipped-vs-dead ratio bar.

## Git refresh and Dream Team setup

After activation, [Update FPL Site](../../.github/workflows/update-fpl-site.yml) fetches Official FPL daily at 00:00 GMT (UTC year-round) and on `main` changes under `data/archive/` or to `config/model_selection.json`. Scheduled and push runs fetch current Official data so an older Git pin cannot replace a newer Site snapshot. GitHub Actions builds projections from the runner's Official Live Season Pin and sends them to private Site storage. Workflow has read-only Git permissions. Failed ingest leaves active Site snapshot available.

Explorer offers default next ten unfinished Gameweeks and each individual Gameweek in that window. GitHub Actions runs existing HiGHS solver for those options (up to 11), using the same forecast CSV and public Official inputs. Budget £100m. Explorer shows saved Dream Team when Planning Horizon changes. Projection and Dream Team coverage publish together; failed solver batch leaves previous snapshot active. Watchlist and Entry ID persist separately.

Selection change on `main` triggers refresh; next completed batch supplies current model to Explorer and all saved Dream Teams. Model Methodology content updates on Site publication. Credentialed User Squad ingest and Transfer Planner continue through [local CLI](streamlit-planner-deployment.md#cli-transfer-solver).

Activation requires workflow on `main`, new owner-private Site deployment, and these settings:

| Location | Setting | Purpose |
| --- | --- | --- |
| GitHub Actions variable | `FPL_SITE_ORIGIN` | Private Site origin |
| GitHub Actions secret | `FPL_SITE_SERVICE_TOKEN` | Sites service access for private URL |
| GitHub Actions and Site secrets | `FPL_SITE_WRITE_KEY` | Same dedicated publishing key on both sides |

Run workflow with task `daily` once. Verify new projection timestamp and saved Dream Teams for multiple horizons in Explorer. Local Streamlit UI and skill are retired; credentialed Transfer Planner stays on local CLI. If a batch fails, rerun all jobs. Task `refresh` replays current Git pin without fetching from FPL. Performance fetches Entry History when opened; Research and Model Methodology update on Site publication.

## Publish UI or bundled content changes

Site source lives under `dashboard_site/`. Open existing Site source with Sites source workflow, preserve project identity and `r2: BUCKET` binding, and copy `build.mjs`, `worker.mjs`, and `public/` into Site checkout. Run exporter with Site checkout's `snapshot/` destination and omit `--projection-only` to include Research and Model Methodology. Run `node build.mjs` from Site checkout, package, and publish owner-private. Existing stored snapshot takes precedence over bundled seed. During rollout, legacy publisher can refresh projections until first complete Dream Team batch becomes active.
