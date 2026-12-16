# Transfer Plan Report & Delivery

Reference for Step 6 final presentation.

## Delivery Mode

- **Codex desktop (inline viz supported):** Embed report via Visualize content reference AND save self-contained HTML to `data/planner/`.
- **Codex CLI / unsupported preview:** Lead in plain text with headline transfer, chip, captain, Free Transfers, and key audit summary; then provide absolute HTML path in `data/planner/` and platform browser-open command (`xdg-open` on Linux, `open` on macOS).
- **Canvas:** Use `.canvas.tsx` only when target client renders Canvas.
- **Verification before linking:** Verify saved HTML opens cleanly, Gameweek selector switches across `GW{start}..GW{end}`, and all ledger rows, receipt tables, and lineups render.

## Required Sections (All 6)

### 1. Audit, Triage & Correction Card
- **Run Parameters & Minutes Stack:** `target_gw`, Planning Horizon, Solver Arm/Gap, Layer 1 preflight (`effective_model`, `selection_reason`, `freshness_status`, settled prefix), Layer 2 source (archived CSV path or `Internal Minutes Baseline`), and fallback squad defaults (`£0.0m` ITB / `1 FT` / `now_cost`, or reconstructed Entry ID summary).
- **Availability Evidence Receipt & Compiler Integrity:** Report `schema_version`, `source_policy_version`, `resolver_version`, `revision` (`0` or `1` with `parent_digest`), `input_digest`, `evidence_digest`, `resolution_digest`, `compiled_digest`, bounded shortlist coverage (`reviewed_player_ids` count + `search` counts `complete`/`incomplete`/`failed`), outcome counts (`resolved`/`no_change`/`unresolved`), quarantined `rejections` (by reason), and active `hard_dnp_exception`s. When receipt verification fails and `broad_pool_shield_fallback` runs, display banner: `[FALLBACK: Broad Pool Shield + Existing Baseline — No Valid Availability Evidence Receipt]`.
- **Receipt-Driven Fixture Resolutions Table:** List resolved/overridden players: `Player`, `Pos`, `GW`, `Fixture`, `Availability`, `Selection`, `Outcome`, `Absence / Exception`, `Reason Codes`, `Source Tier / Provenance`, `Baseline -> Compiled xMins`. Render Double Gameweek fixtures with differing availability or minutes on separate rows (`GW{gw} Fix {fid1}`, `GW{gw} Fix {fid2}`) — never collapse unequal DGW fixtures into averaged/shared GW totals. Summarize `no_change` counts and material `unresolved` roles.
- **Step 5 Subagent Audit & CSV-Hash Gate:** Report `PASS` or `CORRECTION_NEEDED`, cited findings, rev-1 `review_additions` (`solution_player` / `required_counterpart`), `csv_changed` boolean (`previous_compiled_digest` vs `compiled_digest`), and whether single `--rerun` solve executed or skipped via hash gate.

### 2. Transfer Ledger Summary Table
Columns: `GW` · `Chip` · `FT Before` · `Used` · `FT Left` · `Hits` · `Move (Sell £m -> Buy £m, or Roll FT)` · `Bank After (£m)`.
- Read `ft` (`FT Before`), `ft_used` (`Used`), `ft_after` (`FT Left`), and `transfer_count` directly from `data/solution.json` (`weeks[]`) — never reconstruct with mental arithmetic.
- **Chip FT rules:**
  - `FH`: `Used = 0`, `FT Left = FT Before` (never add `+1 FT`, never label `Roll FT`).
  - `WC`: `Used = 0` (`{transfer_count} WC swaps` or individual buys/sells), `FT Left = FT Before` (never deduct FTs, never add `+1 FT`).
  - `BB` / `TC`: Normal FT arithmetic (`ft_used = transfer_count`, `ft_after = min(5, max(1, ft - ft_used + 1))`).
- Call out whether injured, suspended, or dropped squad members are held on bench or sold.

### 3. Every-Gameweek Transfer & Lineup Cards (`GW{start}`–`GW{end}`)
One card per Gameweek across full horizon:
- Header: `### GW{gw} — {lineup_xpts} xPts ({Starting Shape})` (+ active chip badge)
- **Transfer:** `Sell {Player} (£{sell}m) -> Buy {Player} (£{buy}m)`, `Free Hit Squad (15 temporary picks)` on `FH`, `Wildcard Rebuild ({transfer_count} swaps)` on `WC`, or `Roll FT` (non-`FH`/non-`WC` 0-transfer weeks only)
- **FT & Bank:** `{ft} before -> {ft_used} used -> {ft_after} FT left · Hits: {hits} · Bank: £{bank_before}m -> £{bank_after}m`
- **Captaincy:** `Captain: {Name} (C) ({xpts}) · Vice-Captain: {Name} (V) ({xpts})`
- **Starting XI by position (`GK`, `DEF`, `MID`, `FWD`)** with `xPts` and `(C)`/`(V)` tags
- **Ordered Bench (`GK`, `1`, `2`, `3`)** with `xPts`

### 4. Top 10 Final Projections by Position (`GKP`, `DEF`, `MID`, `FWD`)
Aggregate post-cascade `ProjectionContract` (`model.predict(df_feat, horizon)` built with `xmins_override="data/planner/xmins_override.csv"`) over `GW{start}..GW{end}`, sorted by `Total xPts` descending, top 10 per position. Use unified `/GW` naming so component rates sum to `xPts/GW` (positive drivers left, deductions `GC/GW`, `Other/GW` last):
- **Base (all positions):** `Rank`, `Player`, `Club`, `Price`, `GW{start} xPts`, `Total xPts`, `xPts/GW`, `xPts/£m`, `xMins/GW`
- **GKP:** `App/GW`, `CS/GW`, `Save/GW`, `Bonus/GW`, `GC/GW`, `Other/GW`
- **DEF:** `App/GW`, `CS/GW`, `DefCon/GW`, `Goal/GW`, `Ast/GW`, `Bonus/GW`, `GC/GW`, `Other/GW`
- **MID:** `App/GW`, `Goal/GW`, `Ast/GW`, `CS/GW`, `DefCon/GW`, `Bonus/GW`, `Other/GW`
- **FWD:** `App/GW`, `Goal/GW`, `Ast/GW`, `Bonus/GW`, `DefCon/GW`, `Other/GW`

### 5. Strategic Variance Audit
Paid Hit Hurdle checks, Starter xMins floor violations/slacks, 1st Outfield Bench xMins coverage, Defensive Club Stacking (`DEF+GK`), Goalkeeper Transfer Friction.

### 6. Minutes Audit & Artifact Links
Tag starting, Free Hit, held flagged/rotation-risk, and transfer players with ADR 0083 tier provenance (`[Tier 0: Protected 0m]`, `[Tier 1: Receipt (<availability>/<selection>)]`, `[Tier 2: Dated Continuity]`, `[Tier 3: External CSV]`, `[Tier 3: Soft Shield]`, `[Tier 3: Native Champion]`). For unequal Double Gameweek fixtures, display per-fixture breakdown (`Fix {fid1}: {x1}m / Fix {fid2}: {x2}m`). Link local gitignored `data/solution.json`, `data/planner/evidence_gw{gw}.json`, and `data/planner/xmins_override.csv` (marking receipt and override CSV local-only, never committed or synced).
