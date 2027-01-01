# 0087 — Site Dream Team Budget Tiers & Launch Prices

**Status**: Accepted (2027-01-02)

**Amends**: [ADR 0084](0084-private-chatgpt-sites-dashboard.md) (expands precomputed Site Dream Teams from single fixed £100m to five fixed **Budget Tiers** and adds **Launch Price** `Season So Far` mode).

**Preserves**: [ADR 0028](0028-dream-team-explorer-overlay.md) (CLI `commands.dream_team` keeps User Squad `ITB + Selling Prices` fallback), standalone Team-ID-free **Dream Team** and **Explorer**, no Official FPL entry crawling.

---

## Context

- Single fixed `£100.0m` at current **Price** understates mid/late-season Wildcard purchasing power and penalizes price risers in `Season So Far`.
- Official FPL `bootstrap-static` and classic league endpoints expose no aggregate manager budget (All / Top 1M / Top 100k). Crawling `/entry/{id}/history/` adds rate-limit/outage fragility to scheduled GitHub Actions refresh and yields Market Value (`value`), not true Wildcard Selling Value (50% sell-on fee is private behind `/my-team/`).
- Empirical archive check (`2024-25`, `2025-26`, `2026-27` GW18/19): start-of-season £100m squads inflate to `£106.5m–£109.1m` market value (`~£103.5m–£104.5m` selling power); current-price Starting XI hits 100% of uncapped optimum by `£104m` (`2025-26` GW38) and `£106m` (`2024-25` GW38), while `£108m` adds 0 XI pts in both seasons.

---

## Decision

1. **Budget Tiers:** Five fixed current-**Price** caps: `£100m` (default), `£102m`, `£104m`, `£106m`, `Uncapped`.
2. **`Season So Far` split:** Defaults to **Launch Price** (`now_cost - cost_change_start`) locked at `£100.0m`; toggles to current **Price** with all five **Budget Tiers**. Drops `purchase_eligible` filter on `Season So Far` so departed/unavailable Players who played/scored this season remain eligible; keeps `purchase_eligible` required on all `Projected` horizons.
3. **UI & independent state:** **Dream Team** stays standalone and Team-ID-free (no **My Season** coupling). **Dream Team** tab uses two-row header (Row 1: `Scoring Period` + Tier 1 `Pitch View | Table View`; Row 2: Tier 2 `.seg-soft` `Prices` toggle on `Season So Far` only + Tier 2 `.seg-soft` `Budget` strip, locked at `£100m` under `Start of Season`). **Player Explorer** stays always on current **Price** with independent `explorerDreamBudget` (default `£100m`) rendered as Tier 2 `.seg-soft` strip on `#workspace-nav` (**Overview** only), leaving invariant 48px command bar, glide-drawer, and Split `subgrid` untouched.
4. **Precompute & Worker contract:** GitHub Actions shards pre-solve `dream_team_horizons × 5 Budget Tiers` (≤55 HiGHS solves across 4 shards × 3 workers). Snapshot and `worker.mjs` validate full tier × horizon coverage while preserving backward-compatible `£100m` default fallback.

---

## Considered / Rejected

- Crawling Top 100k / Top 1M / overall entries: rate-limit fragility, anti-crawl policy, Market Value ≠ Selling Value.
- Adding `£98m`, `£108m`, or `£1m` step grid: UI density / 0 XI gain above `£106m` in both archived seasons.
- Coupling to **My Season** Team ID: exposes Market Value rather than Selling Value and adds cross-tab state.
- Shared cross-tab budget state between **Dream Team** and **Player Explorer**: inspecting `Uncapped` in **Dream Team** would unexpectedly shift **Explorer** overlays; **Dream Team** defaults to **Launch Price** whereas **Explorer** is always current **Price**.
