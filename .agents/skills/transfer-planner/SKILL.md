---
name: transfer-planner
description: Generate optimal FPL Transfer Plans and starting lineups over a Planning Horizon using MILP with default-and-go execution.
disable-model-invocation: true
---

# Transfer Planner

Plan optimal transfers and starting lineups across upcoming Gameweeks via Mixed-Integer Linear Programming (MILP) on the three-tier **Minutes Cascade**: Layer 1 (`resolve_weekly_planner_model`) → Layer 2 (external xMins CSV if supplied in prompt, else **Internal Minutes Baseline** `SP_Soft_Shield_M1`) → Layer 3 (**Broad Pool Shield** + evidence-backed **Targeted Availability Overrides**).

**Operating Rule — Default-and-Go:** Resolve defaults automatically and execute Steps 1–6 end-to-end without asking permission. Pause **only** when a Conflict or Stop Gate triggers.

## Defaults

| Parameter | Default | Notes |
|---|---|---|
| `Transfer Plan Start` (`target_gw`) | First open deadline | `deadline_time > now_utc` from `data/processed/gameweeks.parquet` |
| `Transfer Plan Horizon` | `10` GWs (`GW{start}`–`GW{min(start+9, 38)}`) | Recommended `<= 12` GWs at `gap=0.0`; hard cap `19` / `GW38` |
| Solver Arm | `strategic` (`--arm strategic`) | Run `uv run python -m commands.solve --help` for flags & ADR 0081 `F3` controls |
| Solver Gap | `0.0` (exact proof) | Use `--gap 0.002` only when user selects `13–19` GWs |
| Minutes Layer 2 | External CSV if path in prompt; else `SP_Soft_Shield_M1` | Never prompt to ask whether an external CSV exists |
| Booked Chips | None | Honor explicit prompt flags (`--use-wc`, `--use-fh`, `--use-bb`, `--use-tc`) |

## Conflict & Stop Gates

Stop and ask the user **only** when any condition below holds; never run above presetup caps:

| Trigger | Action |
|---|---|
| `horizon > 19` or end GW `> 38` | Refuse run above presetup caps (`MAX_PLANNING_HORIZON = 19`, `GW38`); ask user to pick a horizon within cap |
| Booked chip or requested GW outside active 10-GW horizon (e.g., `GW16–25` default vs `WC26`) | Pause; report required horizon + presetup limits (`<=12` GWs at `gap=0.0`, `13–19` GWs with `--gap 0.002`, hard cap `19` / `GW38`); ask which horizon/gap to run |
| Explicit `13 <= horizon <= 19` with no `--gap` given | Pause; ask whether to run `--gap 0.002` or shorten to `<=12` GWs at `gap=0.0` |
| Unavailable, duplicate, or same-GW chip conflict | Pause; report `user_chips.parquet` availability (`Chip Set 1` GW1–19 vs `Chip Set 2` GW20–38) |
| External CSV missing or lacks `ID` + `{target_gw}_xMins` / `{target_gw}_mins` | Pause; report missing file or columns |
| `StaleCheckoutError` from `resolve_weekly_planner_model` | Stop; instruct user to run `git pull` manually (never auto-pull) |
| Live auth fails and prompt lacks Entry ID or 15-player squad | Read [squad-fallback.md](squad-fallback.md) and ask **once** (saved Entry ID, another Entry ID, or 15 players) |

## Workflow

### Step 1 — Live Sync & Conflict Check
Run `uv run python -m commands.refresh_data [--entry-id <id>]`.
- If auth fails (or user passed an Entry ID or 15-player squad directly in prompt), follow [squad-fallback.md](squad-fallback.md).
- Inspect `gameweeks.parquet`, `user_picks.parquet`, `user_state.parquet`, `user_chips.parquet`, and `resolve_weekly_planner_model()`.
- **Done when:** `target_gw`, User Squad, and model preflight are loaded and zero Conflict & Stop Gates trigger.

### Step 2 — Minutes Layering (Layers 1 & 2)
- **External CSV in prompt:** Validate `ID` and `{target_gw}_xMins` (or `{target_gw}_mins`). Archive a timestamped copy to gitignored `data/external/solio/<season>/gw{target_gw:02d}_{YYYY-MM-DDTHHMM}.csv` (skip if identical SHA-256 exists; never place in `data/archive/` or commit).
- **No CSV in prompt:** Proceed silently with `Internal Minutes Baseline` (`SP_Soft_Shield_M1`).
- **Done when:** Layer 2 source is validated (and archived if external).

### Step 3 — Layer 3 Minutes Guard & Market Review
Read [minutes-review.md](minutes-review.md) before running triage.
1. Run `uv run python -m commands.injury_triage --target_gw <gw> --horizon <h> [--base-csv <path>] --json`.
2. Scan Premier League club news/lineups ahead of `GW{target_gw}`; write dated HTTPS leads to `.tmp/agent/role_evidence.json` when applicable, else omit `--role-evidence`.
3. Run `uv run python -m commands.transfer_scouting --target-gw <gw> --horizon <h> [--base-csv <path>] [--role-evidence .tmp/agent/role_evidence.json]` (omit `--model` so scouting uses Confirmed Champion).
4. Auto-apply **Broad Pool Shield** plus only overrides meeting [minutes-review.md](minutes-review.md) criteria (`--set` / `--set-gw`) into `data/planner/xmins_override.csv`; mark ambiguous cases `unresolved`.
- **Done when:** `data/planner/xmins_override.csv` is written with Shield + verified overrides.

### Step 4 — Solve MILP
Run:
```bash
uv run python -m commands.solve \
  --target_gw <gw> --horizon <h> --gap <gap> --arm <arm> \
  --xmins-override data/planner/xmins_override.csv \
  [--champion | --model <eligible_model>] \
  [--use-wc <gw>] [--use-fh <gw>] [--use-bb <gw>] [--use-tc <gw>] \
  [--scenarios] --force
```
Omit `--rerun` on the initial solve.
- **Done when:** `data/solution.json` exists for `GW{gw}..GW{end}` with exit code `0`.

### Step 5 — Post-Solve Subagent Audit (Max 1 Rerun)
1. Extract manifest: `uv run python -m commands.injury_triage --audit-solution data/solution.json --output data/planner/xmins_override.csv --json`.
2. Dispatch `self` subagent (`Role: Solution Curve Verifier`) to web-verify `transfers_in`, `free_hit_picks`, `held_flagged`, `held_rotation_risk`, and notable `transfers_out`, returning JSON `{"status": "PASS" | "CORRECTION_NEEDED", "explanation": "...", "corrections": {"<pid>": [...]}}`.
3. If `CORRECTION_NEEDED`, re-synthesize `data/planner/xmins_override.csv` with `corrections` and run **one** final `commands.solve` passing `--rerun --force` (preserving `meta.reviewed_base_model`).
- **Done when:** Subagent verdict is `PASS`, or 1 correction rerun completed.

### Step 6 — Deliver Report & Cleanup
Read [report-format.md](report-format.md).
- Project final post-cascade `ProjectionContract`, build self-contained HTML in `data/planner/`, and verify it opens with working GW selector and complete rows.
- Delete temporary `.tmp/agent/` scratch files before final response.
- **Done when:** Report delivered per client mode (`report-format.md`) and `.tmp/agent/` cleaned.

## References (Load on Demand)
- [squad-fallback.md](squad-fallback.md) — No-credentials Entry ID / manual 15-player squad resolution (load only when `refresh_data` auth fails or squad passed manually).
- [minutes-review.md](minutes-review.md) — Layer 3 evidence rules, `transfer_scouting` queue, role-evidence schema, and `--shadow` mode.
- [report-format.md](report-format.md) — 6-section output contract, HTML/CLI delivery, and projection table columns.
