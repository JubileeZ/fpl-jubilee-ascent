"""Summarize fixture-grain Champion replay. Run after replay_champion.py."""
from pathlib import Path
import json
import sys

import numpy as np
import pandas as pd
from scipy.stats import poisson, nbinom

folder = Path(sys.argv[1])
def read(prefix):
    return pd.concat([pd.read_parquet(path) for path in sorted(folder.glob(prefix + "-*.parquet"))], ignore_index=True)

key = ["player_id", "gameweek_id", "fixture_id"]
forecast, oracle, actual = (read(name) for name in ("forecast", "oracle", "actual"))
assert forecast.issue.nunique() == 38 and actual.gameweek_id.nunique() == 38
assert not forecast.duplicated(["issue", *key]).any()
assert not oracle.duplicated(key).any() and not actual.duplicated(key).any()
components = [c for c in oracle if c.startswith("xp_")]
base = forecast[(forecast.issue == forecast.gameweek_id) & (forecast.fixture_id > 0)]
d = base.merge(oracle[key + components + ["projected_points", "projected_minutes"]], on=key, suffixes=("", "_oracle"), validate="1:1")
d = d.merge(actual, on=key, how="left", indicator=True, validate="1:1")
focus = d.loc[d._merge == "both"].copy()
missing = int((d._merge != "both").sum())
source_rows = pd.read_parquet(
    Path("data/archive/2025-26/processed/player_performances.parquet"), columns=key+["minutes"]
)
outside = source_rows.merge(base[key], on=key, how="left", indicator=True, validate="1:1").query("_merge == 'left_only'")
for frame in (focus,):
    assert np.allclose(frame.projected_minutes_oracle, frame.minutes)
    assert np.allclose(frame.xp_minutes_oracle, frame.actual_xp_minutes)
    assert np.allclose(frame[components].sum(axis=1), frame.projected_points)
    assert np.allclose(frame[[c + "_oracle" for c in components]].sum(axis=1), frame.projected_points_oracle)
    assert np.isfinite(frame.select_dtypes(include="number")).all().all()
    assert np.allclose(frame[["p_start", "p_sub_in", "p_dnp"]].sum(axis=1), 1)
actual_ledger = focus[["actual_" + c for c in components]].sum(axis=1)
parity = (actual_ledger - focus.total_points).abs()

def mse(error):
    return float(np.mean(np.square(error)))

def impact(frame):
    baseline = mse(frame.projected_points - frame.total_points)
    perfect = mse(frame.projected_points_oracle - frame.total_points)
    return {"rows": len(frame), "baseline": baseline, "oracle": perfect, "reduction_pct": 100 * (baseline-perfect)/baseline}

def probability(frame, name, pred, true):
    return dict(metric=name, predicted=float(pred.mean()), actual=float(true.mean()), brier=mse(pred-true))

horizons = []
all_h = forecast[forecast.fixture_id > 0].merge(actual[key + ["starts", "minutes"]], on=key, validate="m:1")
# Hold the target player-fixtures fixed across forecast leads.
all_h = all_h.loc[all_h.groupby(key).issue.transform("size") == 6].copy()
for horizon, group in all_h.groupby(all_h.gameweek_id-all_h.issue):
    p60 = group.p_start*group.p_60_if_start + group.p_sub_in*group.p_60_if_sub_in
    stats = [
        probability(group, "Starts", group.p_start, group.starts),
        probability(group, "Cameos", group.p_sub_in, ((group.minutes > 0) & (group.starts == 0)).astype(int)),
        probability(group, "DNP", group.p_dnp, (group.minutes == 0).astype(int)),
        probability(group, "60+ minutes", p60, (group.minutes >= 60).astype(int)),
    ]
    horizons.append(dict(horizon=int(horizon), rows=len(group),
                         minutes_mae=float((group.projected_minutes-group.minutes).abs().mean()),
                         start_duration_mae=float((group.loc[group.starts == 1,"xmins_if_start"]-group.loc[group.starts == 1,"minutes"]).abs().mean()),
                         cameo_duration_mae=float((group.loc[(group.starts == 0)&(group.minutes > 0),"xmins_if_sub_in"]-group.loc[(group.starts == 0)&(group.minutes > 0),"minutes"]).abs().mean()),
                         probabilities=stats))

goal_weight = focus.position_id.map({1:10, 2:6, 3:5, 4:4})
cs_weight = focus.position_id.map({1:4, 2:4, 3:1, 4:0})
xgc = focus.expected_goals_conceded.to_numpy()
poisson_floor_half = poisson.sf(np.arange(1, 119, 2), xgc[:,None]).sum(axis=1)
twins = {
    "xp_goals": focus.expected_goals * goal_weight,
    "xp_assists": focus.expected_assists * 3,
    "xp_clean_sheet": np.exp(-xgc) * (focus.minutes >= 60) * cs_weight,
    "xp_conceded": -poisson_floor_half * focus.position_id.isin([1,2]),
}
err = focus.projected_points_oracle - focus.total_points
part = focus.projected_points - focus.projected_points_oracle
process_error = sum(focus[c + "_oracle"] - twin for c, twin in twins.items())
outcome_gap = sum(twin - focus["actual_" + c] for c, twin in twins.items())
other_error = sum(focus[c + "_oracle"] - focus["actual_" + c] for c in components if c not in twins)
assert np.allclose(process_error + outcome_gap + other_error + actual_ledger - focus.total_points, err)
stage = {
    "Forecast vs process (G/A/CS/GC)": 100 * float((process_error * err).mean()) / mse(err),
    "Process vs realized (G/A/CS/GC)": 100 * float((outcome_gap * err).mean()) / mse(err),
    "Other components": 100 * float((other_error * err).mean()) / mse(err),
    "Actual ledger discrepancy": 100 * float(((actual_ledger-focus.total_points) * err).mean()) / mse(err),
}
ledger = []
for c in components:
    pred, obs = focus[c + "_oracle"], focus["actual_" + c]
    row = dict(component=c, bias=float((pred-obs).mean()), mse=mse(pred-obs),
               share=100*float(((pred-obs)*err).mean())/mse(err))
    if c in twins:
        row.update(process_mse=mse(pred-twins[c]), process_bias=float((pred-twins[c]).mean()),
                   process_outcome_gap=mse(twins[c]-obs))
    ledger.append(row)

def count_check(frame, component, count, grid, points_grid, sign=1):
    points = frame[component + "_oracle"]*sign
    actual_points = frame["actual_" + component]*sign
    means = np.interp(points, points_grid, grid)
    counts = frame[count].to_numpy()
    return dict(component=component, rows=len(frame), expected_count=float(means.mean()), actual_count=float(counts.mean()),
                expected_points=float(points.mean()), actual_points=float(actual_points.mean()),
                count_mae=float(np.abs(means-counts).mean()))

grid = np.linspace(0, 90, 18001)
keepers = focus[(focus.position_id == 1) & (focus.minutes > 0)]
threshold = [count_check(keepers, "xp_saves", "saves", grid, poisson.sf(np.arange(2, 176, 3), grid[:,None]).sum(axis=1))]
threshold.append(count_check(focus[focus.position_id.isin([1,2]) & (focus.minutes > 0)], "xp_conceded", "goals_conceded", grid,
                             nbinom.sf(np.arange(1, 177, 2), 3, 3/(3+grid[:,None])).sum(axis=1), -1))
for label, pos, k, r in [("DEF", [2],10,8.5), ("MID/FWD",[3,4],12,7)]:
    item = count_check(focus[focus.position_id.isin(pos) & (focus.minutes > 0)], "xp_defcon", "defensive_contribution", grid,
                       2*nbinom.sf(k-1, r, r/(r+grid)))
    threshold.append(dict(item, position=label))

clean_sheets = []
for position, points in [(1, 4), (2, 4), (3, 1)]:
    rows = focus[(focus.position_id == position) & (focus.minutes >= 60)]
    chance = rows.xp_clean_sheet_oracle / points
    observed = rows.actual_xp_clean_sheet / points
    clean_sheets.append(dict(position=position, rows=len(rows),
                            predicted=float(chance.mean()), actual=float(observed.mean()),
                            forecast_gc=float(-np.log(chance).mean()),
                            official_xgc=float(rows.expected_goals_conceded.mean()),
                            actual_gc=float(rows.goals_conceded.mean()),
                            brier=mse(chance-observed)))

attack = []
for pos, group in focus.query("position_id != 1 and minutes > 0").groupby("position_id"):
    for band, sample in group.groupby(pd.cut(group.minutes, [0,30,60,90]), observed=True):
        g = sample.xp_goals_oracle / {2:6, 3:5, 4:4}[pos]
        a = sample.xp_assists_oracle / 3
        attack.append(dict(position=int(pos), band=str(band), rows=len(sample), goals_pred=float(g.mean()),
                           xg=float(sample.expected_goals.mean()), goals=float(sample.goals_scored.mean()),
                           assists_pred=float(a.mean()), xa=float(sample.expected_assists.mean()), assists=float(sample.assists.mean())))

bonus = focus[(focus.minutes > 0) & (focus.fixture_id > 0)].copy()
bonus["rank"] = bonus.groupby("fixture_id").xp_bonus_oracle.rank(method="first",ascending=False)
top = bonus[bonus["rank"] <= 3]
fixtures = bonus.fixture_id.nunique()
bonus_result = dict(fixtures=fixtures, shares_of_top3_with_bonus=float((top.actual_xp_bonus > 0).mean()),
                    top1_awarded_3=float((top.loc[top["rank"] == 1, "actual_xp_bonus"] == 3).mean()),
                    short_appearance_bonus=int(((bonus.minutes < 60) & (bonus.actual_xp_bonus > 0)).sum()),
                    short_appearance_count=int((bonus.minutes < 60).sum()),
                    short_appearance_bonus_points=int(bonus.loc[bonus.minutes < 60,"actual_xp_bonus"].sum()))
appearance_observed = focus.actual_xp_minutes
appearance_state_only = np.where(focus.minutes == 0, 0,
    1 + np.where(focus.starts == 1, focus.p_60_if_start, focus.p_60_if_sub_in))
appearance = {
    "baseline_appearance_mse": mse(focus.xp_minutes-appearance_observed),
    "actual_state_appearance_mse": mse(appearance_state_only-appearance_observed),
    "total_mse_with_only_appearance_points_fixed": mse(
        focus.projected_points-focus.xp_minutes+appearance_observed-focus.total_points
    ),
}
result = dict(
    archive_rows=len(source_rows), unmatched_forecast=missing, unmatched_actual=len(outside),
    unmatched_actual_appeared=int((outside.minutes > 0).sum()),
    ledger_mismatch=int((parity > 1e-8).sum()), max_ledger_mismatch=float(parity.max()),
    impact={"Matched fixtures":impact(focus),"Appeared":impact(focus[focus.minutes>0]),
            "60+ minutes":impact(focus[focus.minutes>=60]),
            **{name:impact(focus[focus.position_id==pos]) for pos,name in [(1,"GKP"),(2,"DEF"),(3,"MID"),(4,"FWD")]}},
    horizons=horizons, appearance=appearance, stage=stage, ledger=ledger, threshold=threshold, clean_sheets=clean_sheets, attack=attack, bonus=bonus_result,
    residual_covariance=float(2*np.mean(part*err)),
)
d["total_points"] = d.total_points.fillna(0)
result["impact"]["Full forecast pool, unmatched as DNP"] = impact(d)
Path(sys.argv[2]).write_text(json.dumps(result, indent=2))
