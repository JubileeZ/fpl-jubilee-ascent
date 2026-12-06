"""Replay the configured Champion on the 2025-26 development archive."""
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path.cwd()))
from backtesting.season_rules import get_rules, load_season_lifecycle
from backtesting.walkforward import (
    LEDGER_COMPONENTS, _build_actual_components, inject_oracle_minutes,
)
from features.builder import build_features
from models import get_model
from models.selection import load_model_selection

SEASON = "2025-26"
KEY = ["player_id", "gameweek_id", "fixture_id"]
OUT = Path(sys.argv[1])
DATA = Path("data/archive")
load_season_lifecycle().assert_access(SEASON, purpose="dev")
directory = DATA / SEASON / "processed"
perf = pd.read_parquet(directory / "player_performances.parquet")
process = ["expected_goals", "expected_assists", "expected_goals_conceded"]
check = [*KEY, "minutes", "starts", *process, "bps", "saves", "defensive_contribution"]
perf[process] = perf[process].apply(pd.to_numeric, errors="coerce")
assert not perf.duplicated(KEY).any()
assert np.isfinite(perf[check]).all().all()
assert perf["gameweek_id"].between(1, 38).all() and perf.minutes.between(0, 90).all()
assert (perf[process] >= 0).all().all() and perf.starts.isin([0, 1]).all()
print("Archive checks passed", len(perf), flush=True)
model_name = load_model_selection().champion
assert model_name == "bundle_292_minutes_goals", model_name
model = get_model(model_name)
for issue in range(1, 39):
    horizon = min(6, 39 - issue)
    feat = build_features(
        directory, target_gw=issue, horizon=horizon, as_of_gw=issue,
        seed_processed_dir=DATA / "2024-25" / "processed", use_archive_seed=False,
    )
    feat = feat.loc[feat.position_id.isin([1, 2, 3, 4])].copy()
    feat["native_rules_version"] = get_rules(SEASON).version
    model.fit(perf.loc[perf.gameweek_id < issue])
    projected = model.predict(feat, horizon)
    target = feat.loc[feat.gameweek_id == issue]
    match = perf.loc[(perf.gameweek_id == issue) & perf.player_id.isin(target.player_id)]
    actual = _build_actual_components(match.copy(), target)
    oracle = model.predict(inject_oracle_minutes(target, perf, issue), 1)
    forecast = projected.merge(feat[[*KEY, "position_id", "now_cost"]], on=KEY, validate="1:1")
    forecast["issue"] = issue
    keep = [*KEY, "goals_scored", "assists", "minutes", "starts", "total_points",
            "saves", "goals_conceded", "defensive_contribution", "bps", *process,
            *["actual_" + c for c in LEDGER_COMPONENTS]]
    forecast.to_parquet(OUT / f"forecast-{issue}.parquet", index=False)
    oracle.to_parquet(OUT / f"oracle-{issue}.parquet", index=False)
    actual[keep].to_parquet(OUT / f"actual-{issue}.parquet", index=False)
    print(issue, len(forecast), len(oracle), flush=True)
