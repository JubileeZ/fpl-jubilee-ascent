# Goal-rate GLM with blended target, position, threat, and minute bands

## Hypothesis

One pooled Ridge Poisson quasi-GLM can calibrate the current shrunken xG baseline more reliably by learning position-specific threat and duration effects from a 50/50 blend of realized goals and official xG. A component-level replacement should avoid stacking the existing OOP threat and EXT38 duration corrections.

## Frozen specification

- One variant: `goal_rate_blend_l10`; Ridge lambda `10`, matching the frozen Assist GLM. No tuning grid.
- Training response per appearance: `0.5 * goals_scored + 0.5 * expected_goals`. Fractional response; fit Poisson log-link IRLS as quasi-likelihood.
- Offset: `log(minutes / 90) + log(as-of shrunken xG rate per 90 + shrunk finishing offset)`. Reconstruct every historical target-GW baseline from rows strictly before that GW; DEF xG prior K=2400 minutes, other outfield K=360, finishing shrink K=1800 minutes.
- Pooled outfield design: log as-of threat/90; position indicators; threat-by-position interactions; minute-band indicators and position-by-band interactions for 0–30, 31–60, and 61–90 minutes; as-of team xG, opponent xG conceded, and home context as in the Assist GLM. Standardize covariates, leave intercept unpenalized, lambda 10. Goalkeepers use Champion unchanged.
- Prediction: fit only from `fit(history_df)` and use issue-time `features_df`; no file reads, terminal fields, season literals, or holdout access. Model a multiplier over the shrunken xG/finishing prior. Use the expected-minute band supplied for each participation state so the final projection averages across existing start/sub-in state probabilities.
- Component integration: replace only `xp_goals` at `_project_event_components`; update `projected_points`; preserve native penalty isolation (fixed primary-taker 0.15 xG/90) without reading terminal `penalties_order` directly by delegating Goal scaling through `super()._project_event_components` via `row_scaled["attack_multiplier"] = multiplier`, and let the active Bundle310 path rebuild xBPS and bonus from revised components. Keep all non-Goals components, Champion goals-conceded GLM, and current scoring rules.
- Replace the existing OOP-only threat uplift and EXT38 minute-band correction when the GLM is fitted; preserve ordinary position xG shrinkage and finishing prior. Cold-start/no-fit rows fall back to the Champion path.
- Fallbacks and rate bounds must be explicit; fit only with at least 3 prior GWs and 200 valid outfield training rows. Static `FEATURES` manifest must declare every input literal.

## Public seam and acceptance

- Seam: `BaseModel.fit(history_df)` + `BaseModel.predict(features_df, horizon)` with ProjectionContract output; unchanged assist, minutes, goals-conceded, BPS, bonus, and unrelated event components.
- TDD checks: 50/50 response construction; point-in-time feature rows; DEF shrink retained while OOP uplift is removed; duration-band behavior across projected start/sub states; Goal points update total projection; BPS/bonus see revised goal component; goalkeeper/cold-start Champion fallback; penalty baseline remains isolated.
- Review: independent Spec/Math and Standards/Architecture reviews; remediate until both pass or 3 rounds exhausted.
- Qualification: static leakage/manifest audit; current ADR 0074 S-1 `1-GW` paired gate vs configured Champion `glm_def_l10_sup_k8`, K=3, 10/5 guards, prefix parity. One frozen S-2 look only if S-1 qualifies. Active `2026-27` S remains sealed. No Champion/config edits or adoption.

## Prior work and distinction

- Ledger row 45: multi-feature Goals Poisson GLM was inconclusive; old grid already included the 50/50 target, xG/threat, opponent and team xG, home, optional finishing/position. Reuse of the blend alone is not a new mechanism.
- Ledger rows 160–162 and shipped bundle row 163 cover the existing OOP threat correction; EXT38 duration work is recorded in rows 152–154.
- New mechanism: one component head jointly learns position-by-threat and position-by-minute-band corrections against a retained shrunk xG/finishing offset, replacing the two overlapping hand-built corrections and preserving downstream Assist/BPS/bonus behavior.

## Qualification metrics

- **1-GW Common-State Paired Decision Value (`Δ_blend50`).** Sum of candidate-minus-Champion weekly `50/50 Blended` points under identical Champion pre-states; each week `blend50 = 0.5 × Realized + 0.5 × Process`. Direction: Higher ↑. S-1 ideal: `Δ_blend50 ≥ +10.0`.
- **Realized co-check (`Δ_realized`).** Sum of candidate-minus-Champion weekly native realized net points under the same states. Direction: Higher ↑. S-1 ideal: `Δ_realized ≥ 0.0`.
- **HAC superiority probability (`p_sup`).** One-sided Student-t p-value from the paired weekly `Δ_blend50` HAC test for a positive mean. Direction: Lower ↓. S-1 ideal: `p_sup ≤ 0.10`.
- **HAC harm probability (`p_harm`).** Lower-tail one-sided Student-t p-value from the same paired HAC test for a negative mean. Direction: Higher ↑. No-harm benchmark: `p_harm > 0.05`; `p_harm ≤ 0.05` demonstrates regression for the exact tested specification.
- **Non-zero paired weeks.** Count of GWs with non-zero `Δ_blend50`. Direction: Higher ↑. S-1 support ideal: `≥ 6`.
- **Tiered projection guards.** 10 Hard Core guards require `PASS`; 5 Micro-Event Tail guards block only on `FAIL`. Direction: Higher ↑ for Hard Core; no Micro-Event `FAIL`. Ideal: `10/10` Hard Core `PASS`, no Micro-Event `FAIL`.
- **Admitted-prefix parity.** Count of rows matching both solver forecast hash and settled outcome. Direction: Higher ↑. Ideal: all `14/14` rows.

## Evaluation records

- **Prototype review (`#337`, 2026-12-12, complete):** Frozen `goal_rate_blend_l10` source `docs/research/goals-rate-blend-glm/prototypes/goal_rate_blend_glm/prototypes.py` SHA-256 `512d314026bace17639d0a1c1981d88cef47526b0e776c9e9627b22c74b05ae3`. Static leakage/manifest audit (`smoke.py --audit_only`): `AUDIT PASS`. Focused seam checks (`tests/test_goal_rate_blend_glm_prototype.py`): `10/10 PASS`. Ruff lint: clean. Pyright: `0` errors. Independent Round-1 reviews: Reviewer A (Spec & Math Integrity) `VERDICT: PASS`; Reviewer B (Standards & Pipeline Architecture) `VERDICT: PASS`.
- **Historical qualification (`#338`, 2026-12-12, complete):** Fixed `2025-26` `S-1` common-state paired replay against configured Champion `glm_def_l10_sup_k8`; candidate `goal_rate_blend_l10`; protocol SHA-256 `f179dbd76395130f01e353e6027abe83cc7b300883cf0b1364d41196b9472936`; prototype SHA-256 unchanged at `512d314026bace17639d0a1c1981d88cef47526b0e776c9e9627b22c74b05ae3`. `Δ_blend50 = -50.165`, `Δ_realized = -57.0`, `Δ_process = -43.330`, `22` non-zero GWs; `p_sup = 0.995965`, `p_harm = 0.004035` (`t = -2.80025`, `df = 37`, weekly mean `-1.32013`). S-1 gate `reject` (MPES, significance, and realized co-check fail); valid HAC harm result demonstrates regression, so exact mechanism `dead` until `2027-12-12`. Projection guards `15/15 PASS`; admitted-prefix parity `14/14 PASS`. Paired scores `38` rows, no duplicate GW or nulls; weekly scores `38` rows, unique GWs, only 30 blank `chip` cells (no chip assigned); prefix rows `14`, no duplicates or nulls. K=3 not run because S-1 finalist eligibility failed; S-2 unspent (`0` looks). Active `2026-27` remains sealed; Champion and selection config unchanged.
  - **Evidence:** [Run record and hashes](../evidence/s1/run_record.json) · [Paired summary](../evidence/s1/paired_summary.json) · [Paired scores](../evidence/s1/candidate_paired_scores.csv) · [Champion rolling scores](../evidence/s1/champion_rolling_scores.csv) · [Weekly scores](../evidence/s1/common_state_weekly_scores.csv) · [Projection guards](../evidence/s1/projection_guards.csv) · [Prefix parity](../evidence/s1/prefix_parity.csv) · [Projection effects](../evidence/s1/projection_effects.json) · [Candidate Ledger](../../candidate-ledger/candidate_ledger.csv)
