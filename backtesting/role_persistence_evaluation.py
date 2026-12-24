"""Offline paired fixture diagnostics for Transfer Planner V2 role persistence."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from backtesting.paired_decision_eval import FIXED_HGW_DECAY_BASE, FIXED_HGW_HORIZON

KEY = ["issued_at", "player_id", "fixture_id"]
OUTCOME_KEY = ["player_id", "fixture_id"]
IDENTITY = ["club_id", "gameweek_id", "forecast_horizon", "input_hash", "snapshot_id"]
PROBABILITIES = ["p_start", "p_sub_in", "p_dnp", "p_60"]
DURATIONS = ["starter_minutes", "substitute_minutes"]
VALUES = [*PROBABILITIES, *DURATIONS, "expected_minutes", "expected_points"]
ROLE_CHANGE = {"confirmed_promotion", "confirmed_demotion", "temporary_cover"}
COHORTS = sorted(ROLE_CHANGE | {"disputed", "emerging_starter", "potential_demotion", "new_signing",
                               "unresolved", "incumbent"})
HORIZONS = {
    "opening": (0, 0), "1–2": (1, 2), "3–5": (3, 5), "6–9": (6, 9),
    "future": (1, FIXED_HGW_HORIZON - 1),
}
METRICS = ["start_brier", "cameo_brier", "dnp_brier", "60_brier", "start_calibration",
           "cameo_calibration", "dnp_calibration", "60_calibration", "minutes_mae",
           "starter_duration_mae", "substitute_duration_mae", "points_mse"]
HARM_METRICS = [*METRICS, "start_probability_drift"]


@dataclass(frozen=True)
class DiagnosticProtocol:
    """Rules frozen before comparison after calibration on development data."""

    calibration_reference: str
    block_length: int
    min_gameweeks: int
    min_players: int
    min_role_episodes: int
    max_relative_brier_interval_width: float
    material_harm_limits: dict[str, float]
    draws: int = 2000
    seed: int = 438

    def __post_init__(self) -> None:
        if (
            not self.calibration_reference.strip()
            or not all(type(n) is int for n in (self.block_length, self.min_gameweeks,
                                               self.min_players, self.min_role_episodes, self.draws, self.seed))
            or not 2 <= self.block_length < self.min_gameweeks <= 38
            or min(self.min_players, self.min_role_episodes) < 2
            or self.draws < 2000
            or self.seed < 0
            or not 0 < self.max_relative_brier_interval_width < float("inf")
            or set(self.material_harm_limits) != set(HARM_METRICS)
            or not all(0 < limit < float("inf") for limit in self.material_harm_limits.values())
        ):
            raise ValueError("Invalid frozen Phase 3 diagnostic protocol")


def require_development_season(season: str) -> None:
    """Keep Phase 3 calibration and candidate comparisons off protected seasons."""
    lifecycle = Path(__file__).resolve().parents[1] / "config/season_lifecycle.json"
    if json.loads(lifecycle.read_text(encoding="utf-8"))["seasons"].get(season, {}).get("role") != "development":
        raise ValueError("Phase 3 diagnostics require the development season. Use the canonical later-stage gates.")


def _require_columns(frame: pd.DataFrame, columns: list[str], label: str) -> None:
    missing = sorted(set(columns) - set(frame.columns))
    if missing:
        raise ValueError(f"{label} missing columns {missing}")


def _forecast(frame: pd.DataFrame, label: str) -> pd.DataFrame:
    frame = frame.copy()
    _require_columns(frame, [*KEY, *IDENTITY, *VALUES, "role_classification", "reviewed", "goalkeeper",
                             "role_episode_id", "fallback_reason", "evidence_status"], label)
    frame["issued_at"] = pd.to_datetime(frame.issued_at, format="ISO8601", utc=True, errors="raise")
    if (
        frame[[*KEY, *IDENTITY]].isna().to_numpy().any()
        or frame.duplicated(KEY).any()
        or not frame.forecast_horizon.isin(range(10)).all()
        or not frame.gameweek_id.isin(range(1, 39)).all()
    ):
        raise ValueError(f"{label} has invalid forecast identity, horizon, or duplicate fixture")
    if not np.isfinite(frame[VALUES].to_numpy(dtype=float)).all():
        raise ValueError(f"{label} has non-finite forecast values")
    if (
        not frame[PROBABILITIES].ge(0).to_numpy().all()
        or not frame[PROBABILITIES].le(1).to_numpy().all()
        or not np.allclose(frame[PROBABILITIES[:3]].sum(axis=1), 1, atol=1e-12, rtol=0)
    ):
        raise ValueError(f"{label} violates participation probability conservation")
    if (
        not frame.role_classification.isin(COHORTS).all()
        or not frame.reviewed.isin([True, False]).all()
        or not frame.goalkeeper.isin([True, False]).all()
        or not frame.evidence_status.isin(["benchmark", "reviewed", "unreviewed", "admissible"]).all()
    ):
        raise ValueError(f"{label} has invalid issuance cohort metadata")
    frame["origin_gameweek"] = frame.gameweek_id - frame.forecast_horizon
    if (
        not frame.origin_gameweek.isin(range(1, 39)).all()
        or frame.groupby("issued_at").origin_gameweek.nunique().gt(1).any()
        or frame.groupby(["issued_at", "player_id"])[
            ["role_classification", "reviewed", "role_episode_id"]
        ].nunique(dropna=False).gt(1).to_numpy().any()
    ):
        raise ValueError(f"{label} has inconsistent origin or issue-time role metadata")
    return frame


def _losses(frame: pd.DataFrame, arm: str) -> None:
    starts = frame.starts.eq(1)
    substitute = ~starts & frame.minutes.gt(0)
    outcomes = [starts, substitute, ~starts & ~substitute, frame.minutes.ge(60)]
    for metric, column, actual in zip(("start", "cameo", "dnp", "60"), PROBABILITIES, outcomes, strict=True):
        error = frame[f"{column}_{arm}"] - actual.astype(float)
        frame[f"{metric}_brier_{arm}"] = error.pow(2)
        frame[f"{metric}_calibration_{arm}"] = error
    frame[f"minutes_mae_{arm}"] = (frame[f"expected_minutes_{arm}"] - frame.minutes).abs()
    frame[f"starter_duration_mae_{arm}"] = (frame[f"starter_minutes_{arm}"] - frame.minutes).abs().where(starts)
    frame[f"substitute_duration_mae_{arm}"] = (
        frame[f"substitute_minutes_{arm}"] - frame.minutes).abs().where(substitute)
    frame[f"points_mse_{arm}"] = (frame[f"expected_points_{arm}"] - frame.points).pow(2)


def _mean(values: pd.Series, weights: pd.Series) -> float | None:
    known = values.notna()
    return float(np.average(values[known], weights=weights[known])) if known.any() else None


def _resample_weeks(
    protocol: DiagnosticProtocol, weeks: pd.Index,
) -> np.ndarray | None:
    """Resample non-wrapping contiguous issuance weeks, keeping all fixtures together."""
    n = len(weeks)
    length = protocol.block_length
    if n <= length:
        return None
    rng = np.random.default_rng(protocol.seed)
    block_count = (n + length - 1) // length
    starts = rng.integers(0, n - length + 1, size=(protocol.draws, block_count))
    return (starts[..., None] + np.arange(length)).reshape(protocol.draws, -1)[:, :n]


def _weekly_draws(
    frame: pd.DataFrame, values: pd.Series, weeks: pd.Index, samples: np.ndarray,
) -> np.ndarray:
    known = values.notna()
    weight = frame.weight.where(known, 0)
    keys = frame.origin_gameweek
    numerators = (values.fillna(0) * weight).groupby(keys).sum().reindex(weeks, fill_value=0)
    denominators = weight.groupby(keys).sum().reindex(weeks, fill_value=0)
    num = numerators.to_numpy()[samples].sum(axis=1)
    den = denominators.to_numpy()[samples].sum(axis=1)
    return np.divide(num, den, out=np.full_like(den, np.nan, dtype=float), where=den != 0)


def _interval(values: np.ndarray, alpha: float) -> list[float] | None:
    known = values[np.isfinite(values)]
    if len(known) != len(values):
        return None
    return [float(bound) for bound in np.quantile(known, [alpha / 2, 1 - alpha / 2])]


def _group(
    group: pd.DataFrame, cohort: str, horizon: str, protocol: DiagnosticProtocol | None,
    weeks: pd.Index, samples: np.ndarray | None, comparisons: int,
) -> dict[str, Any]:
    paired = group.loc[group.exclusion.isna()].copy()
    paired["weight"] = FIXED_HGW_DECAY_BASE ** paired.forecast_horizon_a if horizon == "future" else 1.0
    row: dict[str, Any] = {
        "cohort": cohort, "horizon": horizon, "eligible": len(group), "paired": len(paired),
        "excluded": len(group) - len(paired), "exclusions": group.exclusion.value_counts().to_dict(),
        "benchmark_fallbacks": group.fallback_reason_a.replace("", None).value_counts().to_dict(),
        "candidate_fallbacks": group.fallback_reason_b.replace("", None).value_counts().to_dict(),
        "benchmark_evidence_status": group.evidence_status_a.value_counts().to_dict(),
        "candidate_evidence_status": group.evidence_status_b.value_counts().to_dict(),
        "distinct_players": paired.player_id.nunique(),
        "role_episodes": paired.role_episode_id_b.replace("", None).nunique(),
        "issuance_gameweeks": paired.origin_gameweek.nunique(),
    }
    draws: dict[str, np.ndarray] = {}
    for arm in ("a", "b"):
        _losses(paired, arm)
        for metric in METRICS:
            column = f"{metric}_{arm}"
            row[column] = _mean(paired[column], paired.weight)
            if samples is not None:
                draws[column] = _weekly_draws(paired, paired[column], weeks, samples)
    common = group.loc[group.present_b]
    drift = common.p_start_b - common.p_start_a
    weekly_drift = drift.groupby([common.issued_at, common.gameweek_id_a]).sum()
    row["aggregate_start_drift_by_issue_and_gameweek"] = [
        {"issued_at": issued_at.isoformat(), "gameweek": int(gw), "sum_delta_p_start": float(value)}
        for (issued_at, gw), value in weekly_drift.items()
    ]
    brier_a, brier_b = row["start_brier_a"], row["start_brier_b"]
    row["relative_start_brier_reduction"] = (brier_a - brier_b) / brier_a if brier_a else None
    row["relative_start_brier_interval_95"] = None
    row["relative_start_brier_interval_familywise"] = None
    row["supported"] = False
    row["material_harm"] = []
    row["harm_intervals_familywise"] = {}
    if protocol is not None and cohort == "all" and horizon != "opening" and any(
        abs(value) > protocol.material_harm_limits["start_probability_drift"] for value in weekly_drift
    ):
        row["material_harm"].append("start_probability_drift")
    if protocol is None or samples is None:
        return row
    baseline = draws["start_brier_a"]
    relative = np.divide(baseline - draws["start_brier_b"], baseline,
                         out=np.full_like(baseline, np.nan), where=baseline > 0)
    alpha = 0.05 / comparisons
    row["relative_start_brier_interval_95"] = _interval(relative, 0.05)
    interval = _interval(relative, alpha)
    row["relative_start_brier_interval_familywise"] = interval
    row["supported"] = bool(
        row["distinct_players"] >= protocol.min_players
        and row["role_episodes"] >= protocol.min_role_episodes
        and row["issuance_gameweeks"] >= protocol.min_gameweeks
        and interval is not None
        and interval[1] - interval[0] <= protocol.max_relative_brier_interval_width
    )
    if row["supported"] and cohort != "changed" and horizon != "opening":
        for metric in METRICS:
            a, b = draws[f"{metric}_a"], draws[f"{metric}_b"]
            harm = np.abs(b) - np.abs(a) if metric.endswith("_calibration") else b - a
            bounds = _interval(harm, alpha)
            row["harm_intervals_familywise"][metric] = bounds
            if bounds is not None and bounds[0] > protocol.material_harm_limits[metric]:
                row["material_harm"].append(metric)
    return row


def evaluate_pair(
    benchmark: pd.DataFrame, candidate: pd.DataFrame, outcomes: pd.DataFrame,
    *, protocol: DiagnosticProtocol | None = None, comparisons: int = 1,
    phase2_only: bool = False,
) -> dict[str, Any]:
    """Align complete fixture forecasts and score only commonly settled outcomes."""
    if comparisons < 1:
        raise ValueError("Specify at least one predeclared candidate comparison")
    a, b = _forecast(benchmark, "Benchmark"), _forecast(candidate, "Candidate")
    if a.empty:
        raise ValueError("Benchmark has no eligible fixture forecasts")
    actual_columns = ["starts", "minutes", "points"]
    _require_columns(outcomes, [*OUTCOME_KEY, *actual_columns], "Outcomes")
    if (
        outcomes[OUTCOME_KEY].isna().to_numpy().any()
        or outcomes.duplicated(OUTCOME_KEY).any()
        or not outcomes.starts.dropna().isin([0, 1]).all()
        or not outcomes.minutes.dropna().between(0, 120).all()
        or not np.isfinite(outcomes.points.dropna().to_numpy(dtype=float)).all()
    ):
        raise ValueError("Invalid or duplicate settled fixture outcome")
    joined = a.merge(b, on=KEY, how="outer", suffixes=("_a", "_b"), indicator=True)
    if joined._merge.eq("right_only").any():
        raise ValueError("Candidate has fixture forecasts outside the incumbent eligible pool")
    paired = joined._merge.eq("both")
    for field in [*IDENTITY, *DURATIONS]:
        if not joined.loc[paired, f"{field}_a"].eq(joined.loc[paired, f"{field}_b"]).all():
            raise ValueError(f"Forecast comparison differs in {field}")
    opening = joined.forecast_horizon_a.eq(0)
    if (opening & ~paired).any():
        raise ValueError("Candidate missing opening fixture forecast")
    changed = pd.Series(False, index=joined.index)
    for field in VALUES:
        changed |= paired & joined[f"{field}_a"].ne(joined[f"{field}_b"])
    if (changed & opening).any():
        raise ValueError("Candidate violates exact opening forecast parity")
    joined["changed"] = changed
    joined["present_b"] = paired
    joined["origin_gameweek"] = joined.pop("origin_gameweek_a").astype(int)
    matched_evidence: dict[str, int] = {}
    if phase2_only:
        admissible = joined.evidence_status_b.eq("admissible")
        matched_evidence = {
            "admissible_count": int(admissible.sum()),
            "excluded_without_admissible_evidence": int((paired & ~admissible).sum()),
            "missing_phase2_forecasts": int((~paired).sum()),
        }
        if not admissible.any():
            return {"status": "unavailable", "reason": "no_admitted_historical_phase2_records", **matched_evidence}
        joined = joined.loc[admissible]
    joined = joined.merge(outcomes[[*OUTCOME_KEY, *actual_columns]], on=OUTCOME_KEY, how="left")
    joined["exclusion"] = None
    joined.loc[joined[actual_columns].isna().any(axis=1), "exclusion"] = "missing_outcome"
    joined.loc[~joined.present_b, "exclusion"] = "missing_candidate_forecast"
    role = joined.role_classification_b.fillna(joined.role_classification_a)
    cohorts = {
        "all": joined.present_b.notna(),
        "role_change": role.isin(ROLE_CHANGE),
        "changed": joined.changed,
        "goalkeepers": joined.goalkeeper_a.eq(True),
        "reviewed": joined.reviewed_b.fillna(joined.reviewed_a).eq(True),
        "unreviewed": joined.reviewed_b.fillna(joined.reviewed_a).eq(False),
        **{cohort: role.eq(cohort) for cohort in COHORTS},
    }
    weeks = pd.RangeIndex(joined.origin_gameweek.min(), joined.origin_gameweek.max() + 1)
    samples = _resample_weeks(protocol, weeks) if protocol is not None else None
    groups = [
        _group(joined.loc[in_cohort & joined.forecast_horizon_a.between(lo, hi)],
               cohort, horizon, protocol, weeks, samples, comparisons)
        for cohort, in_cohort in cohorts.items() for horizon, (lo, hi) in HORIZONS.items()
    ]
    primary = next(row for row in groups if row["cohort"] == "role_change" and row["horizon"] == "future")
    if any(row["material_harm"] for row in groups):
        verdict, reason = "fail", "material_harm"
    elif not primary["supported"]:
        reason = "uncalibrated_protocol" if protocol is None else "insufficient_role_change_support"
        verdict = "inconclusive"
    elif (~paired).any() or not opening.any():
        verdict = "inconclusive"
        reason = "missing_candidate_forecasts" if (~paired).any() else "unverified_opening_parity"
    elif primary["relative_start_brier_interval_familywise"][0] >= 0.01:
        verdict, reason = "pass", "forecast_diagnostic_only"
    else:
        verdict, reason = "inconclusive", "practical_improvement_not_established"
    return {
        "forecast_verdict": verdict, "reason": reason, "future_decay_base": FIXED_HGW_DECAY_BASE,
        "opening_parity": True if opening.any() else None, "groups": groups,
        "future_weight_normalization": (
            f"sum of {FIXED_HGW_DECAY_BASE} ** offset over paired rows with known metric "
            f"at offsets 1–{FIXED_HGW_HORIZON - 1}"
        ),
        "historical_qualification": "inconclusive",
        "qualification_requirement": "canonical paired decision value, rolling and projection gates",
        **matched_evidence,
    }
