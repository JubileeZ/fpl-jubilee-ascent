"""Run S-1 K=3 multi-calendar rolling guardrail for glm_def_l10_sup_k8 (ADR 0074 §4)."""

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

import pandas as pd

REPO = Path(__file__).resolve().parents[3]
TOPIC = Path(__file__).resolve().parent
IDEATION = REPO / "docs/research/candidate-ideation"
NON_MINUTES = REPO / "docs/research/non-minutes-legacy-retest"
for _p in (REPO, IDEATION, NON_MINUTES):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from backtesting.historical_qualification import get_guardrail_calendars  # noqa: E402
from commands.run_stage_a_and_b import _outcomes_for_gw  # noqa: E402
from compare_historical_replays import DAYS, _actuals, _load_guardrail  # noqa: E402
from historical_replay_inputs import SEASON, stage_s1_inputs  # noqa: E402
from run_s1_replay import (  # noqa: E402
    champion_factory,
    execute_replay,
    model_version_hash,
    reviewed_grid,
    s1_protocol_hash,
)

PROTOTYPE = IDEATION / "prototypes/sched_glm_def_sup/prototypes.py"
REVIEWED_SHA256 = "d3e86d878e23dbfe55942c2e33ded7d8e71fb8a8ab59a0efdb785b72151483ef"
VARIANT = "glm_def_l10_sup_k8"
WORK_ROOT = REPO / ".tmp/agent/sched-glm-def-sup-k3"
FIXTURES_WORK = WORK_ROOT / "s1_fixtures_src"
FREEZE_DIR = TOPIC / "evidence/freeze"
CHAMP_REF_SCORES = TOPIC / "evidence/champion/scores.csv"
CAND_PAIRED_SCORES = TOPIC / "evidence/standalone/glm_def_l10_sup_k8/paired_scores.csv"
CAND_PAIRED_SUMMARY = TOPIC / "evidence/standalone/glm_def_l10_sup_k8/paired_summary.json"


def _sub_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO}:{IDEATION}:{NON_MINUTES}"
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    env["NUMEXPR_NUM_THREADS"] = "1"
    return env


def _prepare_work(work: Path) -> Path:
    work.mkdir(parents=True, exist_ok=True)
    src_fixtures = FIXTURES_WORK / "fixtures"
    dst_fixtures = work / "fixtures"
    if not dst_fixtures.exists():
        shutil.copytree(src_fixtures, dst_fixtures)
    else:
        for src_file in src_fixtures.glob("*.json"):
            dst_file = dst_fixtures / src_file.name
            if not dst_file.exists():
                shutil.copy2(src_file, dst_file)
    return work


def _worker(arm: str, calendar_name: str, work: Path, variant: str) -> None:
    work = _prepare_work(work.resolve())
    manifest, seed = stage_s1_inputs(work)
    protocol = s1_protocol_hash(seed)
    calendar = get_guardrail_calendars(SEASON)[calendar_name]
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
        print(f"[skip] S-1 K=3 {arm} {calendar_name} already complete at {cal_out}", flush=True)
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
    print(f"[start] S-1 K=3 {arm} {cal_name} -> {work}", flush=True)
    with log_path.open("w", encoding="utf-8") as handle:
        subprocess.run(cmd, cwd=REPO, env=_sub_env(), stdout=handle, stderr=subprocess.STDOUT, check=True)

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
    print(f"[done] S-1 K=3 {arm} {cal_name} -> {cal_out}", flush=True)
    return arm, cal_name, cal_out


def _orchestrate(variant: str, max_workers: int) -> None:
    actual_sha = sha256(PROTOTYPE.read_bytes()).hexdigest()
    if actual_sha != REVIEWED_SHA256:
        raise ValueError(f"Prototype SHA mismatch: {actual_sha} != {REVIEWED_SHA256}")

    FIXTURES_WORK.mkdir(parents=True, exist_ok=True)
    stage_s1_inputs(FIXTURES_WORK)

    calendars = list(get_guardrail_calendars(SEASON))
    jobs = [
        (arm, cal_name, WORK_ROOT / f"s1_w_{arm}_{cal_name}")
        for arm in ("champion", "candidate")
        for cal_name in calendars
    ]

    results: dict[tuple[str, str], Path] = {}
    with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as pool:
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

    players, outcomes = _actuals(SEASON)
    champ_scores = pd.read_csv(CHAMP_REF_SCORES)
    cand_scores = pd.read_csv(CAND_PAIRED_SCORES)
    outcomes_by_gw = {gw: _outcomes_for_gw(SEASON, gw) for gw in DAYS}
    model, guardrail = _load_guardrail(
        k3_map_path,
        SEASON,
        players,
        outcomes,
        champ_scores,
        {variant: cand_scores},
        outcomes_by_gw,
    )

    verify_dir = FREEZE_DIR / "s1_k3_verify"
    verify_dir.mkdir(parents=True, exist_ok=True)
    (verify_dir / "guardrail_summary.json").write_text(
        json.dumps({model: guardrail}, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    paired_rows = json.loads(CAND_PAIRED_SUMMARY.read_text(encoding="utf-8"))
    for row in paired_rows:
        if row.get("model") == model:
            row["guardrail_passed"] = bool(guardrail["passed"])
    (verify_dir / "paired_summary.json").write_text(
        json.dumps(paired_rows, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"[complete] S-1 K=3 verification written to {verify_dir}", flush=True)
    print(json.dumps(guardrail, indent=2, sort_keys=True), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--arm", choices=("champion", "candidate"))
    parser.add_argument("--calendar")
    parser.add_argument("--work", type=Path)
    parser.add_argument("--variant", default=VARIANT)
    parser.add_argument("--max-workers", type=int, default=2)
    args = parser.parse_args()
    if args.worker:
        if not (args.arm and args.calendar and args.work):
            parser.error("--worker requires --arm, --calendar, --work")
        _worker(args.arm, args.calendar, args.work, args.variant)
    else:
        _orchestrate(args.variant, args.max_workers)


if __name__ == "__main__":
    main()
