# Layer 3 Minutes Guard & Market Review

Reference for Step 3 (`injury_triage`, club scan, `transfer_scouting`, and auto-applied `Targeted Availability Overrides`).

## 1. Broad Pool Shield & Internal Minutes Baseline

`uv run python -m commands.injury_triage --target_gw <gw> --horizon <h> [--base-csv <path>] --json` builds Layer 3 (`scale_states_to_target`) across the pool:
- **Suspensions (`status == 's'`):** `0.0` xMins before `return_gw`, then restore match-fit baseline at `return_gw`.
- **Dated injuries (`status == 'i'` + return date):** `0.0` pre-return, `20m -> 65m` **Injury Return Curve** on `return_gw` / `return_gw + 1`, then steady-state Layer 2 or native Champion (`>= 45m`).
- **Unknown-return (`i`, `n`), `u`, doubtfuls (`75/50/25`):** `u` zeroes horizon; `n` zeroes `t=0` only; unknown `i`/`n` and `d` (`75/50/25`) apply `S-1`-calibrated empirical recovery curves when `--base-csv` is omitted.
- **Internal `M1` GKP baseline (when `--base-csv` omitted):** `89m`/`1m` club GKP split; healthy outfielders inherit Layer 1 Native Champion.
- **`Squad Minutes Audit` (`squad_rotation_risk`):** Flags all 15 **User Squad** players (even `status == 'a'`) with recent `< 60m` / non-start appearances, `> 25m` recent-vs-Layer-2 gap, or multi-week Layer 2 cliffs (`>= 25m` drop below `65m`).
- **`market_flagged_by_tier`:** Extracts flagged market candidates across Position x Price brackets.

## 2. Pre-Deadline Club Scan & `transfer_scouting`

1. Scan each Premier League club before the deadline for signings, direct replacements, returns, and rotations using dated HTTPS club news and confirmed lineups (check both teammates when a role shifts).
2. Write valid leads to `.tmp/agent/role_evidence.json` (omit file/flag when none exist). Schema: JSON list of objects with `player_id` (int), `kind` (`new_signing` | `replacement` | `return` | `rotation`), `source` (HTTPS URL), `published_at` (tz-aware ISO timestamp), `first_gw` (int), `last_gw` (int), `detail` (competitor + uncertainty), optional `minutes_impact` (`0–90`).
3. Run `uv run python -m commands.transfer_scouting --target-gw <gw> --horizon <h> [--base-csv <path>] [--role-evidence .tmp/agent/role_evidence.json]` (omit `--model` so shortlist uses Confirmed Champion regardless of solve model; record both in report).
4. Review up to 30 extra market players once per deadline (`4 GKP`, `10 DEF`, `10 MID`, `6 FWD`), prioritized by `minutes_impact` descending then Champion xP across price bands, plus all User Squad (`squad_flagged`, `squad_rotation_risk`) and `market_flagged_by_tier`.

## 3. Strict Auto-Apply Evidence Criteria

Record `adjust`, `keep`, or `unresolved` with dated source and reason for every reviewed player:

- **Outfield return:** Usual role requires `>= 5` starts in last `6` fit eligible league fixtures before injury (include fit benchings; exclude documented absences and injury-onset fixture). Match-fit reference = median start minutes in that window. Cleared flag alone opens review. After a comeback appearance, auto-propose up to `60m` (manager confirms start readiness, uncertain workload) or `65m` (fresh readiness evidence, no setback), capped at match-fit reference. Fit loss of place blocks injury restoration.
- **Goalkeeper role:** Review both club keepers after explicit manager backing for next fixture or `2` consecutive league starts ahead of an available rival. Injury cover or uncertain availability → `unresolved`. Auto-propose paired minutes (`75/15` plausible starter, `90/0` clear selection).
- **BGW / DGW scope:** Never apply one-fixture evidence to a Blank or Double Gameweek total cell; mark `unresolved`.
- **Curves & synthesis:**
  - Pre-return: `0.0m` · Suspensions: `0.0m` pre-return then baseline · Multi-week injury comeback: `15–30m` → `60–70m` → steady state (`75–85m`) · Minor knock: `40–55m` · Confirmed dropped starter: adjust down (`15–25m` or tactical expectation).
  - Limit overrides to supported GWs (`--set-gw <pid>:<gw>:<minutes>` for single cells; `--set "<pid>:<v1>,<v2>,..."` for multi-week curves).
  - Synthesize final `data/planner/xmins_override.csv`:
    ```bash
    uv run python -m commands.injury_triage \
      --target_gw <gw> --horizon <h> [--base-csv <path>] \
      [--set "<pid>:<v1>,<v2>,..."] [--set-gw "<pid>:<gw>:<minutes>"] \
      --output data/planner/xmins_override.csv
    ```

## 4. Shadow Comparison (Only When Requested)

If user requests shadow mode, append `--shadow` to `transfer_scouting` (shared 18-player baseline + 30-player queue), review the union once, keep outputs in scratch files, and log queue changes, forecast deltas, first-action delta, and elapsed time. Carry only separately confirmed curves into the live plan.
