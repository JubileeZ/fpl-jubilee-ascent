# Transfer Plan Report & Delivery

Reference for Step 6 final presentation.

## Delivery Mode

- **Codex desktop (inline viz supported):** Embed report via Visualize content reference AND save self-contained HTML to `data/planner/`.
- **Codex CLI / unsupported preview:** Lead in plain text with headline transfer, chip, captain, Free Transfers, and key audit summary; then provide absolute HTML path in `data/planner/` and platform browser-open command (`xdg-open` on Linux, `open` on macOS).
- **Canvas:** Use `.canvas.tsx` only when target client renders Canvas.
- **Verification before linking:** Verify saved HTML opens cleanly, Gameweek selector switches across `GW{start}..GW{end}`, and all ledger rows and lineups render.

## Required Sections (All 6)

### 1. Audit, Triage & Correction Card
- **Run Parameters & Minutes Stack:** `target_gw`, Planning Horizon, Solver Arm/Gap, Layer 1 preflight (`effective_model`, `selection_reason`, `freshness_status`, settled prefix), Layer 2 source (archived CSV path or `Internal Minutes Baseline`), and any fallback squad defaults applied (`£0.0m` ITB / `1 FT` / `now_cost`, or reconstructed Entry ID summary).
- **Layer 3 Triage Summary:** `Broad Pool Shield` count, per-position market review counts (`GKP/DEF/MID/FWD`), table of auto-applied overrides vs kept baselines (Player, Pos, Price, Status/Trigger, Dated Intel, Before → Applied xMins), and material `unresolved` roles.
- **Step 5 Subagent Verdict:** `PASS` or `CORRECTION_NEEDED`, cited findings, rerun delta, and any unverified new buy introduced by a Step 5 rerun.

### 2. Transfer Ledger Summary Table
Columns: `GW` · `Chip` · `FT Before` · `Used` · `FT Left` · `Hits` · `Move (Sell £m -> Buy £m, or Roll FT)` · `Bank After (£m)`.
- Read `ft` (`FT Before`), `ft_used` (`Used`), `ft_after` (`FT Left`), and `transfer_count` directly from `data/solution.json` (`weeks[]`) — never reconstruct with mental arithmetic.
- **Chip FT rules:**
  - `FH`: `Used = 0`, `FT Left = FT Before` (never add `+1 FT`, never label `Roll FT`).
  - `WC`: `Used = 0` (`{transfer_count} WC swaps` or individual buys/sells), `FT Left = FT Before` (never deduct FTs, never add `+1 FT`).
  - `BB` / `TC`: Normal FT arithmetic (`ft_used = transfer_count`, `ft_after = min(5, max(1, ft - ft_used + 1))`).
- Call out whether injured or dropped squad members are held on bench or sold.

### 3. Every-Gameweek Transfer & Lineup Cards (`GW{start}`–`GW{end}`)
One card per Gameweek across the full horizon:
- Header: `### GW{gw} — {lineup_xpts} xPts ({Starting Shape})` (+ active chip badge)
- **Transfer:** `Sell {Player} (£{sell}m) -> Buy {Player} (£{buy}m)`, `Free Hit Squad (15 temporary picks)` on `FH`, `Wildcard Rebuild ({transfer_count} swaps)` on `WC`, or `Roll FT` (non-`FH`/non-`WC` 0-transfer weeks only)
- **FT & Bank:** `{ft} before -> {ft_used} used -> {ft_after} FT left · Hits: {hits} · Bank: £{bank_before}m -> £{bank_after}m`
- **Captaincy:** `Captain: {Name} (C) ({xpts}) · Vice-Captain: {Name} (V) ({xpts})`
- **Starting XI by position (`GK`, `DEF`, `MID`, `FWD`)** with `xPts` and `(C)`/`(V)` tags
- **Ordered Bench (`GK`, `1`, `2`, `3`)** with `xPts`

### 4. Top 10 Final Projections by Position (`GKP`, `DEF`, `MID`, `FWD`)
Aggregate post-cascade `ProjectionContract` (`model.predict(df_feat, horizon)` with `xmins_override=data/planner/xmins_override.csv`) over `GW{start}..GW{end}`, sorted by `Total xPts` descending, top 10 per position. Use unified `/GW` naming so component rates sum to `xPts/GW` (positive drivers left, deductions `GC/GW`, `Other/GW` last):
- **Base (all positions):** `Rank`, `Player`, `Club`, `Price`, `GW{start} xPts`, `Total xPts`, `xPts/GW`, `xPts/£m`, `xMins/GW`
- **GKP:** `App/GW`, `CS/GW`, `Save/GW`, `Bonus/GW`, `GC/GW`, `Other/GW`
- **DEF:** `App/GW`, `CS/GW`, `DefCon/GW`, `Goal/GW`, `Ast/GW`, `Bonus/GW`, `GC/GW`, `Other/GW`
- **MID:** `App/GW`, `Goal/GW`, `Ast/GW`, `CS/GW`, `DefCon/GW`, `Bonus/GW`, `Other/GW`
- **FWD:** `App/GW`, `Goal/GW`, `Ast/GW`, `Bonus/GW`, `DefCon/GW`, `Other/GW`

### 5. Strategic Variance Audit
Paid Hit Hurdle checks, Starter xMins floor violations/slacks, 1st Outfield Bench xMins coverage, Defensive Club Stacking (`DEF+GK`), Goalkeeper Transfer Friction.

### 6. Minutes Audit & Artifact Links
Tag starting, Free Hit, and transfer players with minutes source (`[Native Champion]`, `[External CSV]`, `[Shield: Xm]`, `[Custom Curve: Xm]`), and link `data/solution.json` and `data/planner/xmins_override.csv`.
