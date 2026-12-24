---
name: transfer-planner
description: Generate optimal FPL Transfer Plans and starting lineups over a Planning Horizon using MILP with default-and-go execution.
disable-model-invocation: true
---

# Transfer Planner

Plan optimal transfers and starting lineups across upcoming Gameweeks via Mixed-Integer Linear Programming (MILP) on three-tier **Minutes Cascade**: Layer 1 (`resolve_weekly_planner_model`) → Layer 2 (external xMins CSV if supplied in prompt, else **Internal Minutes Baseline** `SP_Soft_Shield_M1`) → Layer 3a (`Availability Evidence Receipt` + `Deterministic Minutes Compiler` producing fixture-grained overrides). Keep Site projection exports isolated from planner receipts and local override CSVs (`ADR 0072`).

**Operating Rule — Default-and-Go:** Resolve defaults automatically and execute Steps 1–6 end-to-end without asking permission. Pause **only** when Conflict or Stop Gate triggers.

## Defaults

| Parameter | Default | Notes |
|---|---|---|
| `Transfer Plan Start` (`target_gw`) | First open deadline | `deadline_time > now_utc` from `data/processed/gameweeks.parquet` |
| `Transfer Plan Horizon` | `10` GWs (`GW{start}`–`GW{min(start+9, 38)}`) | Recommended `<= 12` GWs at `gap=0.0`; hard cap `19` / `GW38` |
| Solver Arm | `strategic` (`--arm strategic`) | Run `uv run python -m commands.solve --help` for flags & ADR 0081 `F3` controls |
| Solver Gap | `0.0` (exact proof) | Use `--gap 0.002` only when user selects `13–19` GWs |
| Minutes Layer 2 | External CSV if path in prompt; else `SP_Soft_Shield_M1` | Never prompt to ask whether external CSV exists |
| Booked Chips | None | Honor explicit prompt flags (`--use-wc`, `--use-fh`, `--use-bb`, `--use-tc`) |

## Conflict & Stop Gates

Stop and ask user **only** when condition below holds; never run above presetup caps:

| Trigger | Action |
|---|---|
| `horizon > 19` or end GW `> 38` | Refuse run above presetup caps (`MAX_PLANNING_HORIZON = 19`, `GW38`); ask user to pick horizon within cap |
| Booked chip or requested GW outside active 10-GW horizon (e.g., `GW16–25` default vs `WC26`) | Pause; report required horizon + presetup limits (`<=12` GWs at `gap=0.0`, `13–19` GWs with `--gap 0.002`, hard cap `19` / `GW38`); ask which horizon/gap to run |
| Explicit `13 <= horizon <= 19` with no `--gap` given | Pause; ask whether to run `--gap 0.002` or shorten to `<=12` GWs at `gap=0.0` |
| Unavailable, duplicate, or same-GW chip conflict | Pause; report `user_chips.parquet` availability (`Chip Set 1` GW1–19 vs `Chip Set 2` GW20–38) |
| External CSV missing or lacks `ID` + `{target_gw}_xMins` / `{target_gw}_mins` | Pause; report missing file or columns |
| `StaleCheckoutError` from `resolve_weekly_planner_model` | Stop; instruct user to run `git pull` manually (never auto-pull) |
| Live auth fails and prompt lacks Entry ID or 15-player squad | Read [squad-fallback.md](squad-fallback.md) and ask **once** (saved Entry ID, another Entry ID, or 15 players) |

## Workflow

### Step 1 — Live Sync & Conflict Check
Run from the repository root. Before falling back to an Entry ID or manual squad, use the [credential preflight](squad-fallback.md#credential-preflight) in the same shell as the refresh. Codex Cloud and Antigravity can supply credentials through process environment variables even when the checkout has no `.env`.
- Apply the [Codex Cloud browser preflight](squad-fallback.md#codex-cloud-browser-preflight) when applicable, then run `uv run python -m commands.refresh_data [--entry-id <id>]` with the resulting environment. Verify fresh authenticated squad picks before solving. If squad sync fails, report the specific failure with secret values omitted.
- If auth fails (or user passed Entry ID or 15-player squad directly in prompt), follow [squad-fallback.md](squad-fallback.md).
- Inspect `gameweeks.parquet`, `user_picks.parquet`, `user_state.parquet`, `user_chips.parquet`, and `resolve_weekly_planner_model()`.
- Run `uv run python -m commands.sync_live_data hydrate --planner-dir .tmp/agent/planner-inputs` with a new run directory. When `processed_dir` is returned, pass that directory via `--processed-dir` to all scouting, triage, and solve commands in Steps 3–5. When it is absent, proceed with refreshed local inputs and retain the hydration warning.
- **Done when:** `target_gw`, User Squad, and model preflight loaded and zero Conflict & Stop Gates trigger.

### Step 2 — Minutes Layering (Layers 1 & 2)
- **External CSV in prompt:** Validate `ID` and `{target_gw}_xMins` (or `{target_gw}_mins`). Archive timestamped copy to gitignored `data/external/solio/<season>/gw{target_gw:02d}_{YYYY-MM-DDTHHMM}.csv` (skip if identical SHA-256 exists; never place in `data/archive/` or commit).
- **No CSV in prompt:** Proceed silently with `Internal Minutes Baseline` (`SP_Soft_Shield_M1`).
- **Done when:** Layer 2 source validated (and archived if external).

### Step 3 — Bounded Review, Receipt Emission & Deterministic Compilation
Read [minutes-review.md](minutes-review.md) before starting review.
Apply [team selection](minutes-review.md#team-selection) and [rotation evidence rules](minutes-review.md#rotation-evidence) here and in Step 5. LLM verifies player-specific claims. Python resolves conflicts and computes minutes.
1. Generate bounded deterministic shortlist:
   - `uv run python -m commands.injury_triage --target_gw <gw> --horizon <h> [--base-csv <path>] --json`
   - `uv run python -m commands.transfer_scouting --target-gw <gw> --horizon <h> [--base-csv <path>] [--material-player-id <id>] [--audit]` (omit `--model` so scouting uses Confirmed Champion). Save stdout to `.tmp/agent/scouting_gw{gw}.json`. Repeat `--material-player-id` for players central to the requested transfer decision. During post-launch blinded evaluation, include `--audit` and give the reviewer only `blind_ids` and identities.
2. Research **only** bounded shortlist (`squad_flagged`, `squad_rotation_risk`, `market_flagged_by_tier`, and `transfer_scouting` `candidate` players, plus `required_counterpart` clubmates on paired role shifts) using approved sources in `config/planner_source_registry.json`.
   - Reuse eligible `public_observation` leads covering the exact question and fixture. Translate verified facts into the same closed-enum receipt format. Search for missing facts. Keep paired changes unresolved when `paired_review_deferred` is set, subject to Tier 1 lineup / single-slot GKP rules.
3. Write `.tmp/agent/observations_gw{gw}.json` containing `review_list` (per-player `search` state) and closed-enum `observations` per [minutes-review.md](minutes-review.md) — **record factual claims and dates only; output zero numeric minute estimates or override CSV edits**.
4. Assemble `data/planner/evidence_gw{gw}.json` and compile fixture-grained `data/planner/xmins_override.csv` exclusively via `Deterministic Minutes Compiler`:
   ```bash
   uv run python -m commands.injury_triage \
     --target_gw <gw> --horizon <h> [--base-csv <path>] \
     --observations-file .tmp/agent/observations_gw{gw}.json \
     --emit-evidence data/planner/evidence_gw{gw}.json \
     --output data/planner/xmins_override.csv \
     --json
   ```
   Use `--evidence-file` for deterministic replays without extra `role_history`; omit legacy `--set` and `--set-gw`. If receipt assembly fails and cannot be repaired before deadline, run `commands.injury_triage` without `--observations-file` for `broad_pool_shield_fallback` and label fallback in report.
- **Done when:** `data/planner/evidence_gw{gw}.json` validates, fixture-grained `data/planner/xmins_override.csv` exists with recorded `compiled_digest`, and `.tmp/agent/observations_gw{gw}.json` holds closed-enum facts only.

### Step 4 — Solve MILP
Run:
```bash
uv run python -m commands.solve \
  --target_gw <gw> --horizon <h> --gap <gap> --arm <arm> \
  --xmins-override data/planner/xmins_override.csv \
  --audit-proof .tmp/agent/solve_proof_gw{gw}.json \
  [--champion | --model <eligible_model>] \
  [--use-wc <gw>] [--use-fh <gw>] [--use-bb <gw>] [--use-tc <gw>] \
  [--scenarios] --force
```
Omit `--rerun` on initial solve.
- After a successful solve with a receipt, run `uv run python -m commands.sync_live_data record-audit --scouting-report .tmp/agent/scouting_gw{gw}.json --receipt data/planner/evidence_gw{gw}.json --override-csv data/planner/xmins_override.csv --solution data/solution.json --solve-proof .tmp/agent/solve_proof_gw{gw}.json` to preserve revision zero locally.
- **Done when:** `data/solution.json` exists for `GW{gw}..GW{end}` with exit code `0`.

### Step 5 — Additive, CSV-Hash-Gated Post-Solve Audit (Max 1 Rerun)
Include [team selection](minutes-review.md#team-selection) and [rotation evidence rules](minutes-review.md#rotation-evidence) in Solution Curve Verifier instructions. Preserve original fixture scope.
1. Extract manifest: `uv run python -m commands.injury_triage --audit-solution data/solution.json --output data/planner/xmins_override.csv --json`.
2. Dispatch `self` subagent (`Role: Solution Curve Verifier`) to web-verify `transfers_in`, `free_hit_picks`, `held_flagged`, `held_rotation_risk`, and notable `transfers_out` using approved `config/planner_source_registry.json` sources, returning closed-enum JSON only (**never raw minute arrays**):
   ```json
   {
     "status": "PASS | CORRECTION_NEEDED",
     "explanation": "...",
     "review_additions": [{"player_id": 123, "search": "complete", "added_for": "solution_player"}],
     "observations": []
   }
   ```
   `review_additions` carries **only** newly surfaced `solution_player` or `required_counterpart` players not in rev-0 (`[]` when appending observations solely for existing rev-0 players; rev-0 reviews stay immutable).
3. If `CORRECTION_NEEDED`:
   - Copy rev-0 receipt to `.tmp/agent/evidence_gw{gw}_rev0.json`.
   - Write `.tmp/agent/observations_gw{gw}_rev1.json` with `"evaluated_at"`, `"review_list": <review_additions>`, and new `"observations"` (fresh unique `id`s; preserve rev-0 `role_history` if any).
   - Compile append-only revision-1 receipt + fixture CSV:
     ```bash
     uv run python -m commands.injury_triage \
       --target_gw <gw> --horizon <h> [--base-csv <path>] \
       --observations-file .tmp/agent/observations_gw{gw}_rev1.json \
       --parent-evidence-file .tmp/agent/evidence_gw{gw}_rev0.json \
       --emit-evidence data/planner/evidence_gw{gw}.json \
       --output data/planner/xmins_override.csv \
       --json
     ```
   - **CSV-hash gate:** Run **one** final `commands.solve` passing `--rerun --force` (preserving `meta.reviewed_base_model`) **only** when compiler JSON reports `"csv_changed": true`. When `"csv_changed": false`, skip rerun and retain `data/solution.json`.
   - Record revision one with the same `record-audit` command and updated receipt. Include `--solution` and updated `--solve-proof` only after a changed-CSV rerun succeeds. Save returned `session_id`. Use `commands.sync_live_data restore-rev0 --gw <gw> --session-id <id> --output-dir <new-local-dir>` to retrieve preserved revision-zero artifacts.
- **Done when:** Subagent verdict is `PASS`, revision-1 compilation yields `"csv_changed": false`, or 1 revision-1 rerun completed.

### Step 6 — Deliver Report & Cleanup
Read [report-format.md](report-format.md).
- Prepare local, run-scoped appendix data from the final post-cascade `ProjectionContract` and verified solution before cleanup. Deliver the deadline card, horizon roadmap, audit outcome, and appendix menu in chat. Render requested appendices from saved run data without refreshing or solving. Generate interactive HTML only on request.
- Keep `data/planner/evidence_gw{gw}.json` and `data/planner/xmins_override.csv` strictly local/gitignored (never commit or sync across devices); delete `.tmp/agent/` scratch files before final response.
- **Done when:** The chat roadmap covers every solved Gameweek, the current deadline card includes the complete XI and bench, saved appendix data covers the same horizon, any requested HTML version is verified, and `.tmp/agent/` is cleaned.

### Optional handoff — Review the deadline lineup

When the user asks for a single-Gameweek, no-transfer lineup review, invoke [review-fpl-lineup](../review-fpl-lineup/SKILL.md) after saving the final run. Pass its snapshot path and the requested Gameweek. Identify any planned opening moves or Free Hit so the review can resolve the actual fixed squad.

## References (Load on Demand)
- [squad-fallback.md](squad-fallback.md) — No-credentials Entry ID / manual 15-player squad resolution (load only when `refresh_data` auth fails or squad passed manually).
- [minutes-review.md](minutes-review.md) — Bounded shortlist, source-tier rubric, closed fact-state observation format, Deterministic Minutes Compiler rules, and `--shadow` mode.
- [report-format.md](report-format.md) — Deadline report, appendix retrieval, receipt/provenance, and position tables.
