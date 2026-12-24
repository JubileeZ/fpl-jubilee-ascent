"""Reconstruct the 2025-26 scouting market from local official data."""

from __future__ import annotations

import hashlib
import json
import lzma
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

import pandas as pd

from commands.run_stage_a_and_b import _bootstrap_players_and_clubs
from commands.transfer_scouting import rank_market, recent_roles, role_scenario
from features.availability_snapshots import write_availability_snapshot
from features.builder import attach_external_xmins, build_features, history_before_target
from features.contracts import assert_projection_contract
from features.injury_triage import select_scouting_targets
from features.internal_xmins import build_frozen_internal_minutes_baseline
from models import get_model, resolve_model_or_champion

ROOT = Path(__file__).resolve().parents[1]
SEASON = "2025-26"
PROCESSED = ROOT / "data" / "archive" / SEASON / "processed"
MIRRORS = ROOT / "data" / "reports" / "empirical_mirrors"
MANIFEST = ROOT / "config" / "dev_mirror_2025_26_manifest.json"


def replay_input_manifest() -> dict[str, Any]:
    """Identify the archived inputs and recorded source cutoffs for this replay."""
    inputs = [MANIFEST, ROOT / "config/model_selection.json", ROOT / "uv.lock",
              *sorted(PROCESSED.glob("*.parquet"))]
    origins = _origins(MANIFEST)
    return {
        "season": SEASON,
        "model": resolve_model_or_champion(),
        "input_sha256": {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in inputs},
        "deadlines": [
            {"gw": gw, "deadline_utc": origin["deadline_utc"],
             "source_cutoff_utc": origin["bootstrap"]["capture_upper_utc"],
             "bootstrap_sha256": origin["bootstrap"]["blob_sha256"], "horizon": min(10, 39 - gw)}
            for gw, origin in sorted(origins.items()) if 1 <= gw <= 38
        ],
    }


def protected_market(players: pd.DataFrame) -> set[int]:
    """Return the flagged players already reviewed by the live market triage."""
    scratch = ROOT / ".tmp" / "agent"
    scratch.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="discovery-triage-", dir=scratch) as directory:
        staged = Path(directory)
        players.to_parquet(staged / "players.parquet", index=False)
        triage = select_scouting_targets(staged)
    return {row["id"] for tier in triage["market_flagged_by_tier"].values() for row in tier}


@cache
def _origins(path: Path) -> dict[int, dict[str, Any]]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (manifest["schema_version"], manifest["season"], manifest["track"]) != (2, SEASON, "development_mirror"):
        raise ValueError("Unexpected development mirror manifest")
    return {entry["gw"]: entry for entry in manifest["origins"]}


def inputs(gw: int) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return predeadline history, players, fixtures, market and current role ranking.

    Use admitted bootstrap receipts for the player universe, prices, clubs
    and official availability. Season Archive schedule, including terminal FDR,
    and completed performance rows reconstruct unavailable fixture and history
    receipts. This exploratory replay has no full-origin admission.
    No private ownership, external minutes or sourced role events enter replay.
    """
    if not 1 <= gw <= 38:
        raise ValueError(f"Invalid 2025-26 Gameweek {gw}")
    horizon = min(10, 39 - gw)
    deadlines = pd.read_parquet(PROCESSED / "gameweeks.parquet").set_index("id")["deadline_time"]
    deadline = pd.to_datetime(deadlines.loc[gw], utc=True)
    origin = _origins(MANIFEST)[gw]
    receipt = origin["bootstrap"]
    captured = pd.to_datetime(receipt["capture_upper_utc"], utc=True)
    if (receipt["status"] != "supported" or receipt["is_next_ok"] is not True or captured >= deadline
            or pd.to_datetime(origin["deadline_utc"], utc=True) != deadline):
        raise ValueError(f"Missing verified predeadline bootstrap for GW{gw}")
    bootstrap = (MIRRORS / receipt["local_relpath"]).resolve()
    if not bootstrap.is_relative_to(MIRRORS):
        raise ValueError(f"Bootstrap path escapes mirror archive for GW{gw}")
    bootstrap_bytes = bootstrap.read_bytes()
    if hashlib.sha256(bootstrap_bytes).hexdigest() != receipt["blob_sha256"]:
        raise ValueError(f"Bootstrap digest mismatch for GW{gw}")
    players, clubs = _bootstrap_players_and_clubs(bootstrap, capture_upper=captured)
    names = {row["id"]: row["web_name"] for row in json.loads(lzma.decompress(bootstrap_bytes))["elements"]}
    players = players.drop(columns=["player_id", "purchase_eligible"])
    players["web_name"] = players["id"].map(names.__getitem__)
    players = cast(pd.DataFrame, players.loc[players["position_id"].isin((1, 2, 3, 4))]).sort_values("id")
    performances = pd.read_parquet(PROCESSED / "player_performances.parquet")
    fixtures = pd.read_parquet(PROCESSED / "fixtures.parquet").drop(columns="raw_stats")
    historical = fixtures["gameweek_id"].lt(gw) & pd.to_datetime(fixtures["kickoff_time"], utc=True).lt(deadline)
    fixtures["finished"] = historical & fixtures["finished"].fillna(False)
    for column in ("started", "finished_provisional", "team_h_score", "team_a_score"):
        if column in fixtures:
            fixtures[column] = fixtures[column].where(historical)
    history = history_before_target(performances, gw, deadline, require_kickoff_time=True)
    history = cast(pd.DataFrame, history.loc[history["fixture_id"].isin(fixtures.loc[fixtures["finished"], "id"])])

    scratch = ROOT / ".tmp" / "agent"
    scratch.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="discovery-inputs-", dir=scratch) as directory:
        snapshots = Path(directory)
        package = write_availability_snapshot(snapshots, SEASON, gw, deadline, captured, players, clubs, fixtures)
        if package is None:
            raise ValueError(f"Bootstrap outside predeadline capture window for GW{gw}")
        features = build_features(
            PROCESSED, gw, horizon=horizon, as_of_gw=gw, history_before_gw=gw, target_deadline=deadline,
            availability_snapshot_root=snapshots, season=SEASON, require_availability_snapshot=True,
        )
    internal = build_frozen_internal_minutes_baseline(players, fixtures, history, gw, horizon, reference_date=deadline.date())
    if internal:
        features = attach_external_xmins(features, internal)
    model = get_model(resolve_model_or_champion())
    fit = getattr(model, "fit", None)
    if callable(fit):
        fit(history)
    base = assert_projection_contract(model.predict(features, horizon))
    next_fixtures = base[base["gameweek_id"].eq(gw) & base["fixture_id"].ge(0)]
    baseline = cast(pd.Series, next_fixtures.groupby("player_id")["projected_minutes"].mean())
    available = players.loc[players["status"].eq("a") & players["chance_of_playing_next_round"].fillna(100).ge(100), "id"]
    role_history = cast(pd.DataFrame, history.loc[history["player_id"].isin(cast(pd.Series, available))])
    roles = recent_roles(role_history, baseline, gw)
    upside = role_scenario(model, features, base, roles, gw, horizon)
    market, role = rank_market(players, base, upside, roles, set(), gw)
    market["baseline_xmins"] = baseline.reindex(market.index)
    return history, players, fixtures, market, role
