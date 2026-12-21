---
name: publish-fpl-site
description: Republish the owner-private FPL Jubilee Ascent ChatGPT Site from main.
disable-model-invocation: true
---

# Publish FPL Site

Update and republish `https://fpl-jubilee-ascent.jubileez.chatgpt.site` (owner-private) directly from `JubileeZ/fpl-jubilee-ascent` `main`.

## Steps

1. **Sync `main`:** Run `git fetch origin main && git checkout main && git pull --ff-only`. Record `<HEAD_SHA>` (`git rev-parse --short HEAD`).
   - Done when working tree is clean on `origin/main`.
2. **Open Site checkout:** Open existing owner-private Site via Sites source workflow. Preserve project identity, `r2: BUCKET` binding, and Site secrets (`FPL_SITE_WRITE_KEY`).
   - Done when Site checkout is ready with `r2: BUCKET` intact.
3. **Copy Site source:** Copy `dashboard_site/build.mjs` and `dashboard_site/worker.mjs` into `<site-checkout>`. Cleanly replace `<site-checkout>/public/` with `dashboard_site/public/` so removed assets clear.
   - Done when `<site-checkout>` matches `dashboard_site/` byte-for-byte.
4. **Export bundled seed snapshot:** Run from repo root (omitting `--projection-only` so `methodology.json`, `research.json`, and `research/` refresh; live R2 snapshot keeps precedence):
   ```bash
   uv run python -m commands.export_dashboard
   uv run python -m dashboard_site.export_snapshot dashboard/dashboard_data.json <site-checkout>/snapshot
   ```
   - Done when `<site-checkout>/snapshot/` contains `projections.json`, `methodology.json`, `research.json`, and `research/`.
5. **Build and publish:** From `<site-checkout>`, run `node build.mjs`. Verify `dist/server/index.js` exists. Package and publish as **owner-private**.
   - Done when Sites publish reports success.
6. **Verify live Site & report:**
   - Open `https://fpl-jubilee-ascent.jubileez.chatgpt.site` and confirm UI changes from `<HEAD_SHA>` render cleanly.
   - Verify the active projection snapshot and Dream Teams still load, the Watchlist persists, and My Season starts with a blank Team ID.
   - Report `<HEAD_SHA>`, published URL, and whether `commands/export_dashboard.py` or `dashboard_site/export_snapshot.py` changed since the previous publish (if so, note that running `update-fpl-site.yml` with task `daily` refreshes R2 schema).

## Reference

- Runbook & secret names: `docs/product/chatgpt-sites-dashboard.md` (values stay in environment/secret stores).
- Data-only refreshes run via `.github/workflows/update-fpl-site.yml` (`daily`), leaving Site code unchanged.
