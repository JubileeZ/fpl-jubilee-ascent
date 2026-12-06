"""Audit component effects and non-inertness against receipted Development fixture forecasts."""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass, field
from hashlib import sha256
from io import BytesIO, TextIOWrapper
import json
from pathlib import Path

import numpy as np
import pandas as pd
from pandas.api.types import is_integer_dtype, is_numeric_dtype

from backtesting.paired_decision_eval import assert_historical_eval_season
from backtesting.walkforward import LEDGER_COMPONENTS
from commands.run_stage_a_and_b import REPO
from features.contracts import FEATURE_CONTRACT_REQUIRED, PROJECTION_CONTRACT_REQUIRED, require_columns
from run_s1_replay import SEASON as DEV_SEASON, champion_factory
from run_s2_filter import is_sha256


_GAMEWEEKS = tuple(range(1, 39))
_KEYS = ["player_id", "gameweek_id", "fixture_id"]
_SCORING_FIELDS = ("projected_points", *LEDGER_COMPONENTS)
_FIELDS = (
    *_SCORING_FIELDS,
    "projected_minutes",
    "p_dnp",
    "p_start",
    "p_sub_in",
    "xmins_if_start",
    "xmins_if_sub_in",
    "p_60_if_start",
    "p_60_if_sub_in",
)
_IDENTITY_DIGESTS = ("protocol_hash", "evaluation_identity", "source_sha256", "model_version_hash")
_ROW_DIGESTS = (*_IDENTITY_DIGESTS, "checkpoint_id", "forecast_hash", "projection_sha256")
_PLAYABLE_MINUTES_THRESHOLD = 30.0
_PLAYABLE_XP_THRESHOLD = 2.0
_MIN_PLAYABLE_SHIFT = 0.01


@dataclass
class ProjectionEffect:
    changed_forecast_rows: int = 0
    changed_real_fixture_forecast_rows: int = 0
    changed_decision_rows: int = 0
    forecast_origin_gameweeks: list[int] = field(default_factory=list)
    decision_gameweeks: list[int] = field(default_factory=list)
    max_abs_delta: float = 0.0


def _read_receipts(path: Path, model: str) -> tuple[list[dict[str, str]], str]:
    payload = path.read_bytes()
    with TextIOWrapper(BytesIO(payload), encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"season", "model", "gameweek", "anchor_id", *_ROW_DIGESTS}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"Missing projection receipt fields: {path}")
        rows = list(reader)
    if tuple(row["gameweek"] for row in rows) != tuple(map(str, _GAMEWEEKS)):
        raise ValueError(f"Expected 38 ordered Development score receipts: {path}")
    for row in rows:
        if row["season"] != DEV_SEASON or row["model"] != model:
            raise ValueError(f"Expected {DEV_SEASON} Development receipts for {model}: {path}")
        if not row["anchor_id"] or not all(is_sha256(row[key]) for key in _ROW_DIGESTS):
            raise ValueError(f"Invalid projection receipt identity at GW{row['gameweek']}: {path}")
        if any(row[key] != rows[0][key] for key in ("anchor_id", *_IDENTITY_DIGESTS)):
            raise ValueError(f"Changing projection receipt identity at GW{row['gameweek']}: {path}")
    return rows, sha256(payload).hexdigest()


def _read_projection(directory: Path, week: int, expected_digest: str) -> pd.DataFrame:
    path = directory / "projections" / f"gw{week:02d}.parquet"
    payload = path.read_bytes()
    if sha256(payload).hexdigest() != expected_digest:
        raise ValueError(f"Fixture-grain projection checksum mismatch: {path}")
    projections = pd.read_parquet(BytesIO(payload))
    require_columns(
        projections,
        FEATURE_CONTRACT_REQUIRED | PROJECTION_CONTRACT_REQUIRED | frozenset(_FIELDS),
        name=str(path),
    )
    keys = projections.loc[:, _KEYS]
    if (
        keys.empty
        or keys.isna().any().any()
        or keys.duplicated().any()
        or not all(is_integer_dtype(dtype) for dtype in keys.dtypes)
        or keys["player_id"].le(0).any()
        or keys["fixture_id"].lt(-1).any()
        or not keys["gameweek_id"].between(week, min(week + 5, _GAMEWEEKS[-1])).all()
        or not keys["gameweek_id"].eq(week).any()
    ):
        raise ValueError(f"Invalid fixture projection keys or target gameweeks: {path}")
    values = projections.loc[:, list(_FIELDS)]
    if not all(is_numeric_dtype(dtype) for dtype in values.dtypes) or not np.isfinite(
        values.to_numpy(dtype=float, na_value=np.nan)
    ).all():
        raise ValueError(f"Nonfinite or nonnumeric fixture projection values: {path}")
    return projections.set_index(_KEYS).sort_index()


def _actual_minutes_lookup(season: str) -> pd.Series:
    """Return actual minutes indexed by (player_id, gameweek_id) for playable-pool flagging."""
    perf_path = REPO / "data/archive" / season / "processed/player_performances.parquet"
    perfs = pd.read_parquet(perf_path, columns=["player_id", "gameweek_id", "minutes"])
    perfs["player_id"] = pd.to_numeric(perfs["player_id"], errors="coerce").astype(int)
    perfs["gameweek_id"] = pd.to_numeric(perfs["gameweek_id"], errors="coerce").astype(int)
    perfs["minutes"] = pd.to_numeric(perfs["minutes"], errors="coerce").fillna(0.0)
    return perfs.groupby(["player_id", "gameweek_id"])["minutes"].sum()


def audit_projection_effects(champion: Path, candidate: Path, variant: str, out: Path) -> None:
    """Verify forecast receipts, contract fields, changed rows, and non-inertness."""
    assert_historical_eval_season(DEV_SEASON, purpose="dev")
    champion_name, _, champion_source = champion_factory()
    baseline, baseline_digest = _read_receipts(champion / "scores.csv", champion_name)
    alternative, alternative_digest = _read_receipts(candidate / "paired_scores.csv", variant)
    if (
        baseline[0]["source_sha256"] != champion_source
        or any(baseline[0][key] != alternative[0][key] for key in ("anchor_id", "protocol_hash"))
        or baseline[0]["evaluation_identity"] == alternative[0]["evaluation_identity"]
    ):
        raise ValueError(
            "Projection audit requires distinct Development arms on the current Champion protocol and anchor"
        )

    actual_mins_by_pg = _actual_minutes_lookup(DEV_SEASON)
    effects: dict[str, ProjectionEffect] = {}
    total_rows = 0
    max_playable_shift = 0.0
    decision_max_playable_shift = 0.0
    playable_rows = 0

    for week, left, right in zip(_GAMEWEEKS, baseline, alternative, strict=True):
        champion_forecast = _read_projection(champion, week, left["projection_sha256"])
        candidate_forecast = _read_projection(candidate, week, right["projection_sha256"])
        if not champion_forecast.index.equals(candidate_forecast.index):
            raise ValueError(f"Fixture projection populations differ at Development GW{week}")
        total_rows += len(champion_forecast)
        fids = champion_forecast.index.get_level_values("fixture_id")
        gws = champion_forecast.index.get_level_values("gameweek_id")
        pids = champion_forecast.index.get_level_values("player_id")
        real_fixture = fids >= 0
        decision = real_fixture & (gws == week)

        pg_index = pd.MultiIndex.from_arrays([pids, gws], names=["player_id", "gameweek_id"])
        act_mins = actual_mins_by_pg.reindex(pg_index).fillna(0.0).to_numpy(dtype=float)
        champ_xp = champion_forecast["projected_points"].to_numpy(dtype=float)
        cand_xp = candidate_forecast["projected_points"].to_numpy(dtype=float)
        playable = real_fixture & ((act_mins >= _PLAYABLE_MINUTES_THRESHOLD) | (champ_xp >= _PLAYABLE_XP_THRESHOLD))
        if playable.any():
            playable_rows += int(playable.sum())
            abs_xp_diff = np.abs(cand_xp - champ_xp)
            max_playable_shift = max(max_playable_shift, float(abs_xp_diff[playable].max()))
            dec_playable = playable & decision
            if dec_playable.any():
                decision_max_playable_shift = max(
                    decision_max_playable_shift, float(abs_xp_diff[dec_playable].max())
                )

        for column in _FIELDS:
            values = champion_forecast[column].to_numpy(dtype=float)
            alternatives = candidate_forecast[column].to_numpy(dtype=float)
            changed = values != alternatives
            if not changed.any():
                continue
            observed = effects.setdefault(column, ProjectionEffect())
            observed.changed_forecast_rows += int(changed.sum())
            observed.changed_real_fixture_forecast_rows += int((changed & real_fixture).sum())
            observed.forecast_origin_gameweeks.append(week)
            decision_changes = int((changed & decision).sum())
            if decision_changes:
                observed.changed_decision_rows += decision_changes
                observed.decision_gameweeks.append(week)
            observed.max_abs_delta = max(observed.max_abs_delta, float(np.abs(values - alternatives).max()))

    proj_pts_effect = effects.get("projected_points", ProjectionEffect())
    inert = bool(max_playable_shift < _MIN_PLAYABLE_SHIFT and proj_pts_effect.changed_decision_rows == 0)
    report = {
        "season": DEV_SEASON,
        "model": variant,
        "champion": champion_name,
        "protocol_hash": alternative[0]["protocol_hash"],
        "anchor_id": alternative[0]["anchor_id"],
        "candidate_evaluation_identity": alternative[0]["evaluation_identity"],
        "candidate_source_sha256": alternative[0]["source_sha256"],
        "candidate_model_version_hash": alternative[0]["model_version_hash"],
        "candidate_score_receipts_sha256": alternative_digest,
        "champion_evaluation_identity": baseline[0]["evaluation_identity"],
        "champion_model_version_hash": baseline[0]["model_version_hash"],
        "champion_score_receipts_sha256": baseline_digest,
        "audited_origin_gameweeks": len(_GAMEWEEKS),
        "audited_forecast_rows": total_rows,
        "playable_rows": playable_rows,
        "max_playable_shift": max_playable_shift,
        "decision_max_playable_shift": decision_max_playable_shift,
        "changed_decision_rows": proj_pts_effect.changed_decision_rows,
        "changed_forecast_rows": proj_pts_effect.changed_forecast_rows,
        "inert": inert,
        "valid": not inert,
        "changed_columns": {column: asdict(effect) for column, effect in effects.items()},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--champion", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--variant", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    audit_projection_effects(args.champion, args.candidate, args.variant, args.out)


if __name__ == "__main__":
    main()
