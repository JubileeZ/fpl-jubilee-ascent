# Deterministic Minutes Compiler contract and Layer 2/3a boundary

**Status** — Implemented, 2026-12-16 ([Issue #356](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/356), [Issue #357](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/357)). Implemented in `features/minutes_compiler.py`, `features/builder.py`, `features/injury_triage.py`, `commands/injury_triage.py`, and `tests/test_minutes_compiler.py`.

## Context

[Dated Shield backtest](../research/internal-minutes-baseline/continuity.md) kept Layer 2 `SP_Soft_Shield_M1` unchanged. [ADR 0082](0082-planner-availability-evidence.md) requires per-fixture evidence resolution, protected exclusions after all overrides, and fixture-specific overrides for asymmetric Double Gameweeks.

## Fixture representation and ramp clock

- Emit fixture-grained overrides keyed by `(player_id, gameweek_id, fixture_id)` consumed directly by `features/builder.py` (`attach_external_xmins`).
- Blank Gameweeks emit zero fixture rows. Double Gameweeks with unequal per-fixture minutes stay fixture-grained; block conversion to shared Gameweek totals. Any Gameweek-level CSV is strictly a derived summary or symmetric-only external input.
- Advance recovery ramp steps per playable Club Fixture (skipping Blank Gameweeks; advancing across each playable fixture in a Double Gameweek).

## Compilation formulas

- Baseline `B`: external `--base-csv` per-fixture minutes when supplied and `> 0`, else Layer 1 native Champion per-fixture minutes.
- Tenured steady-state target (`has_tenure = True`): `S = min(89.0, fit_mins * healthy_start_rate)`.
- **Exclusions (`0.0m`):** `ruled_out_until` (before return boundary), `ruled_out_unknown`, `training_not_ready`, and any fixture with surviving `absence_reason` (`suspension`, `ineligible`, unlifted `hard_dnp`). `tactical_rest` sets `0.0m` on named fixture only and triggers no injury ramp.
- **Return boundary (`ruled_out_until`):** Use `latest` for `interval`, single date for `exact`/`estimate`; unresolved `event` or `unknown` stays conservative (no jump to full minutes).
- **Recovery ramp (per playable fixture after return):**
  - Tenured (`has_tenure = True`, `selection != unresolved`): fixture 1 = `min(20.0, S)`, fixture 2 = `min(65.0, S)`, fixture 3+ = `min(89.0, max(S, B))`.
  - Non-tenured (`has_tenure = False`) or disputed selection (`selection == unresolved`): fixture 1 = `min(20.0, B)`, fixture 2 = `min(65.0, B)`, fixture 3+ = `B` (zero fringe spikes; blocks restoration of disputed starters).
  - Direct `comeback_managed` (no prior in-horizon exclusion): `min(65.0, S)` tenured / `min(65.0, B)` non-tenured on that fixture, then steady state on next playable fixture.
  - Direct `comeback_ready`: steady state immediately (`min(89.0, max(S, B))` tenured / `B` non-tenured).
- **Doubts and provisional absence** (reusing S-1 calibrated `soft_doubtful_multiplier(chance, step, position_id)` in `features/internal_xmins.py` for `step <= 5`, inheriting `B` past `step = 5`):
  - `minor_doubt_25` / `minor_doubt_50` / `minor_doubt_75`: `soft_doubtful_multiplier(25 / 50 / 75, step, pos) * B`.
  - `doubt_unspecified`: `soft_doubtful_multiplier(50, step, pos) * B` on scoped fixture(s).
  - `absence_expected`: `soft_doubtful_multiplier(25, step=0, pos) * B` (near-zero without hard-DNP lock or automatic injury ramp).
- **Selection modifiers** (applied after availability when availability != `0.0m`; confirmed exclusions always win):
  - `starter_confirmed`: outfield `min(89.0, max(fit_mins, B))` (capped at `65.0m` if paired with `comeback_managed`); GKP `89.0m` on named fixture.
  - `starter_plausible`: outfield `min(89.0, max(S, B))` if tenured else `B`; GKP `70.0m`.
  - `rotation_risk`: `0.65 * avail_mins` on scoped fixture(s).
  - `bench_confirmed`: `15.0m` outfield / `1.0m` GKP on named fixture only.
  - `tactical_dropped`: `min(15.0, B)` outfield / `1.0m` GKP across horizon (reassessed each Gameweek per [ADR 0082](0082-planner-availability-evidence.md)).
  - `unresolved`: no upward lift above `B`.
  - `unchanged`: no modifier.

## Layer 2 vs Layer 3a boundary and precedence

- Keep Layer 2 `SP_Soft_Shield_M1` (`features/internal_xmins.py`) unchanged for `commands.export_dashboard` ([ADR 0072](0072-dashboard-minutes-cascade-and-split-backtesting.md)) and historical backtests. Without valid receipt, report fallback to existing Layer 2 + Layer 1.
- Per-fixture precedence with valid receipt:
  1. **Tier 0 (Protected exclusions):** Surviving binding exclusions locked to `0.0m` after all inputs, including `--base-csv`.
  2. **Tier 1 (Receipt-compiled Layer 3a):** Compiled `(availability, selection)` trajectories; [ADR 0082](0082-planner-availability-evidence.md) `hard_dnp_exception` explicitly lifts Layer 2's immediate `0.0m` guard for that named fixture.
  3. **Tier 2 (Layer 3a dated-injury continuity normalization):** Remaining `no_change` or unreviewed pool players with FPL dated injury (`status='i'` + parsed return date) receive the fringe cap (`has_tenure=False`) and tenured monotonic floor (`has_tenure=True`) in compiled planner output only.
  4. **Tier 3 (Layer 2/1 fallback):** `unresolved` concerns (preserving restrictions, withholding lifts) and all other unreviewed players fall through to `--base-csv` (winning steady state when `> 0`) or `SP_Soft_Shield_M1`, then Layer 1 native Champion.

## Legacy CLI flags

- Hard-reject `--set` and `--set-gw` when `--evidence-file` is provided.
- Without `--evidence-file`, keep `--set` / `--set-gw` as deprecated manual fallback guarded against lifting protected `0.0m` exclusions and rejecting asymmetric Double Gameweeks where one fixture is excluded/protected.
- Revamped `/transfer-planner` skill ([Issue #358](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/358)) uses `--evidence-file` exclusively.

## Post-compile assertions

1. **Bounds and BGWs:** Every fixture value is finite in `[0.0, 90.0]`; Blank Gameweeks emit zero fixture rows.
2. **Surviving exclusions:** Every surviving binding exclusion equals `0.0m` after all inputs, including `--base-csv`.
3. **Asymmetric DGW integrity:** Unequal per-fixture Double Gameweek minutes stay fixture-grained; shared Gameweek-total conversion blocked.
4. **Zero non-tenured spikes:** `has_tenure=False` dated-injury/recovery fixtures never exceed `B`.
5. **Post-return monotonicity:** `has_tenure=True` recovery/dated-injury trajectories are monotonically non-decreasing across playable fixtures (absent later exclusion, `bench_confirmed`, `rotation_risk`, or `tactical_dropped`).
6. **Disputed-selection guard:** `selection == unresolved` never exceeds `B`.
7. **Determinism:** Identical frozen inputs and receipt yield bit-for-bit identical output and SHA-256 digest.

## Rollout verification

- [Compiler implementation](https://github.com/JubileeZ/fpl-jubilee-ascent/pull/364) and [bounded receipt-driven workflow](https://github.com/JubileeZ/fpl-jubilee-ascent/pull/365) merged. Dashboard isolation preserved.
- [Dated Shield diagnostics](../research/internal-minutes-baseline/continuity.md) rejected all three Layer 2 variants at S-1 qualification. Retain `SP_Soft_Shield_M1` defaults and existing unknown-return/doubtful curves. S-2 filter look unspent. Separate calibration outside dated-injury rollout.
- [Open-deadline consistency dry run](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/359#issuecomment-7770753520) passed on 2026-27 GW16–25. Two model/effort combinations shared frozen inputs and reviewed 47 players independently. Both produced zero non-tenured spikes and zero post-return drops. Same-receipt replays matched byte for byte. All 2,247 fixture rows with matching full-trajectory receipt states matched. All 44 changed rows traced to receipt-state differences.
- Both Strategic solves certified 0.0% gap. Post-solve reviews passed without receipt revision or rerun. Fresh public FPL data and cached GW15 squad/state. No 2026-27 parameter tuning. Run receipts and fixture audit local/gitignored.
- [Transfer Planner Minutes Continuity & Deterministic Override Revamp](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/353) tracks decisions and acceptance evidence.
