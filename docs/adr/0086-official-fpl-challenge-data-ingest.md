# 0086 — Official FPL Challenge Data Ingest & Audited Historical Backfill

**Status**: Accepted (2026-12-28)

**Amends**: [ADR 0032](0032-live-season-pin-official-only.md) (expands Live Season Pin Official raw/processed corpus to include Official FPL Challenge API alongside Main FPL; keeps raw JSON + processed parquet parity and hash-gated git commits).

**Preserves**: [ADR 0004](0004-cross-season-player-code-mapping.md) (immutable `code` join), [ADR 0069](0069-annual-rolling-validation-and-dual-tier-promotion.md) (`2026-27` sealed), [ADR 0080](0080-champion-glm-def-l10-sup-k8.md).

---

## Context

- Main FPL API (`fantasy.premierleague.com/api`) omits shot counts, shots on target, big chances, key passes, dribbles, pass counts, and DefCon sub-components.
- Official FPL Challenge API (`fplchallenge.premierleague.com/api`) publicly exposes 26 populated per-match Opta metrics via `bootstrap-static/` and `element-summary/{id}/`.
- FPL Draft API (`draft.premierleague.com/api`) checked and excluded: only exposes `clearances_blocks_interceptions`, `recoveries`, and `tackles` (strict subset of FPL Challenge).
- Player IDs diverge between Main FPL and FPL Challenge (~616/691 match on `id`; 691/691 match on immutable `code`).
- Historical `2024-25` (`S-2`) and `2025-26` (`S-1`) have no public FPL Challenge JSON archive. Parity audit on `2026-27 GW1` (310/310 active players) comparing Official FPL Challenge vs `olbauday/FPL-Core-Insights`:
  - **PASS (99.7%–100.0% exact match):** `total_shots` (100.0%), `shots_on_target` (100.0%), `key_passes` ← `chances_created` (99.7%, r=0.9984), `clearances_blocks_interceptions` ← `clearances+blocks+interceptions` (100.0%), `interceptions` (100.0%), `recoveries` (100.0%), `fouls` ← `fouls_committed` (100.0%), `fouls_won` ← `was_fouled` (100.0%).
  - **FAIL (excluded from backfill):** `dribbles` (`successful_dribbles` = 0 in GW1), `tackles` / `successful_tackles` (definition mismatch), `completed_passes` (`accurate_passes` 93.5% exact, ~5.6% drift).

---

## Decision

1. **Ingest:** `commands/refresh_data.py` fetches Official FPL Challenge `bootstrap-static/` and `element-summary/{id}/` with strict equal priority to Main FPL under `--official-only` (`--skip-challenge` explicit override); non-`--official-only` local refreshes warn and continue on outage.
2. **Join & schema:** Merge 26 populated Challenge per-match columns directly into `player_performances.parquet` via immutable `code` + `(player_id, fixture_id)`. Keep `OFFICIAL_PROCESSED_FILES` unchanged.
3. **Raw pinning (Option 1 — keep both):** Pin `challenge_bootstrap_static.json` and `challenge_element_summary_<id>.json` in `data/archive/<season>/raw/` alongside Main FPL raw JSONs; include both in `is_official_raw_filename()` and `official_content_hash`. Prune stale `challenge_element_summary_<id>.json` in `prune_stale_element_summaries()`. (`.git` cost ~5–8 MB compressed/season; keeps archive self-contained and rebuildable.)
4. **Feature Contract:** Append 18 count-based Challenge metrics to `features/builder.py` `EVENT_RATE_MAP` (missing historical columns default to `0.0`).
5. **One-time audited backfill (`2024-25`, `2025-26`):** `commands/backfill_challenge_stats.py` populates strictly the 8 parity-verified columns into frozen `data/archive/2024-25/processed/player_performances.parquet` and `data/archive/2025-26/processed/player_performances.parquet` from `olbauday/FPL-Core-Insights` (cached locally in gitignored `data/external/fpl-core-insights/<season>/`). Unaligned/drifted columns (`dribbles`, `tackles`, `successful_tackles`, `completed_passes`, etc.) populate strictly from Official FPL Challenge `2026-27+`.

---

## Consequences

- `2026-27+` captures full Official Main FPL + FPL Challenge match stats and raw JSONs on every `refresh_data` run (`--official-only` fails loudly if either endpoint is incomplete).
- `S-1` (`2025-26`) and `S-2` (`2024-25`) support leakage-free backtesting on the 8 parity-verified shot/creation/DefCon columns with zero train-vs-live definition drift.
- Stub fields (`tackled`, `outside_box_shots_on_target`, all zeros in `2026-27 GW1`) stay excluded from `CHALLENGE_PERF_COLS` for now; keeping raw JSON allows retroactive extraction later if FPL populates them.
- `update-fpl-site.yml` runs `refresh_data --official-only` automatically every ~6h for live Site projections with `contents: read`.
- `.github/workflows/pin-live-season.yml` runs weekly (Tuesday 06:00 UTC + `workflow_dispatch`) and pushes `data/archive/<LIVE_SEASON>/` to orphan branch `live-season-pin` whenever `official_content_hash` changes, preventing loss before the summer API reset while keeping `main` clean until the single season-end freeze PR (`git checkout origin/live-season-pin -- data/archive/<season>`).
