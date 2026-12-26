# Glossary — Scoring, Projections, Participation & Minutes

### Scoring and projections

**Projection**:
A per-player per-gameweek expected points (xP) and expected minutes (xMins) estimate produced by a model. Solver projections aggregate all Fixture Projections in the gameweek.
_Avoid_: xP output, prediction, score

**Fixture Projection**:
A per-player per-fixture expected points and minutes estimate. Canonical model output grain; retains fixture identity for double gameweeks.
_Avoid_: fixture score

**Club Fixture**:
Full-time Fixture (`finished=true` or `finished_provisional=true`) while Player registered with participating Club. Training denominator for Participation State and Event Rates; accumulation scope for Underlying Actuals. Excludes fixtures before transfer-in or after transfer-out. Missing history, unstarted fixtures, and in-play fixtures: Incomplete History Rows, not Club Fixtures, not Did Not Play.
_Avoid_: Eligible game, season fixture, padded DNP, this-season fixture at a previous Club, live or future 0-minute history as DNP

**Gameweek Projection**:
A per-player per-gameweek aggregation of one or more Fixture Projections used by the solver and headline evaluation.
_Avoid_: weekly fixture

**Feature Contract**:
The strictly defined schema of engineered inputs passed to any projection model.
_Avoid_: Raw features, model inputs

**Model Adapter**:
A standardized interface that wraps any projection model, accepting a Feature Contract and outputting projections.
_Avoid_: Core model, custom model logic

**Event Component**:
A decomposed scoring input (minutes, goals, assists, clean sheets, goals_conceded, saves, bonus, cards, penalty events) used by a component model to reconstruct a Projection via the FPL scoring matrix, rather than predicting total points directly.
_Avoid_: Feature, sub-stat

**Event Rate**:
A per-90-minutes estimate of how often a Player produces a given Event Component. Feature Contract uses Recency-Weighted Prior Shrinkage on current-club Club Fixtures. After This-Season Evidence, observations and Position-Price shrink target are this season only.
_Avoid_: Per-90 average, rate (ambiguous), Appearance Blend, in-season Prior-Season Seed rates

**Underlying Actuals**:
Realized football production and Opta metrics (Goals, Assists, GI, xG, xA, xGI, Clean Sheets, Goals Conceded, xGC, Defcon Hits, Saves) accumulated season-to-date over completed Club Fixtures as counts, per-90 rates, and per-appearance rates. Distinct from forward-looking xP fantasy projections.
_Avoid_: Projected points, xP actuals, fantasy point actuals, horizon actuals

**Goal Involvement (GI)**:
Raw football event sum of actual goals scored plus actual assists ($\text{Goals} + \text{Assists}$) for Player. Distinct from fantasy points (`xP GI`).
_Avoid_: xP GI, Goal involvement points, fantasy GI

**Expected Goal Involvement (xGI)**:
Raw statistical sum of Opta Expected Goals plus Expected Assists ($xG + xA$). Distinct from fantasy points (`xP GI`).
_Avoid_: xP GI, Expected GI points

**Defcon Hit Rate**:
Percentage of Player appearances ($\text{minutes} > 0$) reaching position-specific defensive contribution threshold ($\ge 10$ actions for DEF, $\ge 12$ for MID/FWD).
_Avoid_: Defcon points, Defcon score, Defcon average

**Defensive Contributions per Appearance**:
Mean Official FPL Defensive Contribution actions across observed completed appearances ($\text{minutes} > 0$). Double Gameweek fixtures count individually. Eligible positions: DEF, MID, FWD. Undefined with zero appearances or incomplete action observations.

**Clean Sheet Rate (CS Rate)**:
Percentage of Player appearances ($\text{minutes} > 0$) earning official FPL clean sheet.
_Avoid_: Clean sheet points, CS odds

**Career Individual Rate**:
Per-90 xG, xA, Defcon, and GK saves from a Player's last completed senior league season. Used only when no usable Prior-Season Seed exists (foreign arrivals, promoted-Club Players, rookies).
_Avoid_: Position-Price Prior, three-season foreign blend, treating any summer transfer as a newcomer

**Destination Team Concede Rate**:
Destination Club's prior-season Premier League goals conceded per game. Supplies the Team Defensive Event λ for Players with no Prior-Season Seed. Clubs with no PL archive use that season's PL league-average concede rate.
_Avoid_: Player-level GC for newcomers, Championship GC as PL λ, opponent xG as the seed

**Position-Price Prior**:
Position × FPL price-band aggregate of Event Rates and Participation State. Cold-Start: from the seed Season Archive. After This-Season Evidence: from this-season Club Fixtures. Shrink target for thin this-season samples.
_Avoid_: Default rate, Career Individual Rate, Expected Role Prior, per-player last season in-season

**Usable Season**:
A FPL season-year whose minutes meet the 450 floor (same as Prior-Season Seed). Research Stage 2 Cold-Start uses only the latest archive season; older FPL years are not blended. Thin or missing latest years are not a seed.
_Avoid_: Dual-floor 50/50 blend, any-minutes season, treating injury season as automatic latest prior

**Research Position Baseline**:
Position-only aggregate Event Rates used by preseason Stage 2 when a Player has no usable Prior-Season Seed and no Career Individual Rate package. Distinct from production Position-Price Prior (position × price band).
_Avoid_: Position-Price Prior, Prior-Season Seed, Career Individual Rate

**Position-Price Fallback Prior**:
Same object as Position-Price Prior when a Player has no usable Prior-Season Seed during Cold-Start.
_Avoid_: Distinct second prior, Research Position Baseline, Career Individual Rate

**Defensive Contribution (Defcon)**:
Official FPL defensive-action count used for two scoring points per qualifying fixture. CBIT (clearances + blocks + interceptions + tackles) for DEF threshold 10. CBIRT (adds recoveries) for MID/FWD threshold 12.
_Avoid_: Tackles, defensive stat, work rate, raw foreign defensive actions

**BPS Bonus Model**:
A statistical or regression model mapping projected Bonus Points System (BPS) totals from event components into expected bonus points (0, 1, 2, or 3).
_Avoid_: Bonus guess, bonus score

**Baseline Non-Scoring BPS**:
Player structural Bonus Points System accumulation per 90 minutes excluding discrete scoring events ($\text{bps} - (24G + 12A + 12\text{CS} + 2\text{Saves})$), capturing pass completion, recoveries, dribbles, key passes, and Opta `influence`. Shrunk toward position mean and added to projected scoring-event BPS (`xbps`) prior to Plackett-Luce bonus allocation.
_Avoid_: Raw total BPS as baseline, double-counting goal/assist/CS BPS, unshrunk cameo BPS/90

**Causal Panel Feature Engine**:
Single expanding-window feature builder computing historical training rows ($g < \text{target\_gw}$) and target prediction rows ($g \ge \text{target\_gw}$) strictly from pre-fixture performance rows (`gameweek_id < g` and `kickoff_time < deadline_g`) in memory without external file reads or terminal player metadata. Guarantees zero train/test skew and zero lookahead leakage.
_Avoid_: Separate training vs. inference feature formulas, reading row $g$ market/transfer columns at $g$, pooling test rows into standardization statistics

**Offset Residual Multiplier**:
Component ML formulation where the Feature Contract's Empirical Bayes shrunk rate serves as the base log-offset prior ($\log \mu_{\text{base}}$) and the ML model predicts a bounded, pool-centered multiplier $\exp(f(X)) \in [c_{\min}, c_{\max}]$ (mean $1.00$ across the active Gameweek pool) on top of that prior.
_Avoid_: Direct unshrunk rate regression, uncentered multipliers that drift global signed bias, relaxing defender xG shrinkage below $K=2400$

**Two-Stage Empirical Bayes GLM**:
An event-level regression fitting a league-wide baseline GLM with a log-minutes offset in Stage 1, and applying Empirical Bayes shrinkage to player-level residuals based on fixture sample size in Stage 2.
_Avoid_: Per-player regression, unregularized OLS

**Defcon Pearson Dispersion**:
A runtime diagnostic measuring the Pearson chi-square statistic on defensive action residuals to dynamically select between Poisson, Negative Binomial, and quasi-Poisson distributions.
_Avoid_: Fixed distribution, arbitrary variance scaling

**Team Defensive Event**:
A model abstraction treating goals conceded and clean sheets as team-level properties of the opponent's expected attack, scaled to individual players via minutes exposure. Cold-Start Players with no Prior-Season Seed take Destination Team Concede Rate as the club λ.
_Avoid_: Per-player goal conceded rate, individual clean sheet rate

**Prior-Season Seed**:
Per-Player Event Rates and Participation State from the latest completed Season Archive for Cold-Start. A summer Club change preserves a usable seed. Replay carries that seed into GW1 and fits only on pre-target current-season rows plus the seed. [Seed boundary](../adr/0026-completed-club-fixtures-state-shrink.md) · [Season-role and replay rules](../adr/0069-annual-rolling-validation-and-dual-tier-promotion.md#decisions) · [Supported season seeds](../testing/archive-testing.md).
_Avoid_: Live Season Pin as seed, in-season prior-year Player minutes, multi-season blend, Expected Role Prior, post-target training rows, unverified native rule mismatches.

**Unseeded Starter Adaptation**:
Dynamic relaxation of prior pseudo-minute shrinkage weights ($K$) for players lacking a prior-season archive seed once starting pitch tenure is established in the current season.
_Avoid_: manual player overrides, bypassing position priors before tenure evidence, unconstrained rate extrapolation

**Calibrated Component Architecture**:
Bottom-up expected points ($xP$) modeling derived from explicit underlying per-90 player skill rates (`per90_xg`, `per90_xa`, `per90_defcon`, `per90_saves`) and projected minutes. Fixture context: **Matchup Share** when this-season Official club xG history exists (rate add-ons; multipliers ×1.0); else Club Strength Vector ratios as `attack_multiplier` / `defence_multiplier`; else neutral ×1.0 (ADR 0037). Modified FDR remains difficulty only.
_Avoid_: Top-down power rating, single composite score xP prediction, raw Modified FDR as attack_multiplier when Matchup Share and Club Strength unavailable

**Official Fixture Difficulty**:
Per-club-fixture integer 1–5 on `team_h_difficulty` / `team_a_difficulty`. Focal-team difficulty. 2026/27: home FDR = opponent `strength_overall_home`; away FDR = opponent `strength_overall_away`. Those `_home`/`_away` fields are your venue, not the opponent's own ground. Not attack/defence blend. Not production xP input.
_Avoid_: Dual-Vector Strength, Club Strength Vector, treating API strength as finer FDR, ARS `strength_overall_away` as Arsenal stronger on the road, Modified FDR

**Modified FDR**:
Official Fixture Difficulty − 0.25 if focal home, + 0.25 if focal away. Feature Contract `difficulty` for Explorer, FDR report, and backtests. Not the production xP scale when Matchup Share or Club Strength apply (ADR 0037).
_Avoid_: Official Fixture Difficulty, Dual-Vector Strength, `attack_multiplier` / `defence_multiplier`, DCS effective FDR (`defence_multiplier × 3`)

**Matchup Share**:
Fixture adjustment to Event Rates based on finished this-season Official Club xG history. Attack uses Player share of Club production, and attack and goals conceded use shrunk opponent deltas. [Formulas, positional priors, and neutral peripherals](../adr/0040-calibrated-matchup-share-shrinkage.md) · [Club Strength and neutral fallbacks](../adr/0037-fdr-fallback-multiplier-neutral.md).
_Avoid_: Dual-Vector Strength, Club Strength Vector ratios as the live in-season path, raw Modified FDR multiplier, Team Poisson λ overlay, unregularized player shares, uncalibrated raw add-ons

**Schedule-Adjusted Club Rating**:
As-of attacking and defensive strength of a Club estimated jointly from completed Club Fixtures so each Club's rating accounts for the strength and venue of opponents faced. Scoped to attacking (`xG`/`xA`) and team defensive (`GC`/`xGC`) context; peripherals (`saves`, `defensive_contribution`, cards) stay neutral per ADR 0040.
_Avoid_: Raw rolling club averages in current Matchup Share, Club Strength Vector, Modified FDR

**Schedule-Adjusted Event Rate**:
A Player's historical per-90 Event Rate for attacking (`xG`/`xA`) or defensive (`GC`/`xGC`) scoring events adjusted for opponent quality faced across completed Club Fixtures, separating underlying Player skill from past schedule difficulty. Peripherals stay neutral per ADR 0040.
_Avoid_: Raw Underlying Actuals, forward-looking Matchup Share adjustments, unadjusted Recency-Weighted Prior Shrinkage

**Club Strength Vector**:
Official API club fields `strength`, `strength_overall_home/away`, `strength_attack_home/away`, `strength_defence_home/away`. Cold-start / no Matchup Share path: attack/defence ratios as multipliers. Live 2026/27 often `strength` null and attack/defence 0 → neutral when Matchup Share also unavailable.
_Avoid_: Dual-Vector Strength, FDR, Elo-style 1000-scale ratings (prior-season archive only), opponent's own home/away form

**Dual-Vector Strength**:
Match-level team attack and opponent defense strength multipliers derived from 10-match rolling non-penalty xG (Team Attack) and xGA (Team Defense) scaled against league averages, falling back to Official Fixture Difficulty only when data is sparse. Research-only; not implemented in production Python; not API Club Strength Vector; not the live Model Champion.
_Avoid_: Static FDR multiplier, single team rating, API `strength_*`, Prior-Season Dual-Vector Seed, `dual_vector_state_hybrid` (retired name), `participation_penalty_hybrid` (retired name)

**Prior-Season Dual-Vector Seed**:
Cold-Start Dual-Vector Strength from the latest archive season: club attack = sum of player `expected_goals` per club-fixture; club defence = that fixture’s `expected_goals_conceded` (one team value, not summed across players); home/away split; scaled to league average. Promoted Clubs use league average. FPL-xG proxy, not npxG. Live research xP for Canonical Preseason Chip Path (Stage 3) and First-Half Chip Path. Also research DCS effective FDR (`defence_multiplier × 3`).
_Avoid_: Dual-Vector Strength (live rolling npxG), Club Strength Vector, Official Fixture Difficulty, FDR-xP Canonical

**Recency-Weighted Prior Shrinkage**:
Feature Contract estimator for Participation State and Event Rates. Recency-weighted current-club Club Fixture observations. Cold-Start: shrink toward Prior-Season Seed else last-season Position-Price. After This-Season Evidence: this-season observations only, shrink toward this-season Position-Price; empty tenure is that pool, not last year's player. Participation State may then apply Trailing Start Window. Per-90 Event Rates use minutes played; Recorded DNP updates state probabilities only. Data-only: finished FPL history, Season Archive seed during Cold-Start, next-GW 0% chance.
_Avoid_: Simple unweighted current-season average, static role rates, Expected Role Prior, Appearance Blend, in-season per-player last season, Watch/Exclude as minutes, padded DNP, Incomplete History Row as DNP

### Participation and minutes

**Appearance Probability**:
$1 - p_{\text{dnp}}$ from the Participation State posterior. Distinct from official `chance_of_playing` (next-GW 0% hard DNP only).
_Avoid_: Injury chance, playing chance, API chance as horizon appearance

**Participation State**:
One mutually exclusive finished Club Fixture outcome for a Player: Did Not Play, Start, or Sub-in. Estimated from actual Club Fixture playing time. State probabilities sum to one and determine conditional minutes and Event Component projections. Product reports xMins from this posterior, not an Expected Role label. May apply Trailing Start Window when streak qualifies.
_Avoid_: Appearance Probability (only whether a Player features), lineup status, Expected Role, Role column as minutes, Incomplete History Row as a state

**Trailing Start Window**:
When the last \(K=3\) current-club Club Fixtures are Starts (any non-Start resets), Feature Contract blends that window's Participation State posterior with the full-tenure posterior at weight \(w=0.90\) toward the window. Data-only; not Expected Role.
_Avoid_: Nailed Starter, Role prior, global prior-strength retune as this rule, Sub-in as still-nailed

**Incomplete History Row**:
`element_summary` history row for Fixture not at full-time (pre-kickoff or in-play). Not Club Fixture. Not Did Not Play.
_Avoid_: Recorded DNP, Sunday not-yet-played as DNP, future 0-minute pad

**Recorded DNP**:
A finished Club Fixture with zero minutes. Did Not Play in Participation State.
_Avoid_: Incomplete History Row, missing history, padded DNP

**This-Season Evidence**:
>=1 this-season completed `player_performances` row in Operational Dataset (`element_summary` on completed Fixture: minutes, starts, or Recorded DNP). Global: single completed row ends Cold-Start for all Players.
_Avoid_: GW1 deadline as the clock, per-player first appearance, fixture listed with no history row, Incomplete History Row as evidence, Expected Role, bootstrap season totals alone

**Cold-Start**:
This-Season Evidence absent. Feature Contract uses Prior-Season Seed else last-season Position-Price. Ends globally when This-Season Evidence appears.
_Avoid_: Preseason as a second clock, Expected Role Prior as minutes seed, hardcoded Position defaults while a Season Archive seed exists, per-player first appearance as the switch

**Minutes if Appearance**:
Expected minutes conditional on an appearance, distinct from Appearance Probability. From the Participation State posterior (Start vs Sub-in). Cold-Start empty tenure: Prior-Season Seed else last-season Position-Price. After This-Season Evidence: this-season Position-Price.
_Avoid_: Average minutes, Expected Role Prior minutes, in-season last-year player minutes

**Availability Override**:
An explicit, source-attributed and time-limited `xmins_cap` when the FPL API has not yet reflected confirmed club information. Production Feature Contract does not apply these caps.
_Avoid_: Expert guess, manual prediction, live `xmins_cap` as default data-only path

**Minutes Cascade**:
Precedence for operational xMins: Layer 3 Injury Guard (Targeted Availability Override and Broad Pool Shield), Layer 2 external CSV or Internal Minutes Baseline, then Layer 1 native Champion. Blank cells inherit lower tiers. [Base model fallback, state scaling, Dashboard/CLI defaults, and pure-Layer-1 validation](../adr/0072-dashboard-minutes-cascade-and-split-backtesting.md#decisions).
_Avoid_: Zeroing unlisted players, single-tier overrides, uncomposable projection sources, saturating `target_to_states` on healthy outfielders

**Internal Minutes Baseline**:
Sparse Layer 2 fallback when an external xMins CSV is absent. `SP_Soft_Shield_M1` supplies goalkeeper allocation and Causal Availability History fixes, with healthy outfielders generally inherited from Layer 1. [Shipped fixes and opt-in ablations](../adr/0073-internal-minutes-baseline-v2-and-causal-availability-history.md#decisions) · [Goalkeeper defaults and handover](../../features/internal_xmins.py) · [Layer 2 qualification](../adr/0074-evaluation-reform-solver-risk-ramp-and-tiered-guards.md#decisions).
_Avoid_: Full-pool `M4` outfield inflation, blind `M2` absence recovery, enabling experimental outfield lifts without both qualification stages.

**Causal Availability History**:
Point-in-time FPL availability timeline used to distinguish documented injury or suspension from tactical benching. [Fields, strict `< target_gw` boundary, cache, and empirical mirrors](../adr/0073-internal-minutes-baseline-v2-and-causal-availability-history.md#decisions).
_Avoid_: Future/terminal `status` leakage, conflating unflagged benchings with injury recovery

**Unavailable GW**:
A completed Club Fixture where causal pre-deadline Causal Availability History recorded `status` in `{'i', 's', 'u', 'n'}` or `chance_of_playing_next_round <= 25`. Excluded from healthy-only start-rate denominators to separate documented unavailability from tactical benching.
_Avoid_: Unflagged 0-minute DNP as unavailable, hindsight injury label, doubtful 75% knock as unavailable

**Downward Overflow Cap**:
Opt-in Layer 2 ablation that trims surplus above 900 outfield minutes per Club Fixture from lower-tenure same-Position stand-ins. [Cap rule, default-off setting, and Track B results](../adr/0073-internal-minutes-baseline-v2-and-causal-availability-history.md#decisions).
_Avoid_: Upward `M4` `890m` club inflation, hard 11-start conservation (`pos_cap_*`), enabling without Q1 Dual-Win proof

**Targeted Availability Override**:
Sparse player-fixture (or symmetric player-gameweek) minute trajectory for injury recovery ramps or tactical rotation; asymmetric Double Gameweeks require fixture-specific grain. Top cascade precedence; scales native participation states ($p_{\text{start}}, p_{\text{sub}}, p_{\text{dnp}}, \text{xmins\_if\_start}, p_{60}$) via `scale_states_to_target` (fallback `target_to_states` when native minutes $< 5.0$).
_Avoid_: Manual points editing, flat 90-minute return assumptions, modifying core model scoring rates, splitting asymmetric Double Gameweeks into shared Gameweek totals

**Availability Evidence Receipt**:
Record of every reviewed Player’s dated, source-backed observations and resulting classification across availability and selection. Review outcomes distinguish resolved findings, no change, and unresolved evidence.
_Avoid_: Treating omitted Players as reviewed, inferring selection from medical clearance

**Deterministic Minutes Compiler**:
Fixed rules mapping resolved availability and selection over time to fixture-specific participation and a Targeted Availability Override where warranted.
_Avoid_: LLM-authored minute estimates, treating tentative return dates as confirmed

**Broad Pool Shield**:
Automated Layer 3 availability overlay for the player pool based on Official FPL news, status, and chance of playing. [Status and return-date rules](../../.agents/skills/transfer-planner/minutes-review.md) · [Soft-curve horizon and native fallback](../adr/0072-dashboard-minutes-cascade-and-split-backtesting.md#decisions) · [Recovery fixes](../adr/0073-internal-minutes-baseline-v2-and-causal-availability-history.md#decisions).
_Avoid_: Point-in-time backtest leakage, searching internet for all 100+ pool injuries, 6-GW hard-zeroing unknown-return knocks or loan flags, overwriting positive Layer 2 steady-state minutes post-return, clamping uncalibrated `soft_curve` multipliers past `step = 5`

**Squad Minutes Audit**:
Pre- and post-solve Layer 3 review of all 15 User Squad Players, including unflagged Players with rotation signals or sharp changes in projected minutes. [Audit signals and Targeted Availability Override workflow](../../.agents/skills/transfer-planner/minutes-review.md).
_Avoid_: Restricting squad checks to FPL API status flags only, trusting stale Layer 2 minutes for dropped starters

**Injury Return Curve**:
Non-linear post-injury participation progression ($0 \to \text{cameo } (15\text{--}30\text{m}) \to \text{managed start } (60\text{--}70\text{m}) \to \text{healthy baseline } (75\text{--}90\text{m})$) calibrated from press conference intel and injury severity. Populates full horizon recovery to overcome multi-week DNP baseline depression.
_Avoid_: Linear ramp, instant 90-minute recovery, leaving post-recovery cells blank for injury-depressed starters

**Horizon Mean-Reversion**:
Exponential decay of multi-week learned start probabilities toward baseline Champion state over planning horizon steps ($h \ge 1$, decay $\gamma = 0.5$). Single-step target gameweek predictions ($h=0$) bit-for-bit identical to Model Champion. Preserves exact total starting mass across all gameweeks. ADR 0053.
_Avoid_: Frozen multi-week DNP, unconstrained horizon broadcast, altering single-step backtests

**Club Starting Mass Conservation**:
Exact physical constraint requiring sum of starting probabilities across all active players in a Club for a given Fixture to equal 11.0 ($\sum_{i \in \text{Club}} p_{\text{start}, i} = 11.0$). Prevents squad-wide start inflation and ensures zero-sum minutes accounting.
_Avoid_: Unconstrained club starts, league-wide only mass scaling, per-player independent thresholds

**Vacancy Redistribution**:
Mechanism reallocating start probability deficit ($\Delta p_{\text{start}}$) of an absent regular starter to eligible club squad-mates subject to individual capacity caps ($p_{\text{start}} \le 0.95$) and tactical formation constraints (1 GKP, 3–5 DEF, 2–5 MID, 1–3 FWD). Backup skill rates shrunk toward club-position mean to prevent cameo rate explosion.
_Avoid_: Naive equal-split redistribution, unconstrained bench inflation, pairwise incumbent displacement (min_04)

**Horizon Start Recovery**:
Multi-week restoration of a sidelined regular starter's $p_{\text{start}}$ back toward their historical baseline over horizon steps $h \ge 1$ via geometric decay ($\lambda = 0.5$), symmetrically unwinding vacancy redistribution on stand-ins.
_Avoid_: Step-function instant return, frozen indefinite absence, uncoordinated teammate minutes

