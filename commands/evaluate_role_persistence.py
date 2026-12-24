"""Evaluate retained fixture-level Phase 3 forecasts offline."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from backtesting.role_persistence_evaluation import (
    DiagnosticProtocol,
    evaluate_pair,
    require_development_season,
)
from models.learned_start_challenger import ROLE_PERSISTENCE_BENCHMARK, ROLE_PERSISTENCE_RATES
from projections.fixture_forecast import FixtureForecast

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE_RATES = ROLE_PERSISTENCE_RATES[1:]


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _load_arm(
    path: Path, season: str, scope: Literal["champion", "research"], rate: float,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Read one canonical fixture handoff JSON object per line."""
    forecasts = [FixtureForecast.from_json(line) for line in path.read_bytes().splitlines() if line.strip()]
    if not forecasts or any(not forecast.rows or forecast.scope != scope for forecast in forecasts):
        raise ValueError(f"{path} requires non-empty {scope} forecast issuances")
    opens = f"{season[:4]}-07-01"
    closes = f"{int(season[:4]) + 1}-07-01"
    if any(not opens <= forecast.issued_at < closes for forecast in forecasts):
        raise ValueError(f"{path} contains forecasts outside the development season")
    for forecast in forecasts:
        if forecast.configured_decay != rate:
            raise ValueError(f"{path} contains an undeclared candidate rate")
    frame = pd.DataFrame.from_records([
        {
            **asdict(row), "issued_at": forecast.issued_at, "snapshot_id": forecast.snapshot_id,
            "input_hash": forecast.input_hash, "goalkeeper": row.position_id == 1,
            "role_classification": row.issuance_role_classification,
        }
        for forecast in forecasts for row in forecast.rows
    ]).rename(columns={"xmins_if_start": "starter_minutes", "xmins_if_sub_in": "substitute_minutes",
                      "projected_points": "expected_points"})
    versions = sorted({forecast.model_version for forecast in forecasts})
    if len(versions) != 1:
        raise ValueError(f"{path} contains mixed model versions")
    return frame, {"sha256": _digest(path), "model_version": versions[0],
                   "configuration_hashes": sorted({forecast.config_hash for forecast in forecasts}),
                   "role_evidence_hashes": sorted({f.evidence_hash for f in forecasts if f.evidence_hash is not None})}


def _preflight(season: str, replay_dir: Path | None, mirror_manifest: Path) -> dict[str, Any]:
    summary = json.loads(mirror_manifest.read_text(encoding="utf-8"))
    if summary["season"] != season:
        raise ValueError("Development mirror manifest season mismatch")
    coverage = summary["summary"]
    local_origins = (
        sorted({path.relative_to(replay_dir).parts[0] for path in replay_dir.glob("*/**/bootstrap.json.xz")})
        if replay_dir is not None else []
    )
    return {
        "season": season,
        "stage": "development_input_preflight",
        "historical_qualification": "inconclusive",
        "benchmark_decay": ROLE_PERSISTENCE_BENCHMARK,
        "predefined_candidate_rates": list(CANDIDATE_RATES),
        "mirror_manifest_sha256": _digest(mirror_manifest),
        "mirror_contiguous_admitted_prefix_end_gw": coverage["contiguous_admitted_prefix_end_gw"],
        "mirror_full_season_admitted": coverage["full_season_admitted"],
        "local_origin_bootstraps_present": local_origins,
        "comparison_status": "not_run",
        "missing_inputs": [
            "paired fixture handoffs on a common point-in-time issue set",
            "settled fixture outcomes keyed by player and fixture",
            "independently identified issue-time role episodes and support",
            "development-calibrated block length, precision and material-harm limits",
        ],
        "phase2_status": "unavailable_without_admitted_historical_evidence",
        "prospective_evidence_needed": [
            "dated fixture and club membership snapshots",
            "timestamped direct-competition, availability and manager facts",
            "Phase 2 receipt identities, dispositions and stable role episode IDs",
        ],
    }


def _compare(args: argparse.Namespace) -> dict[str, Any]:
    protocol = DiagnosticProtocol(**json.loads(args.protocol.read_text(encoding="utf-8")))
    a, identity_a = _load_arm(args.benchmark, args.season, "champion", ROLE_PERSISTENCE_BENCHMARK)
    outcomes = pd.read_csv(args.outcomes)
    evidence: dict[str, Any] = {"benchmark": identity_a, "outcome_sha256": _digest(args.outcomes),
                               "protocol_sha256": _digest(args.protocol), "protocol": asdict(protocol)}
    python_arms = {
        rate: _load_arm(path, args.season, "research", rate)
        for rate, path in zip(CANDIDATE_RATES, args.python_arms, strict=True)
    }
    enriched = _load_arm(args.phase2, args.season, "research", args.phase2_rate) if args.phase2 else None
    comparisons = len(python_arms)
    results = {}
    for rate, (b, identity_b) in python_arms.items():
        if identity_b["model_version"] != identity_a["model_version"] or b.evidence_status.eq("admissible").any():
            raise ValueError("Python-only arm must use the incumbent model version and no Phase 2 evidence")
        results[str(rate)] = {"candidate": identity_b, **evaluate_pair(
            a, b, outcomes, protocol=protocol, comparisons=comparisons,
        )}
    phase2: dict[str, Any] = {"status": "unavailable", "reason": "no_admitted_historical_phase2_records"}
    if enriched is not None:
        c, identity_c = enriched
        if identity_c["model_version"] != identity_a["model_version"]:
            raise ValueError("Phase 2 arm must use the incumbent model version")
        b, identity_b = python_arms[args.phase2_rate]
        phase2 = {
            "status": "diagnostic_only", "python_only_benchmark": identity_b, "candidate": identity_c,
            "can_advance": False,
            **evaluate_pair(b, c, outcomes, protocol=protocol, comparisons=1, phase2_only=True),
        }
    return {"season": args.season, "stage": "development_forecast_comparison",
            "evidence": evidence, "comparisons": results, "phase2": phase2,
            "historical_qualification": "inconclusive",
            "qualification_requirement": "canonical paired decision value, rolling and projection gates"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", default="2025-26")
    parser.add_argument("--mirror-manifest", type=Path, default=ROOT / "config/dev_mirror_2025_26_manifest.json")
    parser.add_argument("--replay-origins", type=Path, help="Retained development replay-admission origins directory")
    parser.add_argument("--benchmark", type=Path, help="Champion handoff JSONL")
    parser.add_argument("--python-arms", type=Path, nargs=3, metavar=("RATE_080", "RATE_090", "RATE_095"))
    parser.add_argument("--outcomes", type=Path, help="Settled fixture CSV: player_id,fixture_id,starts,minutes,points")
    parser.add_argument("--protocol", type=Path, help="Frozen development-calibrated diagnostic settings JSON")
    parser.add_argument("--phase2", type=Path, help="Optional Phase 2 handoff JSONL")
    parser.add_argument("--phase2-rate", type=float, choices=CANDIDATE_RATES)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    require_development_season(args.season)
    required = (args.benchmark, args.python_arms, args.outcomes, args.protocol)
    if any(required) and not all(required):
        parser.error("Comparison requires --benchmark, --python-arms, --outcomes and --protocol")
    if bool(args.phase2) != bool(args.phase2_rate) or (args.phase2 and not all(required)):
        parser.error("Phase 2 comparison requires --phase2 and --phase2-rate with all Python-only arms")
    report = _compare(args) if all(required) else _preflight(args.season, args.replay_origins, args.mirror_manifest)
    content = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(content, encoding="utf-8")
    else:
        print(content, end="")


if __name__ == "__main__":
    main()
