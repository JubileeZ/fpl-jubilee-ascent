"""Run S-1 K=3 multi-calendar rolling guardrail in isolated parallel batches (ADR 0074 §4)."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from backtesting.historical_qualification import get_guardrail_calendars
from commands.run_stage_a_and_b import REPO
from historical_replay_inputs import SEASON, stage_s1_inputs
from run_s1_replay import (
    champion_factory,
    execute_replay,
    model_version_hash,
    reviewed_grid,
    s1_protocol_hash,
)

TOPIC = Path(__file__).resolve().parent
IDEATION = REPO / "docs/research/candidate-ideation"
NON_MINUTES = REPO / "docs/research/non-minutes-legacy-retest"
PROTOTYPE = IDEATION / "prototypes/afk310_bundles/prototypes.py"
REVIEWED_SHA256 = "53f4fcfb474c100ed053c2b8484d7348c6f7ec5b4f1600d4c9137eac805b4b6c"
AFK_ROOT = REPO / ".tmp/agent/explore-candidate/afk310"
FIXTURES_SRC = AFK_ROOT / "s1/fixtures"
CHAMP_S1_DIR = AFK_ROOT / "s1/replays/bundle_292_minutes_goals-gw01-38-e57fe6f1-f179dbd7"
FREEZE_DIR = TOPIC / "evidence/freeze"
SELECTED_VARIANT = "bundle_310_all3"


def _prepare_work(work: Path) -> Path:
    work.mkdir(parents=True, exist_ok=True)
    dst_fixtures = work / "fixtures"
    if not dst_fixtures.exists():
        shutil.copytree(FIXTURES_SRC, dst_fixtures)
    else:
        for src_file in FIXTURES_SRC.glob("*.json"):
            dst_file = dst_fixtures / src_file.name
            if not dst_file.exists():
                shutil.copy2(src_file, dst_file)
    return work


def _worker(arm: str, calendar_name: str, work: Path, variant: str) -> None:
    work = _prepare_work(work.resolve())
    manifest, seed = stage_s1_inputs(work)
    protocol = s1_protocol_hash(seed)
    calendars = get_guardrail_calendars(SEASON)
    calendar = calendars[calendar_name]
    if arm == "champion":
        name, factory, source_digest = champion_factory()
    else:
        grid = reviewed_grid(PROTOTYPE, REVIEWED_SHA256)
        name = variant
        factory = grid[variant]
        source_digest = REVIEWED_SHA256
    model_digest = model_version_hash(name, source_digest)
    cal_out = (
        work
        / "guardrail_k3"
        / calendar_name
        / f"{name}-gw01-38-{model_digest[:8]}-{protocol[:8]}"
    )
    if (cal_out / "scores.csv").is_file():
        print(f"[skip] {arm} {calendar_name} already complete at {cal_out}", flush=True)
        return
    execute_replay(
        name,
        factory,
        source_digest,
        work,
        SEASON,
        manifest,
        seed,
        38,
        model_digest,
        protocol,
        chip_calendar=calendar,
        output_dir=cal_out,
    )


def _run_job(arm: str, cal_name: str, work: Path, variant: str) -> tuple[str, str, Path]:
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO}:{IDEATION}:{NON_MINUTES}"
    log_path = work / f"k3_{arm}_{cal_name}.log"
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
        "--variant",
        variant,
    ]
    print(f"[start] K=3 {arm} {cal_name} -> {work}", flush=True)
    with log_path.open("w", encoding="utf-8") as handle:
        subprocess.run(cmd, cwd=REPO, env=env, stdout=handle, stderr=subprocess.STDOUT, check=True)

    if arm == "champion":
        name, _, source_digest = champion_factory()
    else:
        name, source_digest = variant, REVIEWED_SHA256
    protocol = s1_protocol_hash(work / "seed/seed_2024-25")
    model_digest = model_version_hash(name, source_digest)
    cal_out = (
        work
        / "guardrail_k3"
        / cal_name
        / f"{name}-gw01-38-{model_digest[:8]}-{protocol[:8]}"
    )
    print(f"[done] K=3 {arm} {cal_name} -> {cal_out}", flush=True)
    return arm, cal_name, cal_out


def _orchestrate(variant: str, max_workers: int) -> None:
    actual_sha = sha256(PROTOTYPE.read_bytes()).hexdigest()
    if actual_sha != REVIEWED_SHA256:
        raise ValueError(f"Prototype SHA mismatch: {actual_sha} != {REVIEWED_SHA256}")

    calendars = list(get_guardrail_calendars(SEASON))
    jobs: list[tuple[str, str, Path]] = []
    for arm in ("champion", "candidate"):
        for cal_name in calendars:
            work = AFK_ROOT / f"s1_k3_w_{arm}_{cal_name}"
            jobs.append((arm, cal_name, work))

    results: dict[tuple[str, str], Path] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_run_job, arm, cal_name, work, variant) for arm, cal_name, work in jobs]
        for fut in futures:
            arm, cal_name, cal_out = fut.result()
            results[(arm, cal_name)] = cal_out

    FREEZE_DIR.mkdir(parents=True, exist_ok=True)
    k3_map = {
        cal_name: {
            "champion_dir": str(results[("champion", cal_name)]),
            "candidate_dir": str(results[("candidate", cal_name)]),
        }
        for cal_name in calendars
    }
    k3_map_path = FREEZE_DIR / "s1_k3_map.json"
    k3_map_path.write_text(json.dumps(k3_map, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    for cal_name in calendars:
        for arm in ("champion", "candidate"):
            shutil.copy2(
                results[(arm, cal_name)] / "scores.csv",
                FREEZE_DIR / f"k3_{cal_name}_{arm}_scores.csv",
            )

    cand_work = AFK_ROOT / f"s1_w_{variant}"
    cand_protocol = s1_protocol_hash(cand_work / "seed/seed_2024-25")
    cand_model_digest = model_version_hash(variant, REVIEWED_SHA256)
    cand_paired_dir = (
        cand_work
        / "paired"
        / f"{variant}-gw01-38-{cand_model_digest[:8]}-{cand_protocol[:8]}"
    )

    verify_dir = FREEZE_DIR / "s1_k3_verify"
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO}:{IDEATION}:{NON_MINUTES}"
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-u",
            str(IDEATION / "compare_historical_replays.py"),
            "--champion",
            str(CHAMP_S1_DIR),
            "--paired-candidate",
            str(cand_paired_dir),
            "--guardrail-k3",
            str(k3_map_path),
            "--out",
            str(verify_dir),
        ],
        cwd=REPO,
        env=env,
        check=True,
    )
    print(f"[complete] S-1 K=3 verification written to {verify_dir}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--arm", choices=("champion", "candidate"))
    parser.add_argument("--calendar")
    parser.add_argument("--work", type=Path)
    parser.add_argument("--variant", default=SELECTED_VARIANT)
    parser.add_argument("--max-workers", type=int, default=4)
    args = parser.parse_args()
    if args.worker:
        if not (args.arm and args.calendar and args.work):
            parser.error("--worker requires --arm, --calendar, --work")
        _worker(args.arm, args.calendar, args.work, args.variant)
    else:
        _orchestrate(args.variant, args.max_workers)


if __name__ == "__main__":
    main()
