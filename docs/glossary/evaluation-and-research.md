# Glossary — Evaluation, Promotion & Research Strategy

### Evaluation and promotion

**Realized Points**:
Score Mode summing official FPL total_points over finished gameweeks in the Season Window. Not xP. Not a product Explorer mode.
_Avoid_: Projection, Remaining Projection, xP, Process Points

**Process Points**:
Player-gameweek evaluation target: Official scoring matrix with goals/assists from that fixture’s `expected_goals` / `expected_assists`; other components stay Realized (minutes, clean sheets, bonus, cards, Defcon, …). Removes finish luck on goals/assists. Not Gameweek Projection. Not Realized Points. Not FPL `ep_*`.
_Avoid_: Realized Points, Projection, underlying xG alone, Solio xP, Poisson-xGC Twin, Extended Process Points

**Poisson-xGC Twin**:
Diagnostic clean-sheet / goals-conceded actuals from Official per-player on-pitch `expected_goals_conceded` pushed through a Poisson scoring link (`e^{-λ}` CS; `−E[⌊GC/2⌋]` conceded for GK/D). Not an Official outcome. Not a primary eval target. Not Extended Process Points.
_Avoid_: Official xCS field, Process Points, ranking `mse_share` on the twin, Extended Process Points

**Oracle Participation State**:
Fixture-grain diagnostic that conditions Event Component evaluation on realized Start, Sub-in, or DNP, exact minutes, and 60-minute eligibility. Restricted to diagnostics and pre-screening. [State extraction, parity checks, and forecast firewall](../adr/0072-dashboard-minutes-cascade-and-split-backtesting.md#decisions).
_Avoid_: Scalar `external_xmins` oracle leakage through `scale_states_to_target`, promotion justification from oracle minutes, evidence forecasts with oracle states

**Extended Process Points**:
Deferred joint-process evaluation replacing Realized defense/bonus/etc. with $E[\text{scoring}\mid\text{underlying}]$. Not implemented. Not Process Points. Not Poisson-xGC Twin.
_Avoid_: Process Points, Poisson-xGC Twin as full Extended Process, Blended Eval Target

**Champion Signed Bias**:
Mean of `projected_points − actual_points` vs Realized Points for the Model Champion. Gate companion: `docs/research/champion-signed-bias-2025-26/champion_bias_summary.csv` `signed_bias`. Positive = overprediction. Not FPL `ep_*`. Process Points is a separate research eval target (`--eval_target process`), not this gate.
_Avoid_: calibrating live xP from this cell, FPL `ep_next`, third-party xP as the gate, Process Points as the ADR 0033 gate

**Blended Eval Target**:
Mean of Realized Points and Process Points per player-gameweek (50/50, all positions). Primary scoring target for historical Common-State Paired Decision Value on `S-1`/`S-2` alongside mandatory Realized Points co-checks (ADR 0074), and supporting diagnostic screen for active `S` and single-gameweek backtests (ADR 0044, ADR 0066). Companions triple-report `realized|process|blend`.
_Avoid_: position-weighted blend, Process-only primary, Blended without Realized guardrails, replacing Realized Points in active-season `S` confirmation, calibrating live xP from this cell, component-gap ranking primary

**Component MSE Share**:
Additive attribution of Official Realized Points squared error to one Event Component: $\mathrm{mean}(e_c\cdot e)/\mathrm{mean}(e^2)$. Primary ranking object for which Event Component to improve next. Not Historical Promotion Gate primary. Companion: `docs/research/champion-component-gap/component_gap_summary.csv` `mse_share`. Canon: `docs/research/EVAL-CANON.md`.
_Avoid_: component MAE as the gap rank, Blended/Process component ledgers as primary, Extended Process Points

**Oracle Minutes Screen**:
Exploratory offline evaluation conditioning projection models on actual match minutes played (`external_xmins = actual_minutes`) to isolate component projection fidelity from minutes prediction noise. Pre-screening sieve before the Historical Promotion Gate; not an operational scoring mode or promotion primary.
_Avoid_: live oracle minutes, operational xMins replacement, treating oracle MAE as the promotion gate primary

**Decision Regret**:
Actual-point gap between a decision made from Projections and the best legal hindsight alternative under identical constraints. Initial scope: one-Gameweek starting XI, bench order, captain, and vice-captain. Research / CLI evidence; not Champion Trust chrome.
_Avoid_: Squad Gap (ambiguous), optimizer gap, Decision Regret in the Trust header

**Transfer Plan Walk-Forward**:
Research evaluation of a Transfer Plan policy. At each historical Gameweek deadline in a Season Window, solve from Projections built only on history before that deadline, then score that Gameweek's scoring 15 on Realized Points. Same This-Season Evidence clock as production (ADR 0024). Distinct from model MAE backtest and from one-Gameweek Decision Regret. Exploratory on archive data without Availability Snapshots. Not a product Transfer Plan; ranking stays in research companions, not Champion Trust chrome.
_Avoid_: backtest (ambiguous with model MAE), hindsight oracle, treating walk-forward as the live Transfer Plan Surface, in-season Prior-Season Seed after This-Season Evidence, Walk-forward ranking in the Trust header

**Ideation Proposal / Idea**:
Unverified candidate projection mechanism, mathematical formulation, parameter grid, and Python implementation skeleton (auto-scaffolded if omitted) registered in `idea_queue.csv` and documented in dedicated markdown dossier under `docs/research/candidate-ideation/ideas/<idea_id>-<slug>.md`. Transitions from `untested` to `in-progress` when selected by `explore-candidate`.
_Avoid_: Candidate (for unverified queue rows), Prototype (for markdown specifications)

**Prototype**:
Ephemeral code artifact and variant class instantiated within smoke-test lane (`smoke.py`) during candidate exploration. Evaluates empirical parameter grids and ablates component mechanisms against Model Champion on development season.
_Avoid_: Idea, Model Candidate, frozen Candidate, Inert Prototype

**Inert Prototype**:
Prototype whose implementation defect, filter guard, or downstream hook overwrite produces zero active Gameweeks or negligible projection shift on Exogenous Playable Pool with zero combined regret delta against Model Champion. Halted pre-gate as execution defect; never recorded as Dead Lever in Candidate Ledger.
_Avoid_: Dead Lever, evaluated failure, valid negative result

**Model Champion**:
Currently selected operational Projection Model, retained as primary comparator for historical and live evaluation. CLI commands (`run_model`, `report`, `decision_regret`, `solve`) default to Model Champion when model name omitted or passed as `--champion` / `"champion"`.
_Avoid_: Default model, production model

**Model Candidate**:
Complete, smoke-tested Projection Model class (`BaseModel` or `CompositeProjectionModel`) registered in `models/` and frozen for comparison against Model Champion. [Historical qualification](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md#decisions) · [Frozen finalist slate](../adr/0069-annual-rolling-validation-and-dual-tier-promotion.md#decisions).
_Avoid_: Experimental model, challenger, unverified proposal

**Candidate Ledger**:
Authoritative git-tracked audit registry ([live CSV](../research/candidate-ledger/candidate_ledger.csv)) logging every evaluated candidate lever, baseline, evidence date, delta, and revisit eligibility.
_Avoid_: Experiment log, model history, benchmark spreadsheet

**Dead Lever**:
Evaluated candidate projection mechanism or parameter variant failing Historical Promotion Gate or guardrails, placed under mandatory 1-year moratorium (`revisit_after = evidence_date + 1 year`) during which rebuilding, re-sweeping, re-smoking, or proposing is prohibited.
_Avoid_: Failed model, discarded feature, soft rejection, Inert Prototype

**Revisit Period**:
Mandatory 1-year lock following failed candidate gate evaluation before identical or retuned mechanism re-evaluated. Only explicitly overridden by user directive.
_Avoid_: Cooldown, probation, retest delay

**Ledger Screen**:
Automated pre-exploration and ingest screening step comparing proposed ideation mechanisms against active dead levers in Candidate Ledger, tagging matches with `dead-match` status to prevent wasted compute.
_Avoid_: Duplicate check, novelty filter, linting

**Decision-First Evaluation**:
Model comparison hierarchy that prioritizes Decision Regret, falls back to xP MAE when Decision Regret is unavailable, and treats xMins MAE, bias, and rank correlation as guardrails.
_Avoid_: Prediction-only evaluation, aggregate score

**Development Screen**:
Stage 1 diagnostic filter on Development season (2025-26, seed 2024-25) evaluating parameter grids before Candidate freeze and Confirmation registration (ADR 0064, ADR 0066). Tier 1 checks minutes metrics; Tier 2 checks Oracle Minutes event gate ($P \ge 0.65$); Tier 3 evaluates £100m 15-player squad + bench auto-subs walk-forward ($P \ge 0.75$, $\text{min\_effect} = 0.0$, neutral `0.5` tie credit on exact zero-delta bootstrap draws, segment loss floors, guardrails, and `grid_positives` diagnostic). Holds zero final promotion or Dead Lever authority.
_Avoid_: Dev gate, paper win, smoke gate

**Historical Promotion Gate**:
Candidate qualification on `S-1` Development and one untuned `S-2` Historical Filter look per family. Uses Common-State Paired Decision Value, the Multi-Calendar Rolling Guardrail, and Projection Guard Tiers. [Historical requirements](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md#decisions) · [S-2 two-path filter](../adr/0076-s2-two-path-non-inferiority-and-forecast-fidelity-gate.md) · [Historical and live evaluation guide](../research/EVAL-CANON.md).
_Avoid_: Single-path rolling MILP as primary `S-1`/`S-2` gate, automatic promotion without human approval, unseeded confirmation evaluation, unconstrained lineup evaluation, peeking `S-2` across multiple family variants

**Common-State Paired Decision Value**:
Primary historical `S-1`/`S-2` evaluation estimand comparing Candidate and Confirmed Champion multi-period Strategic MILP immediate decisions from Champion's verified causal weekly `pre_state` snapshots (`1-GW` exact `transition` scored on Blended Eval Target with Realized Points co-check; decayed `H-GW` fixed-plan rollout co-reported as diagnostic), eliminating butterfly path divergence (`ADR 0074`).
_Avoid_: Independent single-path rolling MILP as historical Dev primary, unverified multi-step Wildcard double-counting, omitting Realized Points co-checks

**Multi-Calendar Rolling Guardrail**:
Historical safeguard against compounding losses across predeclared chip calendars using independent rolling replays scored on Realized Points. [Three calendars and season and segment bounds](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md#decisions).
_Avoid_: Hardcoded single-calendar GW4-Wildcard anchor collapse, strict `> 0` Win-Both rolling filter on `S-1`/`S-2`, fixed magic point thresholds

**Projection Guard Tiers**:
Historical projection checks with Hard Core Projection Guards requiring `PASS` and Micro-Event Tail Guards blocking only on `FAIL`. [Guard composition and protected live certification boundary](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md#decisions).
_Avoid_: Demoting `saves_points_mse` to fail-only tail guards, blocking historical candidates on `INCONCLUSIVE` ultra-sparse card/penalty micro-guards, mutating active-season `ADR 0070` evaluator hashes

**Rolling Replay Net Score**:
Actual native-season cumulative FPL points minus official hit deductions achieved by executing immediate actions from independent rolling 6-Gameweek Strategic transfer plans starting from a neutral GW1 ownership anchor (`ADR 0066`). Primary confirmation estimand for active season `S` (`ADR 0069`, `ADR 0070`), and basis of the historical Multi-Calendar Rolling Guardrail (`ADR 0074`).
_Avoid_: Single-path rolling replay as historical `S-1`/`S-2` primary Dev gate, static squad regret

**Neutral GW1 Ownership Anchor**:
Deterministic starting squad for rolling replay: the unique feasible full £100m fifteen maximizing summed reported ownership under official position and club constraints, with exact lexicographic tie-breaking. Squad is locked at GW1 deadline; transfers begin at GW2 deadline (ADR 0066).
_Avoid_: Arbitrary template, hindsight optimal squad, user squad in historical archive

**Four-Way Scientific Verdicts**:
Standardized model evaluation outcomes (`pass`, `fail`, `inconclusive`, `invalid`) tracked independently from execution status. Inconclusive verdicts (e.g. uncertainty spanning zero or unconfirmed dev evidence) route to fresh registered confirmation and do not trigger the 1-year Dead Lever moratorium (ADR 0066).
_Avoid_: Binary pass/fail, treating inconclusive as dead lever, conflating crash with model failure

**Immutable Attempt Registry**:
Append-only JSONL registry with SHA-256 tamper-evident integrity chaining, recording confirmation candidate finalist attempts, source hashes, parameters, protocol hashes, and prior family history before evaluation (ADR 0066).
_Avoid_: Overwriting past attempts, unregistered confirmation runs, adaptive parameter tuning on confirmation

**Incremental Promotion**:
Explicitly approved replacement of Confirmed Champion by frozen finalist with verified active-season confirmation pass (ADR 0069). Historical qualification grants finalist eligibility. Former Champion remains in comparison slate for rollback.
_Avoid_: Margin threshold, discard previous model, automatic adoption

**Provisional Active**:
Second operational projection tier held by the lead frozen finalist, serving weekly projections alongside Confirmed Champion. [Finalist ranking and slate rules](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md#decisions) · [Weekly model selection, exclusion, and adoption](../adr/0070-weekly-planner-selection-and-champion-adoption.md) · [Former provisional ban](../adr/0069-annual-rolling-validation-and-dual-tier-promotion.md).
_Avoid_: Permanent `Confirmed Champion` overwrite before `S` confirmation, unseeded archive-only promotion, more than 1 simultaneous `Provisional Active` model, mid-season finalist additions to frozen `S` slate

**Live Validation Window**:
Active season `S` comparison of frozen finalists and Confirmed Champion on common pre-deadline evidence and settled outcomes. Also called **Current-Season Validation Window**. [Annual firewall, inputs, and GW15/GW30/GW38 checkpoints](../adr/0069-annual-rolling-validation-and-dual-tier-promotion.md#decisions) · [Former Prospective Confirmation Window](../adr/0066-backtesting-and-promotion-foundation.md).
_Avoid_: Tuning or ideation on `S`, retuning after peeking, static `2026-27 GW6+` freeze, automatic Champion overwrite.

**Live Reassessment**:
Checkpoint safeguard that drops a finalist on demonstrated mandatory guard `FAIL` and preserves the sealed slate. [Certified Early-Harm advisory signals, fallback, and weekly planner switching](../adr/0070-weekly-planner-selection-and-champion-adoption.md) · [Exact certification settings](../testing/champion-adoption-pilot-report.md).
_Avoid_: Arbitrary hardcoded cumulative net-point panic triggers, triggering on `< 6` GWs or `INCONCLUSIVE` guards, treating `advisory` statistical harm or `advisory` GW1–4 loss as auto-exclusion, retuning after `GW15` miss, ad-hoc weekly hopping across un-frozen variants

**Candidate Admission**:
When the three-model comparison slate is full, a new Model Candidate enters only by passing the Historical Promotion Gate against an existing Candidate, which it replaces. The Model Champion is retained.
_Avoid_: Unbounded experiment list, Champion replacement by admission

**Manual Adoption Authority**:
Requirement that production Model Champion updates in `config/model_selection.json` occur only via explicit user-approved adoption actions (`commands.evaluate_model_promotion --adopt <bundle_path> --approval_ref <ref>`). Evaluation CLI commands and CI promotion workflows are strictly read-only and produce evidence records without mutating selection state (ADR 0066).
_Avoid_: Automatic promotion, silent configuration writes from CI or CLI `--apply`

**Adoption Review Issue**:
Deduplicated GitHub Issue opened for one verified Model Champion adoption pass, assigning operator and summarizing checkpoint evidence and approval link. Read-only notification and review surface; closing or commenting never approves or rejects adoption.
_Avoid_: External mail webhook as sole review surface, issue comment as approval authority, weekly scorecard issue

**Candidate Registration**:
An explicit committed addition of a Model Candidate to the comparison slate or confirmation attempt registry. Registration enables evaluation but does not itself change the Model Champion.
_Avoid_: Model auto-discovery, implicit admission

**Comparison Slate**:
The Model Champion plus zero to two registered Model Candidates. Current names live only in `config/model_selection.json` and the projection-model catalog.
_Avoid_: All models, model pool, pinning Champion/Candidate identifiers in this glossary

**Promotion Evidence Record**:
Versioned JSON and Markdown artifacts that identify evaluated models and commits, evaluation windows and snapshot coverage, primary and guardrail metrics, promotion outcome, and resulting Comparison Slate.
_Avoid_: Backtest log, undocumented promotion

### Research strategy and notes

**Locked Starting Shape**:
Research constraint: every Gameweek in a Season Window must use one Starting Shape. Ablation against unconstrained legal XI in Transfer Plan Walk-Forward.
_Avoid_: formation, squad shape

**First-Half Horizon**:
Research window GW1–19 covering Set 1 chips. Not a Planning Horizon. Not the product Explorer ranking band.
_Avoid_: Planning Horizon, full-season, GW1–6 Canonical window

**Second-Half Horizon**:
Research window GW20–38 covering Set 2 chips. Not a Planning Horizon. Not the product Explorer ranking band.
_Avoid_: Planning Horizon, rest of season, second half (unbounded)

**Full-Season Window**:
Research window GW1–38. First-Half Horizon plus Second-Half Horizon. Not a Planning Horizon. Not the product Explorer ranking band.
_Avoid_: Planning Horizon, season horizon

**Season Window**:
Research ranking band: First-Half Horizon, Second-Half Horizon, or Full-Season Window. Not the product Explorer ranking band.
_Avoid_: Planning Horizon, Horizon (ambiguous)

**Score Mode**:
Research slice: All Projection, Realized Points, or Remaining Projection. Not a product Explorer control.
_Avoid_: xP mode, results toggle, horizon mode, product Explorer toggle

**All Projection**:
Score Mode summing Gameweek Projection xP for every gameweek in the Season Window, including finished weeks. Not the product Explorer total.
_Avoid_: Remaining Projection, Realized Points, hybrid total, Planning Horizon total

**Remaining Projection**:
Score Mode summing Gameweek Projection xP over unfinished gameweeks in the Season Window. Not the product Planning Horizon slice.
_Avoid_: All Projection, rest-of-season (unbounded), Realized Points

**Cross-Gameweek Dispersion**:
Mean over a player pool of per-player sample Gameweek-to-Gameweek SD within a window, reported with median as skew check. Companion: `docs/archive/xp-cross-gw-dispersion/dispersion_summary.csv` `mean_SD`. Expectation should swing less than actuals, not equal them.
_Avoid_: score movement, pooled SD across player levels, SD of weekly means, ranking 6-GW live against 38-GW archive

**Fixture Swing**:
Live-horizon per-player SD of one xP component with minutes frozen, isolating fixture-driven move. Companion: `docs/archive/xp-cross-gw-dispersion/fixture_component_swing.csv` `mean_SD`.
_Avoid_: score movement, week-to-week revision after re-projection, treating horizon-frozen minutes as form change

**Attack Swing Ratio**:
Diagnostic (directional, no fixed bar): walk-forward 60+ MID/FWD xp-attack SD ÷ Process SD on the same slice. Guards the fixture-swing experiment against accuracy bought with flatness.
_Avoid_: optimization target, fixed halfway bar, pooled all-position swing

**Transfer Target Policy**:
Research constraint on which Positions a Free Transfer may change in Transfer Plan Walk-Forward. Distinct from Starting Shape and from Expected Role Rotation.
_Avoid_: rotation, fix DEF (ambiguous), lock

**Attack-Targeted FTs**:
Transfer Target Policy: Free Transfers may not change DEF or GKP unless the owned Player meets the Did-Not-Play Exception for that deadline Gameweek.
_Avoid_: rotate MID/FWD, fix defence

**Defence-Targeted FTs**:
Transfer Target Policy: Free Transfers may not change MID or FWD unless the owned Player meets the Did-Not-Play Exception for that deadline Gameweek.
_Avoid_: rotate DEF, spend transfers on DEF

**Did-Not-Play Exception**:
Transfer Target Policy override: an owned Player may be transferred even if that Position is targeted-fixed when Model Champion `p_dnp ≥ 0.5` on the deadline Gameweek only. Not a later week in the Planning Horizon. Not terminal `chance_of_playing`.
_Avoid_: horizon-wide injury flag, archive chance_of_playing, requiring p_dnp = 1

**Defcon-Floor Tilt**:
Research solver score for DEF and MID: Gameweek Projection xP plus `xp_defcon` (Defcon counted twice). GKP and FWD stay on vanilla xP. Frozen before Realized Points are inspected.
_Avoid_: Defcon-only ranking, consistency, hard pool filter

**Attack-Ceiling Tilt**:
Research solver score for DEF and MID: Gameweek Projection xP minus `xp_defcon` (Defcon stripped). Goals, assists, and clean sheets unchanged. GKP and FWD stay on vanilla xP. Frozen before Realized Points are inspected.
_Avoid_: high ceiling, ignoring clean sheets, FWD Defcon strip

**Mix**:
Unordered set of 1–5 Players scored as one bundle: sum Price, each Gameweek Projection in the Planning Horizon, and horizon total. Mix vs Mix requires the same size (1 vs 1, 2 vs 2, 3 vs 3). Same position is not required. A Player occupies at most one Mix. View-only: a Mix does not Force Keep or Force Ban. Not a Transfer Plan, not a legal 15. Not drawn in Explorer (ADR 0027).
_Avoid_: combo, package, alternative 15, Differentials Ranking (retired), solver squad, Plan this Mix, same Player in both Mixes, Mix order, Re-solve from Mix, live Mix panel, Component Profile as Mix

**Mix Member**:
A Player occupying Mix A or Mix B, never both. Distinct from highlighting a Player in Explorer and from a Dream Team badge.
_Avoid_: selected player, overlapping Mix occupancy, Dream Team

**Research Note**:
Durable human-readable analysis under `docs/research/<topic-slug>/` (note + companion CSV/HTML in that folder). Archive by moving the whole folder to `docs/archive/<topic-slug>/`.
_Avoid_: Scratch investigation, dated filename

**Updated**:
Last revision timestamp for a Research Note, formatted as ISO 8601 with timezone.
_Avoid_: Data stamp, duplicate Last update field

**Data Stamp**:
Freshness cutoff for source or dataset evidence used by a Research Note.
_Avoid_: Updated timestamp, publication date when evidence cutoff differs

**Source Synthesis**:
Direct summary of external source claims without upgrading them to independently validated facts.
_Avoid_: Project interpretation, verified finding

**Project Interpretation**:
Project-specific translation of findings into conditional decision rules, kept separate from Source Synthesis.
_Avoid_: Source claim, independent validation

**Research Source Directory**:
Research Note mapping related source pages to child notes, freshness, scope, and source gaps; not substitute for child evidence.
_Avoid_: Merged research report, complete source transcription

**Defensive Composite Score (DCS)**:
A 0–100 ranking of a Defensive Rotation Set: 60% opportunity-cost-adjusted rotated expected points plus 40% fixture-risk (zero-difficult weeks, rotated FDR, schedule correlation). Live research ranking uses Prior-Season Dual-Vector Seed effective FDR (`defence_multiplier × 3`).
_Avoid_: RQI, OC-RQI, Rotation Quality Index

**Defensive Rotation Set**:
A goalkeeper pair, five-defender set, or seven-asset backline ranked by DCS. Distinct from the Canonical Preseason Chip Path 15-man squad (including its keepers).
_Avoid_: GKP pick (ambiguous vs squad keepers), the defensive squad, RQI pair

**Club Occupancy**:
Five Club slots filling a five-defender Defensive Rotation Set. A multiset: one Club may occupy 1–3 slots, so distinct Club count is 2–5. Fixture difficulty of the occupancy is a Club-fixture property; swapping Players of the same Club does not change it.
_Avoid_: team combination, team combo, club set (distinct Clubs only), player 5-tuple

**Opportunity-Cost Adjusted Score (OC-Score)**:
Weekly rotated expected points minus the outfield shadow price $\gamma$ times spend above the position floor (GKP £8.5m, DEF £20.0m, backline £28.5m). Points factor inside DCS, not a separate ranking metric.
_Avoid_: OC-RQI, net value, RQI points term

**Canonical Preseason Chip Path**:
Live GW1–6 research plan: Bench Boost GW1, locked transfers GW1–3, Wildcard GW4, roll GW5 free transfer, enter GW6 with four banked Free Transfers. Scored on Prior-Season Dual-Vector Seed. Stage 3 publishes this path only. 15-man keepers are a MILP squad pick, not a DCS pair. Path identity is `gw1-6_wc4_summary.csv` `total_6gw_xp`, not a numeric snapshot.
_Avoid_: S13, 16-scenario matrix, Chip Exploration Matrix, BB2 + TC3 + WC4 as current optimum, First-Half Chip Path, Operational First-Half Plan, FDR-xP Canonical, treating xP literals as path identity

**First-Half Chip Path**:
Sibling GW1–19 research plan under `docs/archive/gw1-19-first-half-chip-path/`. Bench Boost GW1; two published Wildcard calendars (GW3 and GW4); Free Hit and Triple Captain forced in any week except GW1 and the Wildcard week; pre-WC and Wildcard 15s skip the Free Hit week in their objective; post-WC greedy Free Transfers, zero hits; greenfield Draft 15. Same Prior-Season Dual-Vector Seed as Canonical. Headline metric = undiscounted Total xP. Does not replace Canonical chip calendar (no FH/TC in Stage 3; horizon stays GW1–6).
_Avoid_: Canonical Preseason Chip Path, Operational First-Half Plan, S13, spending Set 2 chips before GW20, writing Dual-Vector Strength into production builder

**Operational First-Half Plan**:
Locked user GW1–19 playbook under `docs/archive/gw1-19-operational-plan/`. Same pre-WC 15 as Canonical and First-Half WC4; First-Half Wildcard rebuild 15; chips BB1, WC4, FH12, TC17; bank-state Free Transfer hurdles; frozen XI (no greedy FT CSV). FH12 15 rebuild at deadline. Path identity is `operational_summary.csv` `frozen_19gw_xi_xp`, not First-Half `total_19gw_xp` or Canonical `total_6gw_xp`.
_Avoid_: Canonical Preseason Chip Path, First-Half Chip Path, treating `first_half_transfers.csv` as this playbook, DCS keepers as the owned pair

**Set-Piece Hierarchy**:
Ordered ranking of designated set-piece takers (corners left/right, direct free-kicks, indirect free-kicks, penalties) per Club.
_Avoid_: Set-piece list, dead-ball taker (ambiguous)

**Inswinging Corner Preference**:
Tactical distribution of left-footed vs right-footed corner delivery from respective flanks (2025/26 Premier League meta: 83% inswingers).
_Avoid_: Corner curve, foot preference

**Set-Play Target xG**:
Non-penalty expected goals generated from set-piece deliveries for box aerial targets and first contacts.
_Avoid_: Set-piece goal threat, header xG

**Set-Piece Net Swing**:
Club-level goal differential between non-penalty dead-ball goals scored and conceded, driven by specialized set-piece coaching staff.
_Avoid_: Set-piece differential, dead-ball swing

