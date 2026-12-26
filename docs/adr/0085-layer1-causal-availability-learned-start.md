# 0085 — Layer 1 Causal Availability Covariates in `learned_start`

**Status**: Accepted (2026-12-27)

**Amends**: [ADR 0073](0073-internal-minutes-baseline-v2-and-causal-availability-history.md) (authorizes strictly causal pre-deadline `Causal Availability History` inside Layer 1 mass-preserving `learned_start`; leaves Layer 2 `SP_Soft_Shield_M1` defaults unchanged).

**Preserves**: [ADR 0069](0069-annual-rolling-validation-and-dual-tier-promotion.md) (`2026-27` sealed), [ADR 0070](0070-weekly-planner-selection-and-champion-adoption.md), [ADR 0074](0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md), [ADR 0076](0076-s2-two-path-non-inferiority-and-forecast-fidelity-gate.md), [ADR 0080](0080-champion-glm-def-l10-sup-k8.md).

---

## Context

- `learned_start` (`models/learned_start_challenger.py`) treats injured/suspended DNPs identically to tactical benchings in `club_frac` (`starts / club_gws`), under-projecting returning starters (`Returning-Starter Cohort` `t=0` `signed_bias = -8.3757`, `missed_starter_pct = 24.962%`, `brier = 0.48662` on `S-1`).
- Phase 1 screen ([availability-masked-minutes-s1.md](../research/availability-masked-minutes-s1/availability-masked-minutes-s1.md)): uncalibrated Layer 2 upward overrides (`m1_avail_le25`) cut `t=0` `Brier` (`0.23410 → 0.22918`) and `points_mse` (`-0.059077`, CI upper `-0.040145`), yet spiked `t=0` false starts (`15.990% → 18.388%`, failing `ADR 0074` Stage 1 guard).
- Phase 2 Step A (`l1_avail_runner.py`): single-feature swap `club_frac → healthy_club_frac` inside mass-preserving Layer 1 `learned_start` (`l1_healthy_frac`) passed **all** `ADR 0074` Stage 1 guards simultaneously (`t0_active_mae 17.0511 → 17.0159`, `t05_active_mae 20.4913 → 20.4770`, `t0_false_start_pct 15.990% → 15.969%`, `t05_false_start_pct 27.100% → 27.061%`, `t0_brier 0.23410 → 0.23368`, `points_mse_delta -0.003778` CI upper `-0.001567`, cohort `t0` MAE `24.2805 → 24.0289`, bias `-8.3757 → -7.7143`, Brier `0.48662 → 0.48205`).
- Distinct from `candidate_ledger.csv` Row 53 (which locked pure-history `learned_start` variants using zero availability data).

---

## Decision

1. Authorize strictly causal, pre-deadline `Causal Availability History` (`Unavailable GW`: `status in {'i','s','u','n'}` or `chance_of_playing_next_round <= 25`, strictly `< target_gw`) as Layer 1 covariate inside mass-preserving `learned_start` (`healthy_club_frac = prior_starts / max(1, prior_available_club_gws)` replacing raw `club_frac`).
2. Require graceful fallback to raw `club_frac` whenever `Causal Availability History` is absent or `prior_available_club_gws == 0`.
3. Preserve `Oracle Participation State` pass-through, `GW1–4` fallback (`target_gw < 5` or `< 500` rows), zero terminal leakage, and `SP_Soft_Shield_M1` Layer 2 defaults.
4. Production serving adoption still requires full `ADR 0074` / `ADR 0076` qualification (`S-1` paired MILP + `15/15` guards + `S-1 K=3`, untuned `S-2` filter + `14/14` guards + `S-2 K=3`) and explicit `ADR 0070` / `ADR 0078` promotion gates.

---

## Consequences

- Opens clean Layer 1 qualification path for `l1_healthy_frac` without loosening Stage 1 false-start guards or conflating tactical benchings with documented injury/suspension absences.
- `S-1`/`S-2` replays testing this lever must pass strictly causal `< target_gw` availability history snapshots (empirical mirror bootstraps for historical seasons; `availability_history.parquet` for live seasons).
- Active `Confirmed Champion` (`glm_def_l10_sup_k8`) remains unchanged pending qualification.
