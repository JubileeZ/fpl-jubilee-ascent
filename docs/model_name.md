# Projection model names

CLI identifier is `BaseModel.name`, not the Python filename. `models.get_model(name)` scans `models/*.py` and returns the class whose `name` property matches.

`config/model_selection.json` `champion` identifies Confirmed Champion. Under `ADR 0069` Dual-Tier, exports include `Provisional Active` and `Confirmed Champion` side-by-side. Explorer and Transfer Plan default to `Provisional Active` when available, else `Confirmed Champion`. Select either model for comparison.

## Catalog

| Name | Module | Role | What it does |
|------|--------|------|----------------|
| `adaptive_assists_challenger` | `models/adaptive_assists_challenger.py` | Model Candidate | Adaptive Assists Candidate (Track A ablation winner vs `def_xg_shrink_challenger`): Group B (calibrated LOO teammate assist finishing) activated at GW20+ with 100% Champion stability GW1-19; minutes ML heads (H1, H3) and goals ML (Group A) disabled. Dev PASS (+0.288 1/3 P 0.789). Evidence `docs/research/candidate-ideation/candidate_gate.csv` |
| `bounded_causal_challenger` | `models/bounded_causal_challenger.py` | Model Candidate | Bounded Causal ML Candidate: Causal panel ML components (Ridge $p_{\text{start}}$, duration offset, shrunk xG goals residual, LOO assist finishing) with Champion stability GW1–9, bounded goal multipliers $[0.90, 1.10]$ across GW10–19, and unconstrained ML at GW20+. Captures predictive alpha 10 gameweeks earlier without early-mid haul shrinkage. Evidence `docs/research/early-gw-ml-exploration/candidate_gate.csv` |
| `glm_def_l10_sup_k8` | `models/glm_def_l10_sup_k8.py` | Model Champion | Active Champion for `2026-27` (ADR 0078/0080, PR `#326`): `bundle_310_all3` + support-weighted Schedule-Adjusted Defence Poisson GLM (`w = n_min / (n_min + 8.0)`, `GW4+` kickoff, `GW1–3` Champion fallback; `+26.3850` Podium). [Qualification](research/schedule-glm-s1-2025-26/schedule-glm-s1-2025-26.md) |
| `bundle_310_all3` | `models/bundle_310_all3.py` | Catalog | Former Champion for `2026-27` (ADR 0078/0079, PR `#319`; displaced by `glm_def_l10_sup_k8` PR `#326`): `bundle_292_minutes_goals` + `ext20_t15_k800_g20` OOP DEF xG + `bps_rule_pure` 2025/26 FPL rule BPS + `ns_cameo_d85_k2` availability-gated cameo EB (`+19.7905` Podium). [Qualification & Proposal](research/layer1-champion-afk-310/operator-proposal.md) |
| `bundle_292_minutes_goals` | `models/bundle_292_minutes_goals.py` | Catalog | Former Champion for `2026-27` (ADR 0078 PR `#307`; displaced by `bundle_310_all3` PR `#319`): `def_xg_shrink_challenger` + `0.70` start-probability horizon decay and EXT-38 state-level xG correction (`8` outfield, `16` defenders). [Historical Filter](research/non-minutes-legacy-retest/minutes-goals-historical-filter.md) |
| `def_xg_shrink_challenger` | `models/def_xg_shrink_challenger.py` | Catalog | Former Champion (ADR 0055/0064): `learned_start_challenger` + DEF xG/90 shrunk to as-of DEF mean with 2400 pseudo-minutes (others 360); ratio on `per90_xg` (decay 0.95). Evidence `docs/research/backtest-gate-reform/historical_candidate_re_evaluation_summary.csv` |
| `adaptive_causal_challenger` | `models/adaptive_causal_challenger.py` | Model Candidate | Causal panel ML Candidate: Causal panel ML components (Ridge $p_{\text{start}}$, duration offset, shrunk xG goals residual, LOO assist finishing) with 100% Champion stability in GW1–19 and activation at GW20+ (late season, complete round-robin). Excludes dead congestion lever. Displaced from Champion by `def_xg_shrink_challenger` under ADR 0064 Constrained Formation XI. Evidence `docs/research/ml-adaptive-champion/candidate_gate.csv` |
| `apex_predator_challenger` | `models/apex_predator_challenger.py` | Model Candidate | Composite ML Candidate: Stacks zero-leakage causal panel ML components (Ridge $p_{\text{start}}$, duration offset, shrunk xG goals residual, LOO assist finishing) with Champion stability during early sample building (GW1–9) and schedule congestion penalty (-0.20 logit on $p_{\text{start}}$ for rest < 3.5 days). Dev PASS (+0.840 2/3 P 0.992). Evidence `docs/research/apex-predator-challenger/` |
| `ml_component_challenger` | `models/ml_component_challenger.py` | Model Candidate | Decoupled zero-leakage ML Component Candidate: 3-head $M_{\text{mins}}$ (`p_start`, `p_sub_in`, `xmins_if_start`) + 4-group $M_{\text{events}}$ (Goals, Assists, Defense, Baseline BPS) with Causal Panel Feature Engine. Evidence `docs/research/ml-component-champion-blueprint/` |
| `calibrated_rate_challenger` | `models/calibrated_rate_challenger.py` | Model Candidate | `def_xg_shrink_challenger` + natural rates (unsharp xG slope 0.0, untrim low-xG 1.0) and regulation 90-min clamp (mins_tilt 1.0). Addresses rate inflation on elite assets and deflation on budget starters. Dev PASS (+0.355 2/3 P 0.901). Evidence `docs/research/player-projection-calibration/candidate_gate.csv` |
| `club_def_prior_challenger` | `models/club_def_prior_challenger.py` | Model Candidate | `learned_start_challenger` + DEF xG/90 (360 pseudo-min, decay 0.95) shrunk toward as-of club x DEF pooled xG/90 (itself shrunk to DEF mean, 5 matches) instead of DEF mean; ratio on `per90_xg`. Idea ATK-05. Promoted 2026-09-29 (ADR 0051); displaced by `def_xg_shrink_challenger` (ADR 0055). Evidence `docs/research/component-model-ideas/candidate_gate.csv` |
| `cs_exposure_challenger` | `models/cs_exposure_challenger.py` | Catalog | `club_def_prior_challenger` + CS exposure over 60+ starts: GK and DEF clean-sheet exposure uses as-of player mean start minutes given >=60 minutes, shrunk to 85.0 min with K=4 starts. Idea DEF-02. Dev PASS, confirm (2024-25) FAIL; not on Comparison Slate. Evidence `docs/research/component-model-ideas/candidate_gate.csv` |
| `schedule_congestion_challenger` | `models/schedule_congestion_challenger.py` | Catalog | `club_def_prior_challenger` + schedule-congestion start shift: logit shift (-0.2) on learned p_start for fixtures occurring <3.5 days after previous kickoff. Idea MIN-07. Dev PASS; not on Comparison Slate. Evidence `docs/research/component-model-ideas/candidate_gate.csv` |
| `learned_start_challenger` | `models/learned_start_challenger.py` | Catalog | Former Champion (ADR 0050); displaced from Comparison Slate by `adaptive_causal_challenger` promotion (ADR 0063, max 2 Candidates). `multi_feature_assist_challenger` + ridge-logistic learned p_start + bonus pool weighted by P(60+). Evidence `docs/research/dual-lane-candidate-search/candidate_gate.csv` |
| `asymmetric_finishing_challenger` | `models/asymmetric_finishing_challenger.py` | Catalog | `learned_start_challenger` + asymmetric goal finishing shrinkage: residual = goals - xG, K_pos=1500 (form/skill), K_neg=3000 (faster regression to mean for cold streaks). Dev PASS, confirm (2024-25) FAIL; not on Comparison Slate. Evidence `docs/research/asymmetric-finishing-challenger/candidate_gate.csv` |
| `multi_feature_assist_challenger` | `models/multi_feature_assist_challenger.py` | Catalog | `face_value_challenger` with multi-feature assist rate: ridge Poisson GLM (target Official xA, λ 10) over as-of xA/90, creativity/90, opponent xG conceded, own-team xG, home; trained on current-season history each predict; <3 history GWs → `face_value_challenger` assists. Promoted 2026-09-28 (ADR 0048); former Champion; left Comparison Slate 2026-10-01 (ADR 0055, max 2 Candidates) |
| `face_value_challenger` | `models/face_value_challenger.py` | Catalog | `hold_chase_challenger` with face-value xG/xA attack (no in-season weight refit), minute-pooled goal finishing offset (shrink 1800 min), mid-range start shrink k=0.15. Former Champion (ADR 0045); left Comparison Slate 2026-09-29 (ADR 0051, max 2 Candidates) |
| `hold_chase_challenger` | `models/hold_chase_challenger.py` | Catalog | `calibrated_matchup_hybrid` plus start-persistence participation, top-end ordering emphasis, relaxed hard-fixture defense. Former Champion; displaced from Comparison Slate by `learned_start_challenger` promotion (2026-09-28) |
| `goals_path_challenger` | `models/goals_path_challenger.py` | Catalog | Goals-path Candidate (#111/#116): `hold_chase_challenger` without xG sharp/ceiling tilt; data-driven `goal_weights` scale. Parent of flip Candidate; not on Comparison Slate |
| `position_goals_challenger` | `models/position_goals_challenger.py` | Catalog | Position-split goals: FWD keeps hold-chase sharp and full goal weights; other positions use goals-path scale and identity xG. Ceiling tilt on all positions. Not on Comparison Slate |
| `defence_link_challenger` | `models/defence_link_challenger.py` | Catalog | Flip-path Candidate (#117/#118/#119): `goals_path_challenger` plus post-link `k_cs`/`k_gc`. Displaced from Comparison Slate by `multi_feature_assist_challenger` (2026-09-28) |
| `bonus_arm_challenger` | `models/bonus_arm_challenger.py` | Catalog | Bonus-arm Candidate (#127/#129): `defence_link_challenger` plus data-driven `_XBPS_WEIGHTS` + `_BONUS_SOFTMAX_T`. Displaced from Comparison Slate by `face_value_challenger` (2026-09-28) |
| `calibrated_matchup_hybrid` | `models/calibrated_matchup_hybrid.py` | Catalog | Calibrated Matchup Share (shrunk delta s=0.40, Bayesian positional priors, decoupled saves/defcon) with mutually exclusive participation states and model-only penalty isolation. Not Dual-Vector Strength. Displaced from Comparison Slate by #119 |
| `participation_state_hybrid` | `models/participation_state_hybrid.py` | Catalog | Event scoring from the hybrid, with mutually exclusive DNP / Start / Sub-in minutes. Displaced from Comparison Slate by #130 |
| `metrics_component_hybrid` | `models/metrics_component_hybrid.py` | Catalog | Calibrated Event Component reconstruct through the scoring matrix (ADR 0005 / 0007). Ancestor of participation; not a registered Model Candidate |
| `component_baseline` | `models/component_baseline.py` | Baseline | Per-90 Event Rates through the scoring matrix; Prior-Season Seed / Position-Price |
| `linear_baseline` | `models/linear_baseline.py` | Baseline | Rolling points × Modified FDR × availability; Cold-Start projects ~0 |

Fallback if `model_selection.json` missing: `calibrated_matchup_hybrid` (`models.DEFAULT_MODEL_NAME`). Unknown/retired Primary POST → Champion. Passing `--champion` or `"champion"` resolves dynamically to the active Champion.

## Commands that take a name

| Command | Argument | Default |
|---------|----------|---------|
| `uv run python -m commands.run_model [NAME]` | positional optional, `--model`, or `--champion` | Champion (`config/model_selection.json`) |
| `uv run python -m commands.backtest NAME` | positional | required |
| `uv run python -m commands.report` | `--model` optional or `--champion` | Champion (`config/model_selection.json`) |
| `uv run python -m commands.dashboard --model NAME` | `--model` optional | Explorer and Transfer Plan default to Provisional Active when set, else Confirmed Champion. Refresh retains both tiers when either is selected. `--models` exports a Comparison Slate. |
| `uv run python -m commands.decision_regret` | `--model` optional or `--champion` | Champion (`config/model_selection.json`) |
| `uv run python -m commands.solve` | `--model` optional, `--champion`, `--no_hit` | Provisional Active when set, else Confirmed Champion (`config/model_selection.json`); `--champion` selects Confirmed Champion; stale `data/user_settings.json` `datasource` ignored |

Outputs: `data/<name>.csv` projections; `data/reports/top_picks_<name>.csv` from `commands.report`.

## Examples

```bash
uv run python -m commands.run_model --horizon 5
uv run python -m commands.solve --horizon 6 --no_hit
uv run python -m commands.report --horizon 5
uv run python -m commands.backtest metrics_component_hybrid --gw_range 20-30 --seed_season 2025-26
uv run python -m commands.dashboard --model participation_state_hybrid
```

`--seed_season` is required for Cold-Start backtests of seed-based models (`component_baseline`, `metrics_component_hybrid`, `participation_state_hybrid`). Evaluation season cannot be its own Prior-Season Seed.

## Adding a name

1. New file under `models/` (not `base.py` / `__init__.py`).
2. Subclass `BaseModel`; `name` property is the CLI string (snake_case, unique).
3. `predict` returns ProjectionContract rows: `player_id`, `fixture_id`, `gameweek_id`, `projected_points`, `projected_minutes`.
4. Add the name to this catalog table.
5. Promotion into Champion / Comparison Slate is `config/model_selection.json`, not discovery.

Vocabulary: Model Champion, Model Candidate, Primary Projection Model in [evaluation-and-research.md](glossary/evaluation-and-research.md) (via [CONTEXT-MAP.md](../CONTEXT-MAP.md)).
