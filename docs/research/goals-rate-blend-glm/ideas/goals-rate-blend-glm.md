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

## Evaluation records

- **Prototype review (`#337`, 2026-12-12, complete):** Frozen `goal_rate_blend_l10` source `docs/research/goals-rate-blend-glm/prototypes/goal_rate_blend_glm/prototypes.py` SHA-256 `512d314026bace17639d0a1c1981d88cef47526b0e776c9e9627b22c74b05ae3`. Static leakage/manifest audit (`smoke.py --audit_only`): `AUDIT PASS`. Focused seam checks (`tests/test_goal_rate_blend_glm_prototype.py`): `10/10 PASS`. Ruff lint: clean. Pyright: `0` errors. Independent Round-1 reviews: Reviewer A (Spec & Math Integrity) `VERDICT: PASS`; Reviewer B (Standards & Pipeline Architecture) `VERDICT: PASS`.
- **Historical qualification (`#338`, pending):** No historical `S-1` or `S-2` evaluation run yet; active `2026-27` sealed. Never infer a scientific pass from legacy smoke diagnostics.
