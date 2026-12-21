# Strategic Arm Horizon Penalty Scaling and Emergency Free Transfer Value Schedule

Transfer Plan Scenarios refine the **Strategic** arm (ADR 0061) by scaling one-off friction penalties across variable planning horizons ($1 \le H \le 10$) and introducing a diminishing marginal Free Transfer Value schedule to maintain emergency flexibility against sudden squad injuries.

1. **Horizon Scaling for One-Off Penalties**:
   - In deterministic MILP formulations, player projected point differences accrue across all remaining gameweeks in the planning horizon, whereas one-off penalties (hit friction $\lambda_{\text{hit}} = 1.8\text{ pts}$ and goalkeeper transfer friction $\lambda_{\text{gk}} = 1.5\text{ pts}$) are deducted only once in the transfer gameweek.
   - At long horizons ($H=10$), an unscaled hit penalty requires only $\sim 0.33\text{ xP/GW}$ incremental return over 10 weeks to justify a $-4$ hit, rendering hit friction ineffective against distant noisy projections.
   - We scale one-off strategic penalties by the cumulative discounted horizon ratio relative to the research baseline horizon $H_0 = 5$:
     $$\text{scale}(H) = \frac{\sum_{k=0}^{H-1} \delta^k}{\sum_{k=0}^{4} \delta^k} \quad (\text{with } \delta = \text{decay\_base} = 0.85)$$
     $$\lambda_{\text{hit}}(H) = 1.8 \times \text{scale}(H), \quad \lambda_{\text{gk}}(H) = 1.5 \times \text{scale}(H)$$
   - Yields $\text{scale}(1) \approx 0.27$, $\text{scale}(5) = 1.00$, $\text{scale}(6) \approx 1.12$, and $\text{scale}(10) \approx 1.44$.
   - Weekly per-round variance constraints (Starter xMins floor, First-Bench cover, Defensive stack cap) remain unscaled because their slack penalties scale naturally with weekly objective sums.

2. **Emergency Free Transfer Value Schedule & Post-Transfer Bank Valuation (Amended `#231`, 2026-11-24; Amended `H=10` Hoarding Fix, 2026-12-06)**:
   - Strategic arm replaces flat linear credit ($1.5\text{ pts}$ per FT held) with unscaled diminishing horizon-invariant schedule (`m3c_zero_v24_u4` adopted 2026-12-06, superseding `#231` Option B2):
     $$\text{ft\_value\_list} = \{ \text{"2"}: 2.4, \; \text{"3"}: 1.44, \; \text{"4"}: 0.72, \; \text{"5"}: 0.24 \} \quad (\text{constant across all } 1 \le H \le 10)$$
   - Setting `spare_ft_hold_weight = 0.0`, `DEFAULT_STRATEGIC_FT_USE_PENALTY = 0.4`, and `DEFAULT_STRATEGIC_FT_OVERFLOW_PENALTY = 0.4` ($\text{ratio } 1.0 : 0.6 : 0.3 : 0.1$) eliminates `#231` Option B2's $H=10$ hold-compounding distortion (`perm` $4.84 > 4.0$ hit cost and $4$ terminal `GW24` cap-overflows) with strictly horizon-invariant hurdles across $1 \le H \le 10$ (permanent $2 \to 1\text{ FT}$ hurdle $2.80$, $\text{delay}_1 = 0.42\text{ xP}$), gains $+2.08\text{ EGS}$ mean across 4 `GW15–24` $H=10$ boards (`0` wasted FTs), and gains $+169$ net pts combined on $H=6$ `bundle_292_minutes_goals` (`2,178` `S-1` / `2,320` `S-2` vs `2,136` / `2,193` Option B2).
   - Evaluated on post-transfer carried bank (`fts[w + 1]` clamped to $[1, 5]$ across `ft_gws = [*gws, last_gw + 1]`) vs pre-transfer bank (`fts[w]`), eliminating final-week ($w = H$) hoard-and-dump double-counting and $H=1$ roll blind spots.
   - 5-FT cap-overflow transitions (`ft_above_ub[w]` / `max(previous - n, 0) + 1 > 5`) incur `ft_overflow_penalty = 0.4` (matching `ft_use_penalty = 0.4`) and waive any opt-in `gw_ft_hold` (`0.0`) on Wildcard/Free Hit weeks (`not free`) and overflow weeks; live `solver/solver.py` restores pre-transfer `ft_base` on `next_gw` for both `WC` and `FH`.
   - Bank states 4 and 5 diminish sharply to prevent passive rollover near 5-FT cap.
   - `unconstrained` and `no_hit` arms retain `ft_use_penalty = 0.2`, cleared `ft_value_list`, cleared `spare_ft_hold_weight`, and cleared `ft_overflow_penalty`.

3. **Unconstrained and No Hit Arm Isolation**:
   - `unconstrained` and `no_hit` arms remain unaltered, preserving pure-points and strict zero-hit baselines.

4. **Strategic Audit**:
   - `meta["strategic_audit"]` reports `horizon_scale`, effective hit hurdle ($4.0 + \lambda_{\text{hit}}(H)$), and the active `ft_schedule`.

## Shared Free Transfer policy G (2026-12-15, #329)

Operator decision supersedes earlier FT defaults above and FT policy freeze in [ADR 0081](0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md).
All three arms, CLI, dashboard, rolling replays, qualification and promotion use [policy G](../../solver/ft_policy.py) (`S_new_default_u00`).
Keep arm-specific hit limits, risk settings, native season caps and planning horizons.

- `terminal_v2` credits bank once at horizon end, discounted by `decay_base ** H`. Zero bank value after GW38.
- Marginal values for transfers 2–5: 1.60, 0.70, 0.20, 0.00. Cumulative for banks 1–5: 0, 1.60, 2.30, 2.50, 2.50.
- Zero use penalty and weekly holding bonus. Discounted overflow penalty 0.50 before GW38. Waive overflow on Wildcard/Free Hit.
- New replay solver identity for policy G. Compare candidates and Champion under same identity. Preserve prior evidence with originating revision. Explicit `legacy_diff` for historical comparisons.
- Rationale: shared valuation, [short-horizon comparison](../research/ft-policy-validation/phase3-sensitivity-grid.md). [Season replays](../research/ft-policy-validation/phase4b-arm-followup.md) vs LEGACY_S0: Strategic inconclusive, Unconstrained and No Hit failed adoption criteria. Operator accepted trade-off.

### Neutral objective defaults (2026-12-17)

Shared live and native replay defaults set the FT overflow penalty, weekly bank reward, and direct FT-use fee to zero. Opposing-player penalties are off by default. Live Strategic arms can opt into these terms. Goalkeeper transfer friction stays zero in Strategic arms, including when older settings supply a value. The five-FT cap, terminal FT valuation, squad budget, and paid hits still apply. Explicit historical FT presets retain their recorded coefficients. Replay runs under the new defaults have a new evaluation identity.

### H=10 Terminal FT & Opt-In GK Friction Calibration (2026-12-21, #395/#396)

- Keep defaults `terminal_ft_discount_mode="horizon"` (`decay_base ** H`) and `gk_transfer_friction=0.0` (amends forced-zero clamp above).
- Evidence (`2025-26` + `2024-25`, 36 `H=10` trajectories, [workstream1_sweep_summary.csv](../research/ft-policy-validation/workstream1_sweep_summary.csv)): `horizon_gk0p0` ranked `#1` (`2302.17` mean net; `13813.0` sum); `cap_5_gk0p0` (`2280.67`, `-21.50` vs `horizon_gk0p0`) and `undiscounted_gk0p0` (`2277.33`, `-24.83` vs `horizon_gk0p0`) trailed; pooled across `gk` settings, `cap_5` and `undiscounted` trailed `horizon` by `-17.08`/`-14.17` pts/traj.
- Strategic arms now allow **unscaled** opt-in `gk_transfer_friction` (`1.5`, waived on WC/FH and when max owned GK `xMins < 65.0`): pooled across all 3 discount modes (18 pairs), non-chip GK transfers fell `59%` (`49 -> 20`, mean delta `-7.61` pts/traj from `sum_net_pts`); under `horizon` alone (6 pairs), non-chip GK transfers fell `60%` (`15 -> 6`), `min_gw_score` rose `17.0 -> 25.0`, and mean net fell `-17.67` pts/traj (`2302.167 -> 2284.5`). Unconstrained and No Hit stay `0.0`.
- Frozen promotion replay (`backtesting/native_transfer_solver.py`, `get_strategic_replay_options()`) and replay solver identity remain unchanged under defaults.

**Status:** Accepted. Policy G adopted `2026-12-15` (`#329`). Prior amendments `2026-11-24` (`#231`), `2026-12-06` (`m3c_zero_v24_u4`), `2026-12-13` ([ADR 0081](0081-strategic-arm-f3-outfield-cover-gk-risk-and-chip-waivers.md)), `2026-12-21` (`#395`/`#396`). Amends ADR 0061.

**Considered:**
- *Non-linear injury risk penalty*: Scale FT value dynamically with squad doubtful count. Deferred: requires coupling solver state with dynamic injury news priors; static diminishing schedule provides clean linear MILP formulation.
- *Unscaled FT schedule*: Keep flat $1.5\text{ pts}$. Rejected: linear valuation undervalues the crucial 2nd FT emergency buffer and encourages burning transfers for marginal long-horizon gains.

**Consequences:**
- Strategic arm plans at $H=6$ and $H=10$ preserve a 2 FT buffer when long-horizon marginal gains do not exceed emergency option value.
- High-horizon solves resist low-confidence transfer churn in distant gameweeks.
