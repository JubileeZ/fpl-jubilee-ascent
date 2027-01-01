# Glossary — FPL Players, Squads, Chips & Data Provenance

### FPL players, squads, and chips

**User Squad**:
The user's specific 15-player Fantasy Premier League squad. Keyed by `entry_id`. Not a Season Archive or Live Season Pin object.
_Avoid_: Manager team, FPL team, team, manager_id, committing picks or `me.json` to git

**Club**:
A real-world Premier League club (e.g. Arsenal, Liverpool). Keyed by `team_id` or `club_id`. Maps to `team` in the FPL API.
_Avoid_: Team (in domain model context)

**Position**:
A player's general pitch role (Goalkeeper, Defender, Midfielder, Forward). Maps to `element_type` in the FPL API.
_Avoid_: position (used as lineup index)

**Lineup Index**:
The squad slot/lineup position within the User Squad (integer 1 to 15, e.g. starting GK is 1, bench GK is 12). Maps to `position` in the FPL `/my-team/` endpoint picks.
_Avoid_: position_id, player position

**Starting Shape**:
DEF–MID–FWD counts in one Gameweek's starting XI (always 1 GKP). Legal bounds: 3–5 DEF, 2–5 MID, 1–3 FWD. A per-Gameweek lineup property. Distinct from the 15, which is always 2 GKP / 5 DEF / 5 MID / 3 FWD.
_Avoid_: formation (season-long), squad structure, 15 shape

**Player**:
A Premier League footballer available for selection. Maps to `element` in the FPL API.
_Avoid_: Element, asset

**Price**:
A Player's current FPL purchase value in £m.
_Avoid_: cost, now_cost, value, Selling Price, ITB

**Selling Price**:
FPL sell-back value of an owned Player. Distinct from Price.
_Avoid_: Price, cost, now_cost, value, purchase price

**Launch Price**:
A **Player**'s initial Official FPL price when added to the season (`now_cost - cost_change_start`, in £m). Used by **Dream Team** `Season So Far` under `Start of Season` price basis. Distinct from current **Price** and **Selling Price**.
_Avoid_: GW1 price (for mid-season signings), current Price, Selling Price

**Chip Set**:
One of two identical chip inventories per season. Set 1 is GW1–19 and expires unused at the GW19 deadline. Set 2 is GW20–38 and is a fresh inventory; spending a Set 1 chip does not consume the Set 2 copy.
_Avoid_: season chips, one BB per season, carrying unused Set 1 chips into GW20

**Available Chip**:
A chip still unspent in one Chip Set. Booked Chip and Enabled Chip are offered per Chip Set, not once per season. On a Planning Horizon that includes both GW19 and GW20, Set 1 and Set 2 copies of the same chip are two Available Chips if unspent. Preseason / no User Squad: all Set 1 chips are available.
_Avoid_: enabling a spent chip, treating Set 1 spend as blocking Set 2, one BB toggle across a GW19/GW20 straddle

**Booked Chip**:
A chip forced on one specific gameweek in the Planning Horizon, chosen from Available Chips. That gameweek must belong to the Chip Set of that Available Chip. At most one chip per gameweek. Distinct from Enabled Chip.
_Avoid_: Enabled Chip, Canonical chip path, playing two chips in one gameweek

**Enabled Chip**:
A chip the user intends to play once in this Planning Horizon without pinning the week, chosen from Available Chips. The solver must place it on a gameweek in that Chip Set that has no Booked Chip. Default is none enabled; the solver does not invent chips. Enabling Set 1 BB and Set 2 BB is two Enabled Chips.
_Avoid_: Booked Chip, optional chip, enabling all four by default, Canonical chip path, one BB for a straddle horizon

**Hit**:
A paid transfer beyond the Free Transfer Bank. Official cost is 4 points per paid transfer (solver `hit_cost` default). Live Transfer Plan allows Hits (`weekly_hit_limit` 1). Distinct from spending banked Free Transfers.
_Avoid_: minus, treating any transfer as a Hit, forbidding live Hits as the default, treating a Hit recommendation as xP overprediction without Champion Signed Bias vs Realized Points

**Free Transfer Bank**:
Unused Free Transfers held, cap 5. One new Free Transfer accrues each Gameweek. Spending the bank is not a Hit. Wildcard and Free Hit preserve carried bank unchanged (`ft_used = 0`, `ft_after = ft`; no `+1` accrual; pre-chip open-GW transfers refunded on activation; raw `WC` swaps stay in `transfer_count`).
_Avoid_: Hit, unlimited transfers, requiring the weekly Free Transfer to be spent, ITB, deducting FTs or adding `+1` on WC/FH, wiping active WC/FH bank when `limit=null`

**ITB**:
Unused cash of the User Squad in £m (official "in the bank"). Squad What-If ITB = current ITB + Selling Prices of Players out − Prices of Players in. Distinct from Free Transfer Bank.
_Avoid_: Free Transfer Bank, Price sum, remaining budget, bank (ambiguous)

### Data and provenance

**Raw Cache**:
Raw JSON responses from the FPL API stored in `data/raw/`. Live working copy; not git-tracked.
_Avoid_: Cache, historical data, Season Archive

**Season Archive**:
Git-tracked Official FPL capture (Main FPL + Official FPL Challenge raw JSON and core processed parquet: clubs, players, fixtures, gameweeks, player_performances, price_history) for one season-year under `data/archive/<YYYY-YY>/`. Completed seasons frozen (except ADR 0086 one-time audited 8-column backfill into `2024-25` and `2025-26`). Live season is the Live Season Pin.
_Avoid_: gitignoring archive, committing live Raw Cache, User Squad / `me.json` / `my_team_*` / `user_*` in archive, parquet-only pin, treating vaastav live pull as the archive method

**Live Season Pin**:
The live season-year Season Archive folder. Mutating Official FPL capture (Main FPL + Official FPL Challenge), including unfinished Gameweeks. Disk pin on every refresh. Git commit only when canonical Official FPL content hash moves. Refresh does not git commit.
_Avoid_: deadline-only git cadence, auto-commit from ingest, per-Gameweek duplicate raw trees, Git LFS/DVC for this corpus, machine-sync of User Squad via git

**Operational Dataset**:
Production Player, Club, Fixture, and performance tables. Official Main FPL and Official FPL Challenge API responses plus Season Archives of those responses (including ADR 0086 audited 8-column backfill for `2024-25`/`2025-26`). Live Official tables under `data/processed` must match Live Season Pin Official tables after resolve; User Squad excluded from that match.
_Avoid_: Dual-Source websites, FBref, Understat, live vaastav pull, editorial XI as Feature Contract input, leftover `data/processed` Official tables that disagree with the Live Season Pin

**Research-Only Evidence**:
Third-party or editorial numbers allowed in a Research Note. May justify a frozen constant. Must not feed Feature Contract, Raw Cache, Season Archive ingest, or Model Champion inputs (except ADR 0086 one-time parity-verified backfill).
_Avoid_: FBref client in production, Understat parquet as Event Rates, Dual-Source scrape as xMins

**Player Code Mapping**:
The cross-season identity resolution technique that links transient annual FPL element `id` values across seasons (and between Main FPL and FPL Challenge APIs) using the immutable FPL `code` field (with name/position fallback).
_Avoid_: ID matching, element_id join

**Availability Snapshot**:
A time-stamped record of Player availability captured before a Gameweek deadline. Used to evaluate Availability and xMins without future-information leakage. Deadline replay after Live Season Pin git work; not the mutating pin.
_Avoid_: Current status, injury history, Live Season Pin as the deadline snapshot

**External Projection Archive**:
Gitignored local directory `data/external/<provider>/<season>/` (default `data/external/solio/<season>/`) storing timestamped copies of user-supplied Layer 2 external projection CSVs for offline diagnostics. Strictly outside `Season Archive` (`data/archive/`) and `Operational Dataset`; never committed to git.
_Avoid_: Storing third-party CSVs in `data/archive/`, committing external provider files, discarding external CSVs after one solve

**Operational Data Space**:
The strictly bounded input data universe available to candidate projection models. Defined as the union of pre-match target Gameweek features $\mathcal{F}_g$ (`features.<col>`) emitted by `build_features()` and pre-deadline fixture performance history $\mathcal{H}_{<g}$ (`history.<col>`) emitted by `completed_performance_rows()` from `player_performances.parquet` (including Official FPL Challenge per-match columns). Candidate hypotheses must derive strictly from this space.
_Avoid_: External data feeds, untracked covariates, live streaming telemetry

**Forbidden Telemetry**:
Data fields and event streams explicitly unobserved in the Operational Data Space and forbidden in candidate proposals: player tracking/spatial XY coordinates, sprint speeds, spatial pass completion maps (scalar per-match pass counts from Official FPL Challenge are permitted), aerial duel rates, team possession %, PPDA, betting market odds/spreads, weather conditions, referee statistics, and minute-level live event feeds. Proposals requiring forbidden telemetry are blocked at ingestion.
_Avoid_: Hallucinated inputs, bookmaker spreads, tempo telemetry

**Causal Historical Derivation**:
Mathematical transformation (e.g. exponential moving average, Empirical Bayes shrinkage, Leave-One-Out club sums) computed strictly over pre-deadline performance history $\mathcal{H}_{<g}$ without external or future leakage. Permitted in candidate proposals when base primitives belong to `history.<col>`.
_Avoid_: Leaked future statistics, post-deadline actuals, ungrounded external rates

**Empirical Admission**:
Non-synthetic causal origin and independent settlement admission (`mode="empirical"`) gated across two distinct tracks — `Development Mirror` and `Prospective Receipt` — replacing `synthetic`-only gating while keeping `mode="synthetic"` strictly as regression/negative controls (`#178`).
_Avoid_: Admitting offline diagnostics as empirical capability, relaxing `synthetic`-only checks by hash match alone

**Development Mirror**:
Historical reconstruction (`Randdalf/fplcache` `<= 24h` pre-deadline `.json.xz` `8h` target / `24h` cap + `vaastav/Fantasy-Premier-League` for `2025-26`/`2024-25`, or `Randdalf/fplcache` + official settled FPL outcomes for active `S`) carrying explicit `disclosed_limitations` (late <24h news lag; `Randdalf/fplcache` credited per ADR 0069). Two-part boundary (`#188`, `ADR 0069`): `S-1`/`S-2` finalist qualification (`GW1–38` Season Archive, `< gw` `model.fit()`, `position_id != 5`) + admitted `2025-26 GW1..7` / `2024-25 GW1..1` mirror `Partial Prefix` parity (`#189`); active `S` mandates strict `Randdalf/fplcache` `<= 24h` across `GW1–38`.
_Avoid_: Terminal post-season bootstrap as point-in-time, undocumented mirror staleness, omitting `Randdalf/fplcache` credit, treating `Partial Prefix` mirror as standalone full-season promotion authority

**Prospective Receipt**:
Optional manual local pre-deadline Official capture (`2h` target / `6h` cap) paired with `+24h` `data_checked=True` settlement. Not required for `GW1–38` validation under ADR 0069 (`Randdalf/fplcache` `<= 24h` is canonical base).
_Avoid_: Requiring unattended `-30m` cron automation to score confirmation checkpoints

**Partial Prefix**:
Contiguous empirical development slice (`1..k` starting from locked GW1) used only for bounded vertical verification before full `1..38` acquisition completes; explicitly disallowed for full-season readiness or finalist promotion claims.
_Avoid_: Skipping missing/stale intermediate GWs, claiming full-season Dev parity from a prefix

**Season Lifecycle**:
Versioned assignment of seasons to prior seed, Historical Filter (`S-2`), Development (`S-1`), and quarantined Active Validation (`S`) roles. [Current season assignments](../../config/season_lifecycle.json) · [Rollover and firewall](../adr/0069-annual-rolling-validation-and-dual-tier-promotion.md#decisions).
_Avoid_: Hardcoded `2023-24`/`2024-25`/`2025-26`/`2026-27` tuples, implicit year rollover, training/tuning on active `S`

