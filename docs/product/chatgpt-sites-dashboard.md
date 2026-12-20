# Private ChatGPT Sites dashboard

[Open FPL Jubilee Ascent](https://fpl-jubilee-ascent.rockysage8192.chatgpt.site) with owning ChatGPT account.

- **Performance** — enter FPL Entry ID once. Entry History and Classic Mini-League standings read from public Official FPL endpoints.
- **Explorer** — filter and sort Champion projections, inspect fixtures and scoring components, and save up to 15 Players to account-scoped Watchlist. Reopen Explorer or return to its browser tab to pick up changes made on another device.
- **Research** — search repository research notes; download Markdown and open CSV companion links.
- **Model Methodology** — view build-time Champion methodology and Candidate Ledger summary.

## Git refresh and Dream Team setup

After activation, [Update FPL Site](../../.github/workflows/update-fpl-site.yml) fetches Official FPL daily at 00:00 GMT (UTC year-round) and on `main` changes under `data/archive/` or to `config/model_selection.json`. Scheduled and push runs fetch current Official data so an older Git pin cannot replace a newer Site snapshot. GitHub Actions builds projections from the runner's Official Live Season Pin and sends them to private Site storage. Workflow has read-only Git permissions. Failed ingest leaves active Site snapshot available.

Explorer **Solve Dream Team** runs existing HiGHS solver for selected Planning Horizon using exact forecast CSV, public Official bootstrap and fixtures retained with snapshot. Budget £100m. Site computation requires no FPL login, User Squad, or Entry ID. Result shared across signed-in sessions for same snapshot and horizon. Projection refresh preserves Watchlist and Entry ID. A newer snapshot requires a new solve.

Selection change on `main` triggers refresh; next successful export supplies current model to Explorer and new Dream Team jobs. Model Methodology content updates on Site publication. Credentialed User Squad ingest and Transfer Planner continue through [local CLI](streamlit-planner-deployment.md#cli-transfer-solver).

Activation requires workflow on `main`, new owner-private Site deployment, and these settings:

| Location | Setting | Purpose |
| --- | --- | --- |
| GitHub Actions variable | `FPL_SITE_ORIGIN` | Private Site origin |
| GitHub Actions secret | `FPL_SITE_SERVICE_TOKEN` | Sites service access for private URL |
| GitHub Actions and Site secrets | `FPL_SITE_WRITE_KEY` | Same dedicated publishing key on both sides |
| Site secret | `FPL_ACTIONS_TOKEN` | Fine-grained token for this repo with Actions write permission to dispatch Dream Team |

Run workflow with task `daily` once. Verify Explorer shows new projection timestamp, then request Dream Team for a short horizon and reopen Explorer in a separate signed-in session. Verify first scheduled run publishes successfully before deprecating local Streamlit. Review workflow status when publishing or solving fails. Task `refresh` replays current Git pin without fetching from FPL.

## Manual projection upload

Update checkout to the desired Official Live Season Pin and generate a fresh Dashboard Data Contract. Export compact Site snapshot from repo root.

```bash
uv run python -m commands.export_dashboard
uv run python -m dashboard_site.export_snapshot dashboard/dashboard_data.json .tmp/site-snapshot --projection-only
```

In **Explorer → Projection snapshot**, upload `.tmp/site-snapshot/projections.json` and select **Update projections**. Confirm new generated timestamp in Explorer. Upload replaces shared snapshot for all sessions of this private Site. Watchlist and Entry ID remain in account-scoped storage. Older exports are rejected.

Manual upload supersedes latest automated snapshot and pauses Dream Team until next successful automated refresh. Performance entry data is fetched when opened. Research and Model Methodology are bundled at publication and update on a new Site version.

## Publish UI or bundled content changes

Site source lives under `dashboard_site/`. Open existing Site source with Sites source workflow, preserve project identity and `r2: BUCKET` binding, and copy `build.mjs`, `worker.mjs`, and `public/` into Site checkout. Run exporter with Site checkout's `snapshot/` destination and omit `--projection-only` to include Research and Model Methodology. Run `node build.mjs` from Site checkout, package, and publish owner-private. Previously uploaded projections continue to take precedence until replaced with a newer upload.
