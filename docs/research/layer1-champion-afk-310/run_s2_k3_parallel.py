"""Run S-2 (2024-25) K=3 multi-calendar rolling guardrail in isolated parallel batches."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from backtesting.historical_qualification import get_guardrail_calendars
from commands.run_stage_a_and_b import REPO
from run_s1_replay import execute_replay, replay_directory
from run_s2_filter import _verified_selection, verified_s2_directories
from s2_historical_replay_inputs import SEASON, stage_s2_inputs

TOPIC = Path(__file__).resolve().parent
IDEATION = REPO / "docs/research/candidate-ideation"
NON_MINUTES = REPO / "docs/research/non-minutes-legacy-retest"
AFK_ROOT = REPO / ".tmp/agent/explore-candidate/afk310"
PIN_PATH = TOPIC / "evidence/freeze/development_selection.json"
S2_EVIDENCE_DIR = TOPIC / "evidence/s2_filter"


def _worker(arm: str, calendar_name: str, work: Path) -> None:
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    selection = _verified_selection(PIN_PATH)
    _, reserved_protocol = verified_s2_directories(selection)
    model = selection.arms[arm]
    cal_out = (
        work
        / "guardrail_k3"
        / calendar_name
        / f"{model.name}-gw01-38-{model.version[:8]}-{reserved_protocol[:8]}"
    )
    if (cal_out / "scores.csv").is_file():
        print(f"[skip] S-2 K=3 {arm} {calendar_name} already complete at {cal_out}", flush=True)
        return
    manifest, seed = stage_s2_inputs(work)
    calendar = get_guardrail_calendars(SEASON)[calendar_name]
    execute_replay(
        model.name,
        model.factory,
        model.source_digest,
        work,
        SEASON,
        manifest,
        seed,
        38,
        model.version,
        reserved_protocol,
        chip_calendar=calendar,
        output_dir=cal_out,
    )


def _run_job(arm: str, cal_name: str, work: Path) -> tuple[str, str, Path]:
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO}:{IDEATION}:{NON_MINUTES}"
    log_path = work / f"s2_k3_{arm}_{cal_name}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-B",
        "-u",
        str(Path(__file__).resolve()),
        "--worker",
        "--arm",
        arm,
        "--calendar",
        cal_name,
        "--work",
        str(work),
    ]
    print(f"[start] S-2 K=3 {arm} {cal_name} -> {work}", flush=True)
    with log_path.open("w", encoding="utf-8") as handle:
        subprocess.run(cmd, cwd=REPO, env=env, stdout=handle, stderr=subprocess.STDOUT, check=True)

    selection = _verified_selection(PIN_PATH)
    _, reserved_protocol = verified_s2_directories(selection)
    model = selection.arms[arm]
    cal_out = (
        work
        / "guardrail_k3"
        / cal_name
        / f"{model.name}-gw01-38-{model.version[:8]}-{reserved_protocol[:8]}"
    )
    print(f"[done] S-2 K=3 {arm} {cal_name} -> {cal_out}", flush=True)
    return arm, cal_name, cal_out


def _orchestrate(max_workers: int) -> None:
    selection = _verified_selection(PIN_PATH)
    directories, reserved_protocol = verified_s2_directories(
        selection, require_both_input_inventories=True
    )
    calendars = list(get_guardrail_calendars(SEASON))
    jobs: list[tuple[str, str, Path]] = []
    for arm in ("champion", "candidate"):
        for cal_name in calendars:
            work = AFK_ROOT / f"s2_k3_w_{arm}_{cal_name}"
            jobs.append((arm, cal_name, work))

    results: dict[tuple[str, str], Path] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_run_job, arm, cal_name, work) for arm, cal_name, work in jobs]
        for fut in futures:
            arm, cal_name, cal_out = fut.result()
            results[(arm, cal_name)] = cal_out

    S2_EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    k3_map = {
        cal_name: {
            "champion_dir": str(results[("champion", cal_name)]),
            "candidate_dir": str(results[("candidate", cal_name)]),
        }
        for cal_name in calendars
    }
    k3_map_path = S2_EVIDENCE_DIR / "s2_k3_map.json"
    k3_map_path.write_text(json.dumps(k3_map, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    for cal_name in calendars:
        for arm in ("champion", "candidate"):
            shutil.copy2(
                results[(arm, cal_name)] / "scores.csv",
                S2_EVIDENCE_DIR / f"k3_{cal_name}_{arm}_scores.csv",
            )

    cand_model = selection.arms["candidate"]
    cand_paired_dir = replay_directory(
        directories["candidate"].parent.parent,
        cand_model.name,
        38,
        cand_model.version,
        reserved_protocol,
        paired=True,
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO}:{IDEATION}:{NON_MINUTES}"
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-u",
            str(IDEATION / "compare_historical_replays.py"),
            "--season",
            SEASON,
            "--pin",
            str(PIN_PATH),
            "--prefix-parity",
            str(S2_EVIDENCE_DIR / "prefix_parity.csv"),
            "--champion",
            str(directories["champion"]),
            "--paired-candidate",
            str(cand_paired_dir),
            "--guardrail-k3",
            str(k3_map_path),
            "--out",
            str(S2_EVIDENCE_DIR),
        ],
        cwd=REPO,
        env=env,
        check=True,
    )
    print(f"[complete] S-2 K=3 verification written to {S2_EVIDENCE_DIR}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--arm", choices=("champion", "candidate"))
    parser.add_argument("--calendar")
    parser.add_argument("--work", type=Path)
    parser.add_argument("--max-workers", type=int, default=4)
    args = parser.parse_args()
    if args.worker:
        if not (args.arm and args.calendar and args.work):
            parser.error("--worker requires --arm, --calendar, --work")
        _worker(args.arm, args.calendar, args.work)
    else:
        _orchestrate(args.max_workers)


if __name__ == "__main__":
    main()
