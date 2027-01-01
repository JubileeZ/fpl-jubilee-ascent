# Research Topic Directory & Standards

**Mandatory rules before any model/evaluation work:** [Evaluation Canon](EVAL-CANON.md) · [Candidate Ledger](candidate-ledger/candidate-ledger.md) ([CSV](candidate-ledger/candidate_ledger.csv)).

## Active Topics (`docs/research/`)

- **Mid-Season Champion Upgrade Screen (`0/14` cleared `S-1` Dev Gate; `bundle_saves_ast86` `open` Bundle Pool `+5.335`; `arm2_cal_rate` & `arm1_bonus_adr86` `dead` until `2027-12-31`; `0` `S-2` looks, Map `#476`, 2026-12-31):** [Note](midseason-champion-bundle-s1/midseason-champion-bundle-s1.md) · [Standalone CSV](midseason-champion-bundle-s1/standalone_s1_summary.csv) `sum_delta_blend50` · [Bundle CSV](midseason-champion-bundle-s1/bundle_s1_summary.csv) `loo_min_margin` · [Batch JSON](midseason-champion-bundle-s1/registered_batch.json) · [Gates 1–6](midseason-champion-bundle-s1/gates_1_5_summary.json)

- **Live Strategic Start-Risk Calibration (`adopted`: `starter_dnp_penalty=2.0`, `456/456 OPTIMAL`, `+46` vs F3 `4,505`: `+36` `S-1`, `+10` `S-2`, `min_gw_score 25->32`, `zero_min_starters 35->25`, `ADR 0081` amendment, `#482`–`#484`, 2027-01-01):** [Note](strategic-start-risk-calibration/strategic-start-risk-calibration.md) · [Summary CSV](strategic-start-risk-calibration/start_risk_grid_summary.csv) `total_net_points` / `delta_vs_f3` · [Weekly CSV](strategic-start-risk-calibration/start_risk_grid_weekly.csv) · [Parity CSV](strategic-start-risk-calibration/pruning_parity.csv)

- **Availability-Masked Minutes & Post-Return Recovery Screen (Closed `inconclusive`; Phases 1–4 complete; `l1_healthy_frac` `-12.225` `reject`, full-row `l1_unavail_lags_fullrow` `-1.315` frozen / `+1.960` `F3 dnp=0` / `-6.445` `F3 dnp=2.0`, `15/15` guards `PASS`; 0 `S-2` looks, `ADR 0085`, `#485`, 2027-01-01):** [Note](availability-masked-minutes-s1/availability-masked-minutes-s1.md) · [Phase 4 Paired](availability-masked-minutes-s1/l1_fullrow_paired_comparison.csv) `paired_delta_blend50` · [Phase 4 Stage 1](availability-masked-minutes-s1/l1_fullrow_stage1_summary.csv) · [S-1 Paired](availability-masked-minutes-s1/s1_paired_summary.json) `paired_delta_blend50` · [15 Guards](availability-masked-minutes-s1/s1_projection_guards.csv) · [L1 Stage 1](availability-masked-minutes-s1/l1_avail_stage1_summary.csv) · [Phase 1 Stage 1](availability-masked-minutes-s1/s1_stage1_summary.csv) · [Gates 1–5](availability-masked-minutes-s1/gates_1_5_summary.json)

- **`xG -> FPL Assists` Spillover (Stage A `Do Not Advance`; `inconclusive`; `0` `S-2` looks, 2026-12-25):** [Note](xg-assist-spillover/xg-assist-spillover.md) · [Summary CSV](xg-assist-spillover/s1_stage_a_projection_summary.csv) `points_mse_delta` · `assists_points_mse_delta` · `xi_blend50_delta` · [Guards CSV](xg-assist-spillover/s1_stage_a_guards.csv) · [Pos CSV](xg-assist-spillover/s1_stage_a_pos_breakdown.csv) · [Lead CSV](xg-assist-spillover/s1_stage_a_lead_breakdown.csv)

- **Transfer Planner V2 minutes (2026-12-23, shadow)** — [Research plan](transfer-planner-v2/transfer-planner-v2.md) · [Discovery replay](transfer-planner-v2/discovery-replay.md) · [Shadow discovery map](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/411)

- **Goalkeeper Rare-Event & Save-Rate Shrinkage (`A2` `open` Bundle Pool; `A1` `inconclusive`; `0` `S-2` looks, `#397–#399`, 2026-12-21):** [Note](gk-rare-event-save-shrinkage/gk-rare-event-save-shrinkage.md) · [Summary CSV](gk-rare-event-save-shrinkage/s1_standalone_summary.csv) `sum_delta_blend50` · `points_mse_delta` · [Decision Diffs](gk-rare-event-save-shrinkage/s1_decision_diffs.csv)
- **Broad Pool Shield dated injury continuity (2026-12-16)** — [Diagnostic](internal-minutes-baseline/continuity.md) · [Stage 1](internal-minutes-baseline/continuity_stage1.csv) · [Paired decisions](internal-minutes-baseline/continuity_paired.csv)

- **FT Policy Validation — Phases 1–4B (`decision — policy G adopted across all arms and replay, ADR 0065`, `#329`/`#330`/`#332`/`#331`/`#333`, 2026-12-15):** [Phase 1](ft-policy-validation/phase1-objective-audit.md) · [Phase 2](ft-policy-validation/phase2-counterfactual-diagnostic.md) · [Phase 3](ft-policy-validation/phase3-sensitivity-grid.md) · [Phase 4](ft-policy-validation/phase4-rolling-backtest.md) · [Phase 4B Follow-Up](ft-policy-validation/phase4b-arm-followup.md) · [Verdicts CSV](ft-policy-validation/phase4_verdict_summary.csv) · [4B Verdicts CSV](ft-policy-validation/phase4b_followup_verdict_summary.csv) `verdict` · `mean_delta_pm_net` · [Episodes CSV](ft-policy-validation/phase4_episodes.csv) `C_wait_plus_G_burst`
- **Strategic Constraints Calibration & `#345` Outfield Cover (`adopted`: `F3_F2_plus_gk_risk`, ADR 0081, `#345`, 2026-12-13):** [Note](strategic-constraints-calibration/strategic-constraints-calibration.md) · [Stage 2 Finalists](strategic-constraints-calibration/stage2_rolling_finalists.csv) `total_net_points` · `delta_vs_b0`
- **Schedule-Adjusted GLMs & Support-Weighted Defence (`shipped`: `glm_def_l10_sup_k8`, ADR 0080 / PR `#326`, 2026-12-07):** [Note](schedule-glm-s1-2025-26/schedule-glm-s1-2025-26.md) · [Follow-Up Summary](schedule-glm-s1-2025-26/glm_def_sup_summary.csv) `sum_delta_blend50`
- **Blended Goal-rate GLM (`S-1` regression, `dead` until 2027-12-12, Champion unchanged, `#336`, 2026-12-12):** [Dossier](goals-rate-blend-glm/ideas/goals-rate-blend-glm.md)
- **Schedule-Strength Bias Diagnostic (`Advance`, 2026-12-07):** [Note](schedule-strength-bias-2025-26/schedule-strength-bias-2025-26.md) · [Summary](schedule-strength-bias-2025-26/sos_summary.json)
- **Layer 1 Challenger Search (`#310`/`#313`/`#314`, `historically_qualified`: `bundle_310_all3`, 2026-12-06):** [Standalone Note](layer1-champion-afk-310/standalone-results.md) · [Bundle & Qualification](layer1-champion-afk-310/bundle-and-qualification.md)
- **Future-Start + Goals (`#292`/`#294`/`#296`/`#299`, `historically_qualified`: `bundle_292_minutes_goals`, 2026-12-05):** [Comparison](non-minutes-legacy-retest/development-bundle-comparison.md) · [Follow-up](non-minutes-legacy-retest/minutes-goals-development-followup.md) · [Historical Filter](non-minutes-legacy-retest/minutes-goals-historical-filter.md)
- **EXT-23 / EXT-33 Defence Hazard Retest (2026-12-04):** [Note](defence-hazard-retest/defence-hazard-retest.md) · [S-1 Results](defence-hazard-retest/s1_results.csv)
- **E2 Pure-History Minutes Complementary Bundle (`#287`, `inconclusive`, 2026-12-04):** [Note](candidate-ideation/e1-minutes-complementary-bundle.md) · [LOO Ablation](candidate-ideation/prototypes/e1_minutes_bundle/s1/loo_ablation.csv)
- **`#283` Causal S-1 Scoring-Rate Diagnostic (`Do Not Advance`, 2026-12-04):** [Note](champion-component-gap/scoring-rate-screens-283.md) · [Summary](champion-component-gap/s1_283_summary.json)
- **E1 Layer 1 Pure-History Minutes Screen & Layer 2 Re-Eval (`#271`, `ADR 0074`, 2026-12-03):** [Layer 1 Note](candidate-ideation/e1-layer1-minutes-screen.md) · [Layer 2 Verdict](internal-minutes-baseline/e1_layer2_verification.verdict.json)
- **S-1 Evaluation Variance Decomposition & Solver Decoupling (`#264`/`#267`/`#268`, `ADR 0074`, 2026-12-02):** [Note](eval-variance-decomposition/eval-variance-decomposition.md) · [I1 Baselines](eval-variance-decomposition/i1_decoupled_baselines.csv)
- **Internal Minutes Baseline & Soft Empirical Shield (`SP_Soft_Shield_M1`, `ADR 0073`, 2026-11-29):** [Note](internal-minutes-baseline/internal-minutes-baseline.md) · [Track C GKP](candidate-ideation/m1-gkp-solo-qualification.md)
- **Outfield & Goalkeeper Return Minutes Overrides (2026-11-26):** [Outfield](outfield-return-minutes/outfield-return-minutes.md) · [Goalkeeper](first-choice-minutes-override/first-choice-minutes-override.md)
- **Strategic Free Transfer Valuation Calibration (`#227`–`#231` Adopted, 2026-11-24):** [Note](strategic-ft-calibration/strategic-ft-calibration.md) · [Stage 2 Finalists](strategic-ft-calibration/stage2_certified_finalists.csv)
- **Learned Score from Component Forecasts (`#205`):** [Note](candidate-ideation/component-score-head.md)
- **Sparse Champion Confirmation & Early-Harm Certification (`#211`, 2026-11-22):** [Note](sparse-confirmation-certification/sparse-confirmation-certification.md) · [Result JSON](sparse-confirmation-certification/certification_result.json)
- **Backtesting & Promotion Foundation (`ADR 0066`, 2026-10-29 / 2026-11-12):** [Q1–Q28 Note](backtesting-promotion-foundation/backtesting-promotion-foundation.md) · [Coverage](backtesting-promotion-foundation/development_coverage_report.md) · [Input Contract](backtesting-promotion-foundation/input-evidence-contract.md) · [Source Pilot](backtesting-promotion-foundation/readiness-source-pilot.md) · [Smoke Preflight](backtesting-promotion-foundation/smoke_gate_preflight.md)
- **Candidate Ideation & Exploration Queue (ongoing):** [Note](candidate-ideation/candidate-ideation.md) · [Idea Queue](candidate-ideation/idea_queue.csv) · [Smoke](candidate-ideation/smoke_results.csv)
- **Promotion Gate & Rigor Overhaul (`ADR 0064`, 2026-10-24):** [Note](backtest-gate-reform/backtest-gate-reform.md) · [Summary](backtest-gate-reform/historical_candidate_re_evaluation_summary.csv)
- **Adaptive Causal ML Challenger (2026-10-21):** [Note](ml-adaptive-champion/ml-adaptive-champion.md) · [Gate](ml-adaptive-champion/candidate_gate.csv)
- **Decoupled Projection Architecture (`#159`, 2026-10-14):** [Proposal](decoupled-projection-architecture/decoupled_minutes_event_proposal.md)
- **Champion Component Gap & Signed Bias:** [D2 Report](champion-component-gap/d2-component-gap.md) · [Legacy Gap](champion-component-gap/champion-component-gap.md) · [Signed Bias](champion-signed-bias-2025-26/champion-signed-bias-2025-26.md)
- **First-Half DEF Rotation & Walk-Forward:** [DEF Rotation](def-fdr-rotation-gw1-19/def-fdr-rotation-gw1-19.md) · [TP Walk-Forward](tp-walkforward-gw1-19-2025-26/tp-walkforward-gw1-19-2025-26.md)

## Closed & Archived (`docs/archive/`)

- **Early GW ML Exploration (`bounded_causal_challenger`, dead until 2027-10-23):** [Note](../archive/early-gw-ml-exploration/early-gw-ml-exploration.md)
- **Apex Predator Challenger (dead until 2027-10-21):** [Note](../archive/apex-predator-challenger/apex-predator-challenger.md)
- **ML Component Champion Blueprint (dead until 2027-10-21):** [Blueprint](../archive/ml-component-champion-blueprint/ml-component-champion-blueprint.md)
- **MILP Solver Variance Constraints (`ADR 0061`, 2026-10-19):** [Note](../archive/milp-variance-constraints/milp-variance-constraints.md)
- **Multi-Component Progression Ladder (dead until 2027-10-13):** [Note](../archive/multi-component-ladder/multi-component-ladder.md)
- **DDP & Autosub Formulation (2026-10-02):** [Note](../archive/ddp-autosub-formulation/ddp-autosub-formulation.md)
- **Player Projection Calibration (dead until 2027-10-01):** [Note](../archive/player-projection-calibration/player-projection-calibration.md)
- **Formation Eval Retest (`def_xg_shrink_challenger`, `ADR 0055`, 2026-10-01):** [Note](../archive/formation-eval-retest/formation-eval-retest.md)
- **Club Starting Mass Redistribution (dead until 2027-10-01):** [Note](../archive/club-starting-mass-redistribution/club-starting-mass-redistribution.md)
- **Component Model Ideas (29 ideas complete, `ADR 0051`, 2026-09-28):** [Note](../archive/component-model-ideas/component-model-ideas.md)
- **Asymmetric Finishing Challenger (dead until 2027-09-28):** [Note](../archive/asymmetric-finishing-challenger/asymmetric-finishing-challenger.md)
- **Dual-Lane Candidate Search (`learned_start_challenger`, `ADR 0050`, 2026-09-28):** [Note](../archive/dual-lane-candidate-search/dual-lane-candidate-search.md)
- **Multi-Feature Event Rate (`ADR 0048`, 2026-09-28):** [Note](../archive/multi-feature-event-rate/multi-feature-event-rate.md)
- **Face-Value Challenger (`ADR 0045`, 2026-09-28):** [Note](../archive/face-value-challenger/face-value-challenger.md)
- **Cross-GW Dispersion & Fixture Swing:** [Dispersion](../archive/xp-cross-gw-dispersion/xp-cross-gw-dispersion.md) · [Downside Scale](../archive/fixture-downside-scale/fixture-downside-scale.md) · [Hold vs Chase](../archive/hold-vs-chase-2025-26/hold-vs-chase-2025-26.md) · [Matchup Share](../archive/matchup-share-addon-2025-26/matchup-share-addon-2025-26.md) · [Fixture-Swing Dead](../archive/fixture-swing-candidates/fixture-swing-candidates.md) · [Prior Fixture Scales](../archive/dual-vector-fdr-regime-2025-26/dual-vector-fdr-regime-2025-26.md)
- **Arrivals, Set-Pieces, GKP Rotation, Chip Synthesis & Spec:** [PL Arrivals](../archive/epl-arrival-xg-xa-adjustment/epl-arrival-xg-xa-adjustment.md) · [Set-Piece vs Defcon](../archive/set-piece-taker-vs-defcon/set-piece-taker-vs-defcon.md) · [GKP Pairs](../archive/gkp-fdr-rotation-gw1-19/gkp-fdr-rotation-gw1-19.md) · [Chip Synthesis](../archive/fpl-first-half-chip-strategy/fpl-first-half-chip-strategy.md) · [Wayfinder Spec](../archive/wayfinder-transfer-plan-spec/)

## Research Conventions & Standards

- **Colocate:** note, runners, and companion CSV/HTML live in `docs/research/<topic-slug>/`. No `data/research/`, no research companions in `data/archive/`.
- **Live root:** `docs/research/` holds `EVAL-CANON.md`, `INDEX.md`, `template/`, and active topic folders only.
- **Archive:** move whole topic folder to `docs/archive/<topic-slug>/`; update `## Closed & Archived` above and `candidate_ledger.csv`. Never archive `candidate-ledger/` or CLI-written `champion-signed-bias-2025-26/`.
- **Note structure:** start from `docs/research/template/research-note.md` (`Updated`, `Data stamp`, `Season`, `Purpose`, `Sources`, `Agent Prompt`, `Method`, `Findings`, `Decision`, `Risks and unknowns`, `### Metric Definitions & Direction`). Keep figures as references to companion CSV cells (`path` + `column`), not hardcoded snapshots.

## Master Metric Reference

| Domain / Area | Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|---|
| **Rotation** | **Total Modified FDR** | `total_mod_fdr` | $\sum_{g=1}^{19} \min(\text{Mod FDR}_A(g), \text{Mod FDR}_B(g))$ | Lower $\downarrow$ | $\le 44.00$ | Cumulative rotated fixture difficulty GW1–19 |
| **Rotation** | **Average Modified FDR** | `avg_mod_fdr` | $\text{total\_mod\_fdr} / 19$ | Lower $\downarrow$ | $\le 2.30$ / GW | Mean started GKP difficulty (unrotated $\approx 3.00$) |
| **Rotation** | **Total Base FDR** | `total_base_fdr` | $\sum_{g=1}^{19} \min(\text{Base FDR}_A(g), \text{Base FDR}_B(g))$ | Lower $\downarrow$ | $\le 46.00$ | Unmodified FPL FDR sum under best-fixture rotation |
| **Rotation** | **Defensive Composite Score** | `DCS` | $0.60 \times S_{\text{Score}} + 0.40 \times S_{\text{Risk}}$ | Higher $\uparrow$ | $\ge 80.0 / 100$ | Live ranking metric for a Defensive Rotation Set |
| **Rotation** | **Fixture Overlap Index** | `FOI` | $\frac{1}{T}\sum (1 - p_{\text{cs1}})(1 - p_{\text{cs2}})$ | Lower $\downarrow$ | $< 0.50$ | Joint clean-sheet failure probability across paired GKPs |
| **Rotation** | **FDR Schedule Correlation** | $r$ / `avg_corr` | Pearson correlation of club FDR sequences | Lower $\downarrow$ | $r \le -0.10$ | Fixture anti-alignment across paired clubs |
| **Rotation** | **Zero-Difficult Gameweeks** | `Zero-Diff %` | % of GWs where started assets face FDR $\le 3$ | Higher $\uparrow$ | $100.0\%$ | Avoids FDR $\ge 4$ opponents |
| **Rotation** | **Easy-week coverage** | `pct_gw_mod_le_2_25` | $100 \times n(\min(\text{Mod FDR}_A,\text{Mod FDR}_B) \le 2.25) / 19$ | Higher $\uparrow$ | $100\%$ | Share of GW1–19 facing official FDR 1–2 |
| **Rotation** | **Rotated / Effective FDR** | `Rot FDR` | Mean FDR across started slots | Lower $\downarrow$ | $\le 2.40$ | Unrotated baseline $\approx 3.00$ |
| **Rotation** | **Rotated Expected Points** | `Rotated xP` | $\sum_{t=1}^N \max_{i \in \text{squad}} xP_{i,t}$ | Higher $\uparrow$ | Maximized | Sum of weekly projected points under best starter |
| **Walk-Forward** | **Champion signed bias** | `signed_bias` | $\mathrm{mean}(\text{projected\_points} - \text{actual\_points})$ | Near 0 | `champion_bias_summary.csv` | Positive = overprediction vs Realized Points |
| **Walk-Forward** | **Component MSE share** | `mse_share` | $\mathrm{mean}(e_c\cdot e)/\mathrm{mean}(e^2)$ | Rank by $\|\,\|$ | `component_gap_summary.csv` | Event Component share of Official squared error |
| **Walk-Forward** | **Twin shrink** | `twin_shrink` | $1 - \|mse\_share\_twin\|/\|mse\_share\|$ | Higher $\uparrow$ | $\ge 0.50$ | Process G/A or Poisson-xGC twin vs Realized share |
| **Walk-Forward** | **Demotion label** | `demotion_label` | `structural` / `variance` / `link-bias` / `no_twin` | Context | `structural` = lever | Gap diagnosis decision label |
| **Walk-Forward** | **First-Half Realized Points** | `realized_points` | Scoring-15 Realized Points GW1–19 (no hits) | Higher $\uparrow$ | Unconstrained baseline | Transfer Plan Walk-Forward ranking object (ADR 0020) |
| **Chip Strategy** | **Scenario Expected Points** | `Total xP` | Cumulative projected points under Chip Path | Higher $\uparrow$ | Maximized | MILP-optimized points under chip constraints |
| **Chip Strategy** | **Value Over Chip Baseline** | `VoC` | $xP(\text{Scenario } k) - xP(\text{No Chip})$ | Higher $\uparrow$ | $\ge +12.0$ xP | Net gain from chip deployment vs holding |
| **Ownership** | **Projected Rate** | `xP/90` | Expected points per 90 mins | Higher $\uparrow$ | $\ge 5.0$ / $\ge 7.0$ | Normalized per-minute scoring potential |
| **Ownership** | **Ownership Popularity** | `Ownership %` | `selected_by_percent` from FPL API | Context | $< 5\%$ / $> 30\%$ | Raw ownership proportion |
| **Set-Piece** | **Team Set-Piece Net Swing** | `Net Swing` | $\Delta \text{xG}_{\text{set-piece}} - \Delta \text{xGA}_{\text{set-piece}}$ | Higher $\uparrow$ | $> +0.20$ xG/game | Set-piece offense minus defense differential |
| **Set-Piece** | **Attack xP per start** | `xp_attack_per_start` | $(\text{goals}\times\text{pts} + \text{assists}\times 3) / n_{\ge 60}$ | Higher $\uparrow$ | DEF $\ge 1.0$ / MID $\ge 1.5$ | Reconstructed attacking FPL pts per 60+ start |
| **Set-Piece** | **Defcon hit rate** | `defcon_hit_rate` | Starts hitting CBIT/CBIRT threshold / starts | Higher $\uparrow$ | DEF $\ge 0.45$ | Share of starts banking 2 Defcon pts |
| **Set-Piece** | **Break-even hit-rate gap** | `breakeven_hit_rate_gap` | $\Delta$ attack xP per start / 2 | Context | DEF $\approx 0.34$ | Extra Defcon hits needed to offset attack gap |
| **Arrival** | **npxG retain ratio** | `ratio_npxg` | PL npxG/90 ÷ source-league npxG/90 | Context | `arrival_xg_xa_summary.csv` | Median first-PL-season retain ratio |
| **Arrival** | **xAG retain ratio** | `ratio_xag` | PL xAG/90 ÷ source-league xAG/90 | Context | `arrival_xg_xa_summary.csv` | Median first-PL-season retain ratio |
