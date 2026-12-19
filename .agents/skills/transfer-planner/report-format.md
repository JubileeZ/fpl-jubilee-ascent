# Transfer Plan Report & Delivery

Reference for Step 6 final presentation.

## Delivery Mode

- **Chat by default:** Lead with next deadline and time zone, exact moves and prices, FT spent and next-GW allowance, hits, chip, bank after, starting XI, captain, vice-captain, ordered bench, and lineup xPts. Follow with one roadmap row per solved GW showing action, next-GW FTs, modeled bank, and lineup xPts. State recurring captaincy once and show exceptions. Put conditions affecting a later move beside its row. Close with audit verdict, whether first plan stood or was rerun, and appendix menu.
- **Appendix menu:** “Available on request: **Top 10 projections** · **All lineups** · **Transfer accounting** · **Availability and audit**.” Accept “Top 10 DEF” or any single position. “Top 10” alone returns four separate position tables. “All appendices” returns all saved details. Render only requested views. If request already includes Top 10, deliver it with deadline report.
- **Save before cleanup:** Keep verified run inputs and report data together in gitignored `data/planner/report-runs/gw<start>-<end>-<evaluated-at-utc>/`. Save solution JSON, player/club/price lookup, fixture-level post-cascade projections with scoring components, evidence receipt and exact compiled CSV, review verdict and source links, plus baseline minutes and provenance needed for audit. Record run horizon and compiled digest. For an earlier run, select matching snapshot. Identify unavailable details if no matching snapshot exists. Keep snapshots local.
- **Lineup review handoff:** Save `solution.json`, `players.parquet` with ID, position and official player code when available, `gameweeks.parquet` with official deadline times, and `fixture_projections.parquet` with the final projections. These files let the lineup review verify the run's season, squad and deadline. Preserve the receipt under `evidence_gw<start>.json` or pass the verified forecast timestamp during handoff.
- **Optional interactive HTML:** After the chat report, offer an HTML version for exploring the plan. Generate it only on explicit request and use the existing verified solution for that run. Save self-contained HTML to `data/planner/`, verify the selector reaches every lineup and the receipt tables and fixture-grained rows render, and use an opening method supported by the client. On Codex Cloud, a workspace file path alone does not provide a reader.
- **Verification before delivery:** Check solution weeks, roadmap, saved lineups and projection horizon against expected inclusive range. Validate saved artifacts against final solve and test retrieval of at least one position table from saved data. If a week is missing, name it and label result partial.

## Appendix Contents

Transfer accounting uses Section 2. All lineups uses Section 3. Top 10 projections uses Section 4. Availability and audit uses Sections 1, 5 and 6.

### 1. Audit, Triage & Correction Card
- **Run Parameters & Minutes Stack:** `target_gw`, Planning Horizon, Solver Arm/Gap, Layer 1 preflight (`effective_model`, `selection_reason`, `freshness_status`, settled prefix), Layer 2 source (archived CSV path or `Internal Minutes Baseline`), and fallback squad defaults (`£0.0m` ITB / `1 FT` / `now_cost`, or reconstructed Entry ID summary).
- **Availability Evidence Receipt & Compiler Integrity:** Report `schema_version`, `source_policy_version`, `resolver_version`, `revision` (`0` or `1` with `parent_digest`), `input_digest`, `evidence_digest`, `resolution_digest`, `compiled_digest`, bounded shortlist coverage (`reviewed_player_ids` count + `search` counts `complete`/`incomplete`/`failed`), outcome counts (`resolved`/`no_change`/`unresolved`), quarantined `rejections` (by reason), and active `hard_dnp_exception`s. When receipt verification fails and `broad_pool_shield_fallback` runs, display banner: `[FALLBACK: Broad Pool Shield + Existing Baseline — No Valid Availability Evidence Receipt]`.
- **Receipt-Driven Fixture Resolutions Table:** List resolved/overridden players: `Player`, `Pos`, `GW`, `Fixture`, `Availability`, `Selection`, `Outcome`, `Absence / Exception`, `Reason Codes`, `Source Tier / Provenance`, `Baseline -> Compiled xMins`. Render Double Gameweek fixtures with differing availability or minutes on separate rows (`GW{gw} Fix {fid1}`, `GW{gw} Fix {fid2}`) — never collapse unequal DGW fixtures into averaged/shared GW totals. Summarize `no_change` counts and material `unresolved` roles.
- **Step 5 Subagent Audit & CSV-Hash Gate:** Report `PASS` or `CORRECTION_NEEDED`, cited findings, rev-1 `review_additions` (`solution_player` / `required_counterpart`), `csv_changed` boolean (`previous_compiled_digest` vs `compiled_digest`), and whether single `--rerun` solve executed or skipped via hash gate.

### 2. Transfer Ledger Summary Table
Columns include `GW` · `Chip` · `FT before moves` · `FT spent` · `FT left after moves` · `FT available next GW` · `Hits` · `Move` · `Bank after (£m)`.
- Read `ft` and `ft_after` from `data/solution.json` (`weeks[]`) for the before-moves and next-GW allowances. `ft_after` already includes any next-GW accrual and cap.
- Calculate `FT spent = min(ft, ft_used)` and `FT left after moves = ft - FT spent`. The solver's `ft_used` may include paid moves. Show paid hits from `hits`.
- For Free Hit and Wildcard, display zero FT spent and preserve the before-moves balance in the after-moves column. Read the next-GW allowance from `ft_after`. Use the chip-specific move label and `transfer_count` for Wildcard swaps. Bench Boost and Triple Captain use the regular calculation.
- Example with two free transfers and two moves without a chip. Show `2 before moves · 2 spent · 0 left after moves · 1 available next GW`.
- Call out whether injured, suspended, or dropped squad members are held on bench or sold.

### 3. Every-Gameweek Transfer & Lineup Cards (`GW{start}`–`GW{end}`)
One card per Gameweek across full horizon:
- Header: `### GW{gw} — {lineup_xpts} xPts ({Starting Shape})` (+ active chip badge)
- **Transfer:** `Sell {Player} (£{sell}m) -> Buy {Player} (£{buy}m)`, `Free Hit Squad (15 temporary picks)` on `FH`, `Wildcard Rebuild ({transfer_count} swaps)` on `WC`, or `Roll FT` (non-`FH`/non-`WC` 0-transfer weeks only)
- **FT & Bank** · Show FT before moves, FT spent, FT left after moves, and FT available in the named next Gameweek using the ledger rules above. Show hits and bank before and after.
- **Captaincy:** `Captain: {Name} (C) ({xpts}) · Vice-Captain: {Name} (V) ({xpts})`
- **Starting XI by position (`GK`, `DEF`, `MID`, `FWD`)** with `xPts` and `(C)`/`(V)` tags
- **Ordered Bench (`GK`, `1`, `2`, `3`)** with `xPts`

### 4. Top 10 Final Projections by Position (`GKP`, `DEF`, `MID`, `FWD`)
Aggregate saved post-cascade fixture projections over `GW{start}..GW{end}`. Rank within position by unrounded horizon xPts descending, then starting-GW xPts descending, then player ID ascending. Use one table per requested position and rank by row order.

Compact columns for each position: `Player (club)`, `Price (£m)`, `GW{start} xPts`, `GW{start}–{end} xPts`, `xMins/GW`. Include flagged or conditional availability beside name where material. Divide horizon minutes by Gameweeks in requested range, including blanks.

On “Top 10 with drivers” or “projection breakdown”, show these position-specific columns first. Label each as expected points per GW.

- **GKP:** Clean sheets, saves
- **DEF:** Clean sheets, defensive contributions
- **MID:** Goals, assists
- **FWD:** Goals, assists

On “Top 10 value”, rank by horizon xPts divided by snapshot price in £m. Label column `Horizon xPts/£m` and retain price, horizon points and expected minutes. Explain that ratio measures forecast points per unit of current price. Transfer gain requires comparison against existing squad or another plan.

On “full projection components”, include position-specific columns below. Use unified `/GW` naming so components sum to `xPts/GW`.
- **GKP:** `App/GW`, `CS/GW`, `Save/GW`, `Bonus/GW`, `GC/GW`, `Other/GW`
- **DEF:** `App/GW`, `CS/GW`, `DefCon/GW`, `Goal/GW`, `Ast/GW`, `Bonus/GW`, `GC/GW`, `Other/GW`
- **MID:** `App/GW`, `Goal/GW`, `Ast/GW`, `CS/GW`, `DefCon/GW`, `Bonus/GW`, `Other/GW`
- **FWD:** `App/GW`, `Goal/GW`, `Ast/GW`, `Bonus/GW`, `DefCon/GW`, `Other/GW`

### 5. Strategic Variance Audit
Paid Hit Hurdle checks, Starter xMins floor violations/slacks, 1st Outfield Bench xMins coverage, Defensive Club Stacking (`DEF+GK`), Goalkeeper Transfer Friction.

### 6. Minutes Audit & Artifact Links
Tag starting, Free Hit, held flagged/rotation-risk, and transfer players with ADR 0083 tier provenance (`[Tier 0: Protected 0m]`, `[Tier 1: Receipt (<availability>/<selection>)]`, `[Tier 2: Dated Continuity]`, `[Tier 3: External CSV]`, `[Tier 3: Soft Shield]`, `[Tier 3: Native Champion]`). For unequal Double Gameweek fixtures, display per-fixture breakdown (`Fix {fid1}: {x1}m / Fix {fid2}: {x2}m`). Link local gitignored `data/solution.json`, `data/planner/evidence_gw{gw}.json`, and `data/planner/xmins_override.csv` (marking receipt and override CSV local-only, never committed or synced).
