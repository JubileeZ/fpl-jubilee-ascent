# `xG -> FPL Assists` Spillover (`S-1` Stage A Evaluation)

**Updated**: 2026-12-25T11:45:00+00:00
**Data stamp**: `2025-26` (`S-1` Dev, seed `2024-25`) `GW1-GW38`, 6 leads (`0..5`), `2026-27` sealed, `0` `S-2` looks
**Season**: `2025-26` (`S-1` Dev Season only)
**Status**: Active (`Do Not Advance`; Stage A projection-guard & Formation XI proxy screen; `inconclusive` ledger rows; Stage B HiGHS MILP skipped; `S-2` preserved)
**Purpose**: Evaluate whether non-locked causal `xG -> FPL assists` spillover variants (modeling fantasy assists from rebounds/deflections/won penalties) beat Champion `glm_def_l10_sup_k8` on `S-1` `ADR 0074` tiered projection guards, position/lead accuracy, and legal weekly Formation XI + Captain selection.
**Scope**: Isolated candidate prototypes in [candidate_model.py](candidate_model.py) (`SHA256: 7b6825c344a4fdef634b27119af0fe6675c0c6b782c9898d3134cdd1377d7bfb`). Zero edits to `models/`, `features/`, `backtesting/`, `solver/`, `projections/`, `config/model_selection.json`, or `data/archive/`. Dead-lever locks honored: `ATK-01` (Row 57), `A2` (Row 11), `ATK-02` (Row 64), `adaptive_assists_challenger` (Row 100), `goal_rate_blend_l10` (Row 185).
**Related**: [EVAL-CANON.md](../EVAL-CANON.md) · [candidate-ledger.md](../candidate-ledger/candidate-ledger.md) · [ADR 0074](../../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md) · [compute-scaling.md](../../agents/compute-scaling.md)
**Artifacts**: [candidate_model.py](candidate_model.py) · [run_s1_projection_screen.py](run_s1_projection_screen.py) · [s1_stage_a_projection_summary.csv](s1_stage_a_projection_summary.csv) · [s1_stage_a_guards.csv](s1_stage_a_guards.csv) · [s1_stage_a_pos_breakdown.csv](s1_stage_a_pos_breakdown.csv) · [s1_stage_a_lead_breakdown.csv](s1_stage_a_lead_breakdown.csv)

## Sources

- **Repository data**: `config/dev_mirror_2025_26_manifest.json` hydrated to gitignored `data/reports/empirical_mirrors/2025-26/` (56 SHA-256 verified files), `data/archive/2024-25/processed/` (`seed_2024-25`), and `data/archive/2025-26/processed/` outcomes via `docs/research/candidate-ideation/historical_replay_inputs.py`.
- **Evaluation canon**: [EVAL-CANON.md](../EVAL-CANON.md), [candidate-ledger.md](../candidate-ledger/candidate-ledger.md), [ADR 0074](../../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md).

**Source boundary**: Exclusively causal `2025-26` (`S-1`) inputs and outcomes. `2024-25` (`S-2`) eval targets untouched (`0` looks spent). `2026-27` (`S`) strictly sealed.

## Agent Prompt

```text
Full redo docs/research/xg-assist-spillover/xg-assist-spillover.md

1. Re-read EVAL-CANON.md, candidate-ledger.md, and ADR 0074.
2. Verify SHA256 of docs/research/xg-assist-spillover/candidate_model.py (7b6825c344a4fdef634b27119af0fe6675c0c6b782c9898d3134cdd1377d7bfb).
3. Run `uv run python .agents/skills/explore-candidate/smoke.py docs/research/xg-assist-spillover/candidate_model.py --audit_only` and `uv run pytest tests/test_xg_assist_spillover_prototype.py -q`.
4. Ensure 2025-26 empirical mirrors are hydrated; run `uv run python -u docs/research/xg-assist-spillover/run_s1_projection_screen.py`.
5. Regenerate tables from s1_stage_a_projection_summary.csv, s1_stage_a_guards.csv, s1_stage_a_pos_breakdown.csv, and s1_stage_a_lead_breakdown.csv; keep candidate_ledger.csv synchronized.
6. Remove .tmp/agent/xg-assist-spillover-s1/ before finishing; do not spend S-2 look.
```

## Method

**Method type**: Two-stage `S-1` evaluation. Prior Gates 1-5 causal pre-deadline diagnostic screen on `2025-26` identified `xG -> FPL assists` spillover (`h1b_ast_xg_spill`, `h1a_ast_glm_xg`) as the only non-locked mechanism improving assists MSE. Stage A evaluates 3 isolated `GlmDefL10SupK8Model` subclasses on identical exact point-in-time `features` (`build_features`, `GW1-38`, leads `0..5`) against Champion `glm_def_l10_sup_k8`:

- **`xg_ast_spill_full` (`H1B`, `1.0x`) & `xg_ast_spill_half` (`H1B`, `0.5x`)**: Causal per-position ridge spillover $\gamma_{\text{pos}} = \text{clip}\left(\frac{\sum \text{xG} \cdot (A - \text{xA})}{\sum \text{xG}^2 + 20.0}, 0, 0.50\right) \cdot \text{scale}$ applied inside `_project_event_components` as $\Delta A = \gamma_{\text{pos}} \cdot g_{\text{state}}$ (outfield `D/M/F` only; GKP invariant; `<3` completed GWs falls back to exact Champion; propagates into `xp_assists`, `xbps`, `xp_bonus`, and `projected_points`).
- **`xg_ast_glm_l10` (`H1A`)**: Causal Official-assist Ridge Poisson GLM ($\lambda=10$) adding $\log(\text{xG}/90)$, $\log(\text{threat}/90 + 1)$, and outfield position indicators (`DEF`, `FWD`) to Champion assist covariates, trained on `assists` (`minutes > 0`, `D/M/F` only, `<3` GWs or `<200` rows falls back to Champion).

**Why Stage B HiGHS MILP was skipped**: On this 4-core host (`serial-safe`, `threads=1`, `target_gap=0.0`), certified HiGHS took `98.4s` on GW2, `156.1s` on GW3, and `>240s` on GW4 (Wildcard), projecting `2-4+ hours` across Champion + 3 variants. Stage A ran all 38 GWs × 4 models in `95.6s` (after caching projections) and returned a decisive negative signal on 6-lead `points_mse`, `bonus_points_mse`, lead-0 FWD `points_mse`, and weekly Formation XI + Captain selection.

### Gates 1-8 Status

| Gate | Requirement | Outcome |
|---|---|---|
| Gates 1-4 | Data feasibility, point-in-time alignment, Champion baseline | `PASS` (prior screen: 31,958 rows, 99.861% played match; Champion outfield `G_hat=1080.0` vs `1004`, `A_hat=692.1` vs `936`, `xA=680.8`) |
| Gate 5 | Causal pre-deadline component screen (`GW5-38`) | `PASS` for `h1b_ast_xg_spill` (`dMSE=-0.000145`, 82.4% GWs) & `h1a_ast_glm_xg` (`dMSE=-0.000128`, 67.6% GWs); `h2a`/`h2b_*` dropped |
| Gate 6 | Isolated prototype, static leakage audit, unit tests | `PASS` (`AUDIT PASS`, `16/16` unit tests in `tests/test_xg_assist_spillover_prototype.py`) |
| Gate 7 | `S-1` ADR 0074 15 tiered projection guards + proxy decision value | **`Do Not Advance`** (`15/15` wide non-inferiority guards PASS, but 6-lead `points_mse` & `bonus_points_mse` CIs strictly `> 0`, and Formation XI loses `-10.2` to `-25.8` `blend50`) |
| Gate 8 | Formal paired MILP / `S-2` confirmation / adoption | Skipped (`0` `S-2` looks spent; `2026-27` sealed) |

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Points MSE Delta** | `points_mse_delta` | $\text{MSE}_{\text{cand}} - \text{MSE}_{\text{champ}}$ (GW-clustered, leads `0..5`) | Lower $\downarrow$ | $< 0.0$ (95% CI $< 0$) | Overall point-forecast accuracy vs Champion |
| **Assists Points MSE Delta** | `assists_points_mse_delta` | $\text{MSE}_{\text{cand,ast}} - \text{MSE}_{\text{champ,ast}}$ | Lower $\downarrow$ | $< 0.0$ (95% CI $< 0$) | Target component accuracy change |
| **Bonus Points MSE Delta** | `bonus_points_mse_delta` | $\text{MSE}_{\text{cand,bon}} - \text{MSE}_{\text{champ,bon}}$ | Lower $\downarrow$ | $\le 0.0$ | Downstream BPS/bonus coupling check |
| **Signed Points Bias** | `champ_points_bias` / `cand_points_bias` | $\text{mean}(\hat{y} - y)$ | Closer to `0` | `0.0` | Mean over/under-prediction per player-GW |
| **Formation XI Blended Delta** | `xi_blend50_delta` | $\sum_{g=1}^{38} (0.5 \Delta\text{Realized}_g + 0.5 \Delta\text{Process}_g)$ (exact legal XI + 2× cap) | Higher $\uparrow$ | $> 0.0$ | Unconstrained weekly decision proxy (`1 GK, 3-5 DEF, 2-5 MID, 1-3 FWD, max 3/club`) |
| **XI HAC Superiority / Harm p-value** | `xi_hac_p_sup_blend50` / `xi_hac_p_harm_blend50` | Kendall-PW Bartlett HAC one-sided test on weekly XI `blend50` delta | `p_sup` $\downarrow$ / `p_harm` $\uparrow$ | `p_sup <= 0.10` / `p_harm > 0.05` | Uncertainty on proxy weekly decision delta |
| **Tiered Guards** | `tiered_projection_guards_ok` | 10 Hard Core `PASS` and 0 Micro-Event Tail `FAIL` (`ADR 0074`) | True | `True` (`15/15`) | Non-inferiority guard check |

## Findings

### Stage A Summary (`s1_stage_a_projection_summary.csv`, `s1_stage_a_guards.csv`)

| Variant | Guards | 6-Lead `points_mse_delta` (95% CI) | 6-Lead `assists_points_mse_delta` (95% CI) | 6-Lead `bonus_points_mse_delta` (95% CI) | Max Playable Shift | Active GWs | XI `blend50` (`realized` / `process`) | XI Diff GWs (Cap) | `xi_hac_p_sup` (`p_harm`) | Top-15 `realized` (`blend50`) | Top-5 FWD `realized` |
|---|---|---|---|---|---:|---:|---:|---|---:|---:|---:|
| `xg_ast_spill_full` | `15/15` | `+0.002775` (`[+0.001491, +0.004060]`) | `-0.000947` (`[-0.001246, -0.000649]`) | `+0.000173` (`[+0.000125, +0.000221]`) | `0.4637` | `35` | `-10.225` (`-13.0` / `-7.45`) | `7` (`0`) | `0.8547` (`0.1453`) | `+22.0` (`+20.99`) | `0.0` |
| `xg_ast_spill_half` | `15/15` | `+0.001288` (`[+0.000650, +0.001925]`) | `-0.000559` (`[-0.000709, -0.000409]`) | `+0.000085` (`[+0.000062, +0.000109]`) | `0.2322` | `35` | `-14.245` (`-15.0` / `-13.49`) | `5` (`0`) | `0.9682` (`0.0318`) | `+15.0` (`+10.53`) | `0.0` |
| `xg_ast_glm_l10` | `15/15` | `+0.006884` (`[+0.003125, +0.010644]`) | `-0.000427` (`[-0.001371, +0.000516]`) | `+0.000312` (`[+0.000220, +0.000404]`) | `0.8683` | `35` | `-25.815` (`-38.0` / `-13.63`) | `21` (`0`) | `0.9314` (`0.0686`) | `+29.0` (`+11.89`) | `+4.0` |

Note: `goals_points_mse_delta = 0.0`, `minutes_mae_delta = 0.0`, and all 11 other guards (clean sheets, saves, minutes points, conceded, defcon, yellow/red cards, pens saved/missed, own goals) are identically `0.0` (`PASS`) in `s1_stage_a_guards.csv`. `points_mae_delta` is not emitted by `GUARD_SEMANTICS` (`NaN`).

### Lead-0 Position Breakdown (`s1_stage_a_pos_breakdown.csv`)

| Variant | Group (`n`) | `champ_points_bias` -> `cand` | `champ_assists_bias` -> `cand` | `points_mse_delta` | `assists_points_mse_delta` | `bonus_points_mse_delta` |
|---|---|---|---|---:|---:|---:|
| `xg_ast_spill_full` | ALL (`29645`) | `-0.1270` -> `-0.1194` | `-0.0335` -> `-0.0259` | `-0.000961` | `-0.001306` | `+0.000190` |
| `xg_ast_spill_full` | DEF (`9707`) | `-0.1234` -> `-0.1212` | `-0.0224` -> `-0.0196` | `-0.000559` | `-0.000346` | `+0.000016` |
| `xg_ast_spill_full` | MID (`13255`) | `-0.1494` -> `-0.1375` | `-0.0435` -> `-0.0319` | `-0.004055` | `-0.001732` | `+0.000025` |
| `xg_ast_spill_full` | **FWD (`3267`)** | `-0.1431` -> `-0.1281` | `-0.0579` -> `-0.0440` | **`+0.009182`** | `-0.003796` | **`+0.001625`** |
| `xg_ast_spill_full` | GK (`3416`) | `-0.0351` -> `-0.0357` | `-0.0033` -> `-0.0033` | `+0.000200` | `0.000000` | `-0.000041` |
| `xg_ast_spill_half` | ALL (`29645`) | `-0.1270` -> `-0.1232` | `-0.0335` -> `-0.0297` | `-0.000588` | `-0.000743` | `+0.000094` |
| `xg_ast_spill_half` | **FWD (`3267`)** | `-0.1431` -> `-0.1356` | `-0.0579` -> `-0.0510` | **`+0.004316`** | `-0.002109` | **`+0.000808`** |
| `xg_ast_glm_l10` | ALL (`29645`) | `-0.1270` -> `-0.1014` | `-0.0335` -> `-0.0079` | `-0.005684` | `-0.001494` | `+0.000303` |
| `xg_ast_glm_l10` | DEF (`9707`) | `-0.1234` -> `-0.1036` | `-0.0224` -> `-0.0017` | `-0.006121` | `-0.000891` | `+0.000026` |
| `xg_ast_glm_l10` | MID (`13255`) | `-0.1494` -> `-0.1161` | `-0.0435` -> `-0.0108` | `-0.010255` | `-0.000706` | `+0.000113` |
| `xg_ast_glm_l10` | **FWD (`3267`)** | `-0.1431` -> `-0.1026` | `-0.0579` -> `-0.0196` | **`+0.007538`** | `-0.008042` | **`+0.002370`** |
| `xg_ast_glm_l10` | GK (`3416`) | `-0.0351` -> `-0.0371` | `-0.0033` -> `-0.0033` | `+0.000652` | `0.000000` | `-0.000150` |

### Lead-by-Lead Sign Flip (`s1_stage_a_lead_breakdown.csv`)

| Variant | Lead | `n_rows` | `champ_points_bias` -> `cand` | `points_mse_delta` | `assists_points_mse_delta` | `bonus_points_mse_delta` |
|---|---:|---:|---|---:|---:|---:|
| `xg_ast_spill_full` | `0` | `29645` | `-0.1270` -> `-0.1194` | `-0.000961` | `-0.001306` | `+0.000190` |
| `xg_ast_spill_full` | `1` | `28805` | `-0.0478` -> `-0.0395` | `+0.002728` | `-0.001037` | `+0.000218` |
| `xg_ast_spill_full` | `2` | `27967` | `-0.0610` -> `-0.0527` | `+0.002484` | `-0.001041` | `+0.000175` |
| `xg_ast_spill_full` | `3` | `27135` | `-0.0473` -> `-0.0389` | `+0.004130` | `-0.000928` | `+0.000193` |
| `xg_ast_spill_full` | `4` | `26305` | `-0.0430` -> `-0.0347` | `+0.005034` | `-0.000856` | `+0.000197` |
| `xg_ast_spill_full` | `5` | `25476` | `-0.0444` -> `-0.0360` | `+0.005471` | `-0.000837` | `+0.000172` |
| `xg_ast_glm_l10` | `0` | `29645` | `-0.1270` -> `-0.1014` | `-0.005684` | `-0.001494` | `+0.000303` |
| `xg_ast_glm_l10` | `1` | `28805` | `-0.0478` -> `-0.0197` | `+0.005513` | `-0.000595` | `+0.000376` |
| `xg_ast_glm_l10` | `2` | `27967` | `-0.0610` -> `-0.0331` | `+0.004940` | `-0.000823` | `+0.000265` |
| `xg_ast_glm_l10` | `3` | `27135` | `-0.0473` -> `-0.0191` | `+0.011202` | `-0.000274` | `+0.000363` |
| `xg_ast_glm_l10` | `4` | `26305` | `-0.0430` -> `-0.0148` | `+0.014253` | `+0.000119` | `+0.000380` |
| `xg_ast_glm_l10` | `5` | `25476` | `-0.0444` -> `-0.0160` | `+0.016885` | `+0.000403` | `+0.000368` |

### Root-Cause Diagnosis

1. **Phantom `+9` Opta BPS injection**: Real FPL fantasy assists (rebounds, deflections, won penalties) earn `+3` FPL points but **zero** Opta BPS (`+9` applies only to Opta assists). `Bundle310All3Model._allocate_bonus` converts every `xp_assists / 3.0` into `+9` BPS, strictly degrading `bonus_points_mse` on every variant and every lead (`0..5`), hurting FWD bonus MSE most (`+0.001625` / `+0.000808` / `+0.002370`), and shifting GK `points_mse` worse (`+0.000200` / `+0.000100` / `+0.000652`) via fixture bonus redistribution.
2. **Lead 1-5 & FWD goal-bias unmasking**: Champion's lead-0 `points_bias` (`-0.1270`) is ~2.5-3× larger than leads 1-5 (`-0.0430` to `-0.0610`), and Gate 4 already showed Champion overpredicts outfield goals (`1080.0` vs `1004`). Adding positive assist mass shrinks the lead-0 bias offset and improves `DEF`/`MID` `points_mse`, but **unmasks** the overprediction on `FWD`s at lead 0 and across all outfield positions monotonically from lead `1` (`+0.002728`) to lead `5` (`+0.005471`) for `xg_ast_spill_full` (and `+0.005513` to `+0.016885` for `xg_ast_glm_l10`).

## Decision

**Verdict**: **Do Not Advance** any variant to Stage B HiGHS MILP or `S-2` (`2024-25`). Keep Champion `glm_def_l10_sup_k8` unchanged.

- Record `xg_ast_spill_full`, `xg_ast_spill_half`, and `xg_ast_glm_l10` as **`inconclusive`** in `docs/research/candidate-ledger/candidate_ledger.csv` (blank `revisit_after`; Stage A projection/proxy screen only — formal ADR 0074 paired MILP not executed).
- Preserve `2024-25` (`S-2`) untouched (`0` looks spent); `2026-27` (`S`) remains sealed.

## Risks and Future Re-entry Criteria

- The underlying FPL fantasy-assist gap is real (`assists_points_mse` improved significantly with 95% CIs strictly `< 0` for `xg_ast_spill_full` and `xg_ast_spill_half`, cutting up to 76% of lead-0 `assists_bias`).
- Do **not** revisit this mechanism until two architectural prerequisites are met in a future iteration:
  1. **Decouple fantasy-assist points from Opta BPS** inside `_allocate_bonus` (carry `xp_opta_assists` separately from `xp_fpl_fantasy_assists` so rebounds/won-penalties add `+3` FPL pts and `0` BPS).
  2. **Address Champion's FWD/lead 1-5 goal overprediction first**, so unbiased assist expectations do not amplify net total-points MSE.
- `s1_stage_a_projection_summary.csv` measures unconstrained weekly Formation XI + Captain (`£∞` budget, max 3/club) rather than rolling multi-period transfer-constrained MILP; however, simultaneous degradation on 6-lead `points_mse`, `bonus_points_mse`, lead-0 FWD `points_mse`, and both realized and process XI scores justifies stopping before multi-hour HiGHS solving.

## Refresh checklist

- [x] `Updated` uses ISO 8601 timestamp with timezone.
- [x] `Data stamp` identifies evidence cutoff.
- [x] `Season` and scope remain accurate.
- [x] Sources and validation boundary explicit.
- [x] Source synthesis and Project interpretation separate.
- [x] Unvalidated Stage B / preserved `S-2` look labeled.
- [x] Agent Prompt runnable and points to stable slug.
- [x] Scratch files removed from `.tmp/agent/`.
