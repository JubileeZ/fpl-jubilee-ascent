---
name: publish-fpl-site
description: Generates a ready-to-paste ChatGPT Sites republish prompt for the owner-private FPL Jubilee Ascent dashboard from the latest main branch commits. Use when publishing dashboard_site UI updates, Research notes, or How Projections Work changes to the private ChatGPT Site.
disable-model-invocation: true
---

# Publish FPL Site Prompt Generator

Generate a copy-paste prompt for ChatGPT Sites to republish `dashboard_site/` safely without overwriting the live R2 snapshot, Team ID, or Watchlist.

## Workflow

1. Inspect recent changes on `main`:
   ```bash
   git log -n 5 --oneline main
   git diff --name-only origin/main~3..origin/main -- dashboard_site/ commands/export_dashboard.py docs/research/
   ```
2. Check whether `dashboard_site/export_snapshot.py` or `commands/export_dashboard.py` changed since the last Site publish (if so, note in the prompt that running `Update FPL Site` with task `daily` is also recommended).
3. Emit the prompt below, replacing `<MAIN_SHA>`, `<SUMMARY_BULLETS>`, and the optional workflow-refresh line.

## Prompt Template

```text
Update and republish my existing owner-private ChatGPT Site "FPL Jubilee Ascent" (https://fpl-jubilee-ascent.jubileez.chatgpt.site) from the latest `main` branch of `JubileeZ/fpl-jubilee-ascent` (commit `<MAIN_SHA>`).

What changed:
<SUMMARY_BULLETS>

Steps:
1. Open the existing Site source with the Sites source workflow. Preserve the project identity, the `r2: BUCKET` binding, and existing Site secrets (`FPL_SITE_WRITE_KEY`).
2. Copy these files from `JubileeZ/fpl-jubilee-ascent` (`main` at `<MAIN_SHA>`) into the Site checkout:
   - `dashboard_site/build.mjs`
   - `dashboard_site/worker.mjs`
   - `dashboard_site/public/` (replace contents cleanly so removed assets do not linger)
3. Rebuild the bundled fallback snapshot (omit `--projection-only` so `methodology.json`, `research.json`, and `research/` stay up to date; the live R2 snapshot will keep precedence):
   - `uv run python -m commands.export_dashboard`
   - `uv run python -m dashboard_site.export_snapshot dashboard/dashboard_data.json <site-checkout>/snapshot`
4. Run `node build.mjs` from the Site checkout, package, and publish as **owner-private**.
5. Verify on the live Site:
   - Existing R2 projection timestamp, Dream Teams, saved Team ID, and Watchlist are preserved.
   - New UI / Research / How Projections Work updates from `<MAIN_SHA>` render cleanly.
   - Report the published commit SHA and any errors encountered.
```

## Notes

- Keep GitHub Actions secret names exact (`FPL_SITE_ORIGIN`, `FPL_SITE_SERVICE_TOKEN`, `FPL_SITE_WRITE_KEY`). Never ask ChatGPT to print secret values.
- For data-only updates (new Official FPL projections/Dream Teams), do **not** republish the Site; trigger `.github/workflows/update-fpl-site.yml` (`daily`) instead.
- Reference runbook: `docs/product/chatgpt-sites-dashboard.md`.
