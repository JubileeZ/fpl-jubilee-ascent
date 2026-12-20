"""Solve a Site Dream Team from the same pinned official data as its projections."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from commands.dream_team import execute_dream_team
from dashboard_site.export_snapshot import write_json
from solver.planning import clamp_planning_horizon


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--start", type=int, required=True)
    parser.add_argument("--end", type=int, required=True)
    args = parser.parse_args()
    bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
    horizon = args.end - args.start + 1
    if (
        not 1 <= args.start <= args.end <= 38
        or horizon != clamp_planning_horizon(horizon)
        or not set(range(args.start, args.end + 1)).issubset(bundle["unfinished_gameweeks"])
    ):
        parser.error("Dream Team requires a supported contiguous horizon of unfinished Gameweeks.")
    with TemporaryDirectory() as temporary:
        inputs = Path(temporary)
        write_json(inputs / "bootstrap_static.json", bundle["bootstrap"])
        write_json(inputs / "fixtures_all.json", bundle["fixtures"])
        projections = inputs / "projections.csv"
        projections.write_text(bundle["projections_csv"], encoding="utf-8")
        result = execute_dream_team(
            inputs, model_name=bundle["model"], target_gw=args.start, horizon=horizon,
            official_raw_dir=inputs, projections_path=projections,
        )
    if len(set(result["player_ids"])) != 15:
        raise RuntimeError("Solver did not return a legal 15-player Dream Team.")
    write_json(args.destination, result)


if __name__ == "__main__":
    main()
