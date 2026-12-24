# Option A — statistical start persistence

2026-12-24 decision: close Option A. Retain Champion global decay `0.70` for Transfer Planner and Phase 4. Phase 3 retired. Verified tactical persistence unevaluated. Implementation retired. [Git history](https://github.com/JubileeZ/fpl-jubilee-ascent/pull/453).

All three alternatives increased weighted start Brier in both signal groups and worsened combined alert scores in each future band. See [scores](statistical_summary.csv), columns `brier`, `reduction_pct`, `lower`, `upper`. Formal verdict inconclusive. No Dead Lever lock.

Feasibility record, 2025–26 [input manifest](../../../config/dev_mirror_2025_26_manifest.json), baseline commit a8dd1084. Gate 1 PASS for statistical inputs. Gate 2 PASS for unique player-fixture starts and paired scores with exclusions shown by eligible minus paired. Gate 3 BLOCKED for strict replay by schedule and publication gaps. Gate 4 exploratory parity checked to 1e-12 on affected forecasts. Gate 5 BLOCKED for calibrated precision and independent events. New gate policy appeared during replay. Results descriptive only. Gates 6–8 blocked for formal progression.

2025–26 development only. Exploratory Layer 1 comparison against `glm_def_l10_sup_k8`. Closest ledger entry `hdecay_070` applies global decay. Here only signed adjustments matching statistical alerts receive slower decay. No confirmation labels or changes to production. No Historical Filter look.

Use [discovery replay inputs](../../research/transfer-planner-v2/discovery-replay.md#scope-and-limits) before Layer 2. Dated player and club snapshots, reconstructed final fixture schedule and archived past results. Schedule revisions and performance publication delays limit causal interpretation. Current club must match all ten most recent completed club fixtures with known player starts. Unrecorded intermediate transfers remain possible. Earliest eligible origin GW11. Screen through GW38, clipping targets to season end.

- Emerging — at most one start in earlier four and at least four in latest six. Apply slower decay only to positive learned adjustments.
- Declining — at least four starts in earlier six and at most one in latest four. Apply slower decay only to negative learned adjustments.
- Preserve benchmark for other rows and minutes caps. Recover mass-adjusted target with decay 1.0. Check each affected row against Champion at 0.70 before substituting shared rate. Blanks advance offset, doubles supply two fixtures.

Primary diagnostic: `statistical_summary.csv` rows `cohort=alerts,horizon=weighted`. One observation per issuance, player and fixture. Include unchanged alerts. Drop missing realized starts equally across arms. Weighted mean squared probability error against binary starts (Brier, lower, ideal 0), weights 0.85^offset normalized over paired offsets 1–5. Opening, near (1–2), mid (3–5), late (6–9) use equal weights. Relative reduction = 100 × (1 − candidate / benchmark), higher, ideal 100% when benchmark positive.

Exploratory simultaneous intervals (`lower`, `upper`) use 10,000 paired non-wrapping moving-block draws of ten issuance weeks from GW11–37, seed 424, Bonferroni across three rates. Short series, overlapping forecasts and uncalibrated block length limit precision. Start-only diagnostic. No transfer value, minutes or promotion gates evaluated.

Historical results retained. One-off statistical runner removed.
