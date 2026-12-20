"""Precompute batches of Site Dream Teams from frozen public projections."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from commands.dream_team import execute_dream_team
from dashboard_site.export_snapshot import write_json
from solver.planning import MAX_PLANNING_HORIZON

MAX_SHARDS = 16


def valid_horizons(unfinished: list[int], limit: int) -> list[tuple[int, int]]:
    """Return contiguous unfinished windows, longest first for shard balancing."""
    options = set(unfinished)
    windows = []
    for start in sorted(options):
        for end in range(start, min(39, start + limit)):
            if end not in options:
                break
            windows.append((start, end))
    return sorted(windows, key=lambda pair: pair[0] - pair[1])


def solve_window(bundle_path: Path, window: tuple[int, int]) -> dict[str, Any]:
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    start, end = window
    with TemporaryDirectory() as temporary:
        inputs = Path(temporary)
        write_json(inputs / "bootstrap_static.json", bundle["bootstrap"])
        write_json(inputs / "fixtures_all.json", bundle["fixtures"])
        projections = inputs / "projections.csv"
        projections.write_text(bundle["projections_csv"], encoding="utf-8")
        result = execute_dream_team(
            inputs, model_name=bundle["model"], target_gw=start, horizon=end - start + 1,
            official_raw_dir=inputs, projections_path=projections,
        )
    if len(set(result["player_ids"])) != 15:
        raise RuntimeError(f"Solver did not return 15 distinct players for GW{start}–{end}.")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("destination", type=Path, nargs="?")
    parser.add_argument("--part", type=int)
    parser.add_argument("--workers", type=int, default=3, choices=range(1, 5))
    args = parser.parse_args()
    bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
    windows = valid_horizons(bundle["unfinished_gameweeks"], bundle.get("max_horizon", MAX_PLANNING_HORIZON))
    parts = max(1, min(MAX_SHARDS, len(windows)))
    if args.part is None:
        print(json.dumps(list(range(parts)), separators=(",", ":")))
        return
    if args.destination is None or not 0 <= args.part < parts:
        parser.error("Choose a part from the batch plan and provide its output file.")
    if args.workers == 1:
        results = [solve_window(args.bundle, window) for window in windows[args.part::parts]]
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            group = windows[args.part::parts]
            results = list(pool.map(solve_window, [args.bundle] * len(group), group))
    write_json(args.destination, {"part": args.part, "results": results})


if __name__ == "__main__":
    main()
