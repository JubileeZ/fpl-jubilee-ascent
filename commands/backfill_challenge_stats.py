"""One-time audited backfill of 8 parity-verified match stats into 2024-25 / 2025-26 (ADR 0086)."""

from __future__ import annotations

import argparse
import logging
import re
from pathlib import Path

import httpx
import pandas as pd

from clients.env_loader import configure_utf8_stdio
from features.expected_role_prior import LIVE_SEASON

configure_utf8_stdio()
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ALLOWED_SEASONS = ("2024-25", "2025-26")
RAW_GITHUB_BASE = "https://raw.githubusercontent.com/olbauday/FPL-Core-Insights/main"

# Strictly the 8 columns passing >=99.7% exact match parity on 2026-27 GW1 (ADR 0086).
PARITY_VERIFIED_COLS: tuple[str, ...] = (
    "total_shots",
    "shots_on_target",
    "key_passes",
    "clearances_blocks_interceptions",
    "interceptions",
    "recoveries",
    "fouls",
    "fouls_won",
)

_SEASON_PATH_TEMPLATES: dict[str, str] = {
    "2025-26": "data/2025-2026/By%20Gameweek/GW{gw}/playermatchstats.csv",
    "2024-25": "data/2024-2025/playermatchstats/GW{gw}/playermatchstats.csv",
}

_SEASON_PREFIXES: dict[str, str] = {
    "2025-26": "25-26-prem-",
    "2024-25": "24-25-prem-",
}

# Explicit slug -> official FPL clubs.parquet name overrides.
_SLUG_ALIASES: dict[str, str] = {
    "afc-bournemouth": "Bournemouth",
    "arsenal": "Arsenal",
    "aston-villa": "Aston Villa",
    "bournemouth": "Bournemouth",
    "brentford": "Brentford",
    "brighton": "Brighton",
    "brighton-and-hove-albion": "Brighton",
    "brighton-hove-albion": "Brighton",
    "burnley": "Burnley",
    "chelsea": "Chelsea",
    "crystal-palace": "Crystal Palace",
    "everton": "Everton",
    "fulham": "Fulham",
    "ipswich": "Ipswich",
    "ipswich-town": "Ipswich",
    "leeds": "Leeds",
    "leeds-united": "Leeds",
    "leicester": "Leicester",
    "leicester-city": "Leicester",
    "liverpool": "Liverpool",
    "man-city": "Man City",
    "man-utd": "Man Utd",
    "manchester-city": "Man City",
    "manchester-united": "Man Utd",
    "newcastle": "Newcastle",
    "newcastle-united": "Newcastle",
    "nottm-forest": "Nott'm Forest",
    "nottingham-forest": "Nott'm Forest",
    "southampton": "Southampton",
    "spurs": "Spurs",
    "sunderland": "Sunderland",
    "tottenham": "Spurs",
    "tottenham-hotspur": "Spurs",
    "west-ham": "West Ham",
    "west-ham-united": "West Ham",
    "wolverhampton-wanderers": "Wolves",
    "wolves": "Wolves",
}


def _normalize_slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _resolve_club_id(slug: str, clubs_by_name: dict[str, int]) -> int:
    norm = _normalize_slug(slug)
    alias = _SLUG_ALIASES.get(norm)
    if alias and alias in clubs_by_name:
        return clubs_by_name[alias]
    for name, cid in clubs_by_name.items():
        if _normalize_slug(name) == norm:
            return cid
    raise ValueError(f"Unmapped club slug in Core-Insights match_id: {slug!r}")


def _fetch_gw_csvs(season: str, cache_dir: Path, *, refresh: bool = False) -> list[tuple[int, Path]]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    template = _SEASON_PATH_TEMPLATES[season]
    paths: list[tuple[int, Path]] = []
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        for gw in range(1, 39):
            local_path = cache_dir / f"gw{gw:02d}_playermatchstats.csv"
            if refresh or not local_path.is_file():
                url = f"{RAW_GITHUB_BASE}/{template.format(gw=gw)}"
                resp = client.get(url)
                resp.raise_for_status()
                local_path.write_text(resp.text, encoding="utf-8")
            paths.append((gw, local_path))
    return paths


def _build_fixture_lookup(
    fixtures: pd.DataFrame,
) -> tuple[dict[tuple[int, int, int], int], dict[tuple[int, int], int]]:
    by_gw_teams: dict[tuple[int, int, int], int] = {}
    by_teams: dict[tuple[int, int], int] = {}
    for row in fixtures.itertuples(index=False):
        fid = int(row.id)
        gw = int(row.gameweek_id)
        hc = int(row.home_club_id)
        ac = int(row.away_club_id)
        by_gw_teams[(gw, hc, ac)] = fid
        by_teams[(hc, ac)] = fid
    return by_gw_teams, by_teams


def _extract_backfill_frame(
    season: str,
    gw_csvs: list[tuple[int, Path]],
    clubs: pd.DataFrame,
    fixtures: pd.DataFrame,
) -> pd.DataFrame:
    prefix = _SEASON_PREFIXES[season]
    clubs_by_name = {str(r.name): int(r.id) for r in clubs.itertuples(index=False)}
    by_gw_teams, by_teams = _build_fixture_lookup(fixtures)

    frames: list[pd.DataFrame] = []
    unmapped_slugs: set[str] = set()
    for gw, path in gw_csvs:
        df = pd.read_csv(path)
        if df.empty:
            continue
        df = df[df["match_id"].astype(str).str.startswith(prefix)].copy()
        if df.empty:
            continue

        fixture_ids: list[int] = []
        for mid in df["match_id"].astype(str):
            rest = mid.removeprefix(prefix)
            if "-vs-" not in rest:
                unmapped_slugs.add(mid)
                fixture_ids.append(-1)
                continue
            home_slug, away_slug = rest.split("-vs-", 1)
            hc = _resolve_club_id(home_slug, clubs_by_name)
            ac = _resolve_club_id(away_slug, clubs_by_name)
            fid = by_gw_teams.get((gw, hc, ac)) or by_teams.get((hc, ac))
            if fid is None:
                unmapped_slugs.add(mid)
                fixture_ids.append(-1)
            else:
                fixture_ids.append(fid)

        out = pd.DataFrame(
            {
                "player_id": pd.to_numeric(df["player_id"], errors="coerce").fillna(-1).astype(int),
                "fixture_id": fixture_ids,
                "total_shots": pd.to_numeric(df["total_shots"], errors="coerce").fillna(0.0),
                "shots_on_target": pd.to_numeric(df["shots_on_target"], errors="coerce").fillna(0.0),
                "key_passes": pd.to_numeric(df["chances_created"], errors="coerce").fillna(0.0),
                "clearances_blocks_interceptions": (
                    pd.to_numeric(df["clearances"], errors="coerce").fillna(0.0)
                    + pd.to_numeric(df["blocks"], errors="coerce").fillna(0.0)
                    + pd.to_numeric(df["interceptions"], errors="coerce").fillna(0.0)
                ),
                "interceptions": pd.to_numeric(df["interceptions"], errors="coerce").fillna(0.0),
                "recoveries": pd.to_numeric(df["recoveries"], errors="coerce").fillna(0.0),
                "fouls": pd.to_numeric(df["fouls_committed"], errors="coerce").fillna(0.0),
                "fouls_won": pd.to_numeric(df["was_fouled"], errors="coerce").fillna(0.0),
            }
        )
        frames.append(out)

    if unmapped_slugs:
        raise ValueError(f"{season}: unmapped PL match_id slugs: {sorted(unmapped_slugs)[:10]}")
    if not frames:
        raise ValueError(f"{season}: no PL rows extracted from Core-Insights CSVs")

    combined = pd.concat(frames, ignore_index=True)
    combined = combined[combined["player_id"] > 0]
    return combined.drop_duplicates(subset=["player_id", "fixture_id"], keep="last").reset_index(drop=True)


def backfill_season(season: str, *, archive_root: Path | None = None, external_root: Path | None = None, refresh: bool = False) -> dict[str, object]:
    if season not in ALLOWED_SEASONS or season == LIVE_SEASON:
        raise ValueError(f"Backfill only permitted for {ALLOWED_SEASONS}; refused {season!r}.")
    arch_dir = (archive_root or (PROJECT_ROOT / "data" / "archive")) / season / "processed"
    cache_dir = (external_root or (PROJECT_ROOT / "data" / "external")) / "fpl-core-insights" / season

    perf_path = arch_dir / "player_performances.parquet"
    clubs = pd.read_parquet(arch_dir / "clubs.parquet")
    fixtures = pd.read_parquet(arch_dir / "fixtures.parquet")
    perf = pd.read_parquet(perf_path)

    gw_csvs = _fetch_gw_csvs(season, cache_dir, refresh=refresh)
    backfill = _extract_backfill_frame(season, gw_csvs, clubs, fixtures)

    orig_len = len(perf)
    orig_keys = perf[["player_id", "fixture_id"]].copy()

    # Drop prior copies of parity-verified columns so re-runs are idempotent.
    perf = perf.drop(columns=[c for c in PARITY_VERIFIED_COLS if c in perf.columns])
    backfill = backfill.assign(_matched=1)
    merged = perf.merge(backfill, on=["player_id", "fixture_id"], how="left")

    assert len(merged) == orig_len, f"{season}: row count changed {orig_len} -> {len(merged)}"
    assert (merged[["player_id", "fixture_id"]].to_numpy() == orig_keys.to_numpy()).all()

    mins = pd.to_numeric(merged["minutes"], errors="coerce").fillna(0.0)
    active_mask = mins > 0
    matched_active = int((merged.loc[active_mask, "_matched"] == 1).sum())
    total_active = int(active_mask.sum())
    coverage = matched_active / total_active if total_active else 0.0
    merged = merged.drop(columns=["_matched"])

    for col in PARITY_VERIFIED_COLS:
        merged[col] = pd.to_numeric(merged[col], errors="coerce").fillna(0).astype(int)

    merged.to_parquet(perf_path, index=False)
    stats = {
        "season": season,
        "rows": orig_len,
        "matched_active": matched_active,
        "total_active": total_active,
        "active_coverage": round(coverage, 4),
        "sums": {col: int(merged[col].sum()) for col in PARITY_VERIFIED_COLS},
    }
    logger.info(f"Backfilled {season}: {stats}")
    if coverage < 0.95:
        raise RuntimeError(f"{season}: active-row coverage {coverage:.2%} < 95%")
    return stats


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Backfill 8 parity-verified stats into 2024-25 or 2025-26 archive.")
    parser.add_argument("--season", required=True, choices=ALLOWED_SEASONS)
    parser.add_argument("--refresh", action="store_true", help="Re-download CSVs from GitHub even if cached.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    backfill_season(args.season, refresh=args.refresh)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
