"""Run parallel S-1 paired evaluation and post-replay audits for Ticket #314 bundles."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys

from commands.run_stage_a_and_b import REPO
from run_s1_replay import model_version_hash, replay_directory, s1_protocol_hash

TOPIC = Path(__file__).resolve().parent
IDEATION = REPO / "docs/research/candidate-ideation"
NON_MINUTES = REPO / "docs/research/non-minutes-legacy-retest"
PROTOTYPE = IDEATION / "prototypes/afk310_bundles/prototypes.py"
REVIEWED_SHA256 = "53f4fcfb474c100ed053c2b8484d7348c6f7ec5b4f1600d4c9137eac805b4b6c"
AFK_ROOT = REPO / ".tmp/agent/explore-candidate/afk310"
FIXTURES_SRC = AFK_ROOT / "s1/fixtures"
CHAMP_S1_DIR = AFK_ROOT / "s1/replays/bundle_292_minutes_goals-gw01-38-e57fe6f1-f179dbd7"
EVIDENCE_ROOT = TOPIC / "evidence/bundles"

BUNDLES: tuple[str, ...] = (
    "bundle_310_all3",
    "bundle_310_goals_bonus",
    "bundle_310_goals_cameo",
    "bundle_310_bonus_cameo",
)


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO}:{IDEATION}:{NON_MINUTES}"
    return env


def _run(script: Path, *args: str, log_path: Path | None = None) -> None:
    cmd = [sys.executable, "-B", "-u", str(script), *args]
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8") as handle:
            subprocess.run(cmd, cwd=REPO, env=_env(), stdout=handle, stderr=subprocess.STDOUT, check=True)
    else:
        subprocess.run(cmd, cwd=REPO, env=_env(), check=True)


def _prepare_work(bundle: str) -> Path:
    work = AFK_ROOT / f"s1_w_{bundle}"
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


def _run_paired_bundle(bundle: str) -> tuple[str, Path, Path]:
    work = _prepare_work(bundle)
    print(f"[start] paired S-1 replay for {bundle} in {work}", flush=True)
    _run(
        IDEATION / "run_s1_replay.py",
        "--work", str(work),
        "--mode", "paired",
        "--champion-dir", str(CHAMP_S1_DIR),
        "--prototype", str(PROTOTYPE),
        "--variant", bundle,
        "--reviewed-sha256", REVIEWED_SHA256,
        log_path=work / "paired_replay.log",
    )
    protocol = s1_protocol_hash(work / "seed/seed_2024-25")
    model_digest = model_version_hash(bundle, REVIEWED_SHA256)
    paired_dir = replay_directory(work, bundle, 38, model_digest, protocol, paired=True)
    print(f"[done] paired S-1 replay for {bundle} -> {paired_dir}", flush=True)
    return bundle, work, paired_dir


def _audit_bundle(bundle: str, paired_dir: Path) -> None:
    ev_dir = EVIDENCE_ROOT / bundle
    ev_dir.mkdir(parents=True, exist_ok=True)
    print(f"[audit] {bundle} -> {ev_dir}", flush=True)
    _run(
        IDEATION / "audit_historical_prefix.py",
        "--champion", str(CHAMP_S1_DIR),
        "--candidate", str(paired_dir),
        "--prototype", str(PROTOTYPE),
        "--reviewed-sha256", REVIEWED_SHA256,
        "--out", str(ev_dir / "prefix_parity.csv"),
    )
    _run(
        TOPIC / "audit_projection_effects.py",
        "--champion", str(CHAMP_S1_DIR),
        "--candidate", str(paired_dir),
        "--variant", bundle,
        "--out", str(ev_dir / "projection_effects.json"),
    )
    _run(
        IDEATION / "compare_historical_replays.py",
        "--champion", str(CHAMP_S1_DIR),
        "--paired-candidate", str(paired_dir),
        "--out", str(ev_dir),
    )
    _run(
        NON_MINUTES / "export_development_weekly_scores.py",
        "--champion", str(CHAMP_S1_DIR),
        "--candidate", str(paired_dir),
        "--out", str(ev_dir / "common_state_weekly_scores.csv"),
    )
    shutil.copy2(paired_dir / "paired_scores.csv", ev_dir / "paired_scores.csv")
    print(f"[audit done] {bundle}", flush=True)


def main() -> None:
    actual_sha = sha256(PROTOTYPE.read_bytes()).hexdigest()
    if actual_sha != REVIEWED_SHA256:
        raise ValueError(f"Prototype SHA mismatch: {actual_sha} != {REVIEWED_SHA256}")

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_run_paired_bundle, BUNDLES))

    paired_dirs = {bundle: pdir for bundle, _, pdir in results}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(_audit_bundle, b, paired_dirs[b]) for b in BUNDLES]
        for f in futures:
            f.result()

    all_dir = EVIDENCE_ROOT / "all_bundles_summary"
    all_dir.mkdir(parents=True, exist_ok=True)
    compare_args: list[str] = ["--champion", str(CHAMP_S1_DIR)]
    prefix_args: list[str] = ["--champion", str(CHAMP_S1_DIR)]
    for b in BUNDLES:
        compare_args.extend(["--paired-candidate", str(paired_dirs[b])])
        prefix_args.extend(["--candidate", str(paired_dirs[b])])
    compare_args.extend(["--out", str(all_dir)])
    prefix_args.extend([
        "--prototype", str(PROTOTYPE),
        "--reviewed-sha256", REVIEWED_SHA256,
        "--out", str(all_dir / "prefix_parity.csv"),
    ])

    print("[combined] running compare_historical_replays & audit_historical_prefix", flush=True)
    _run(IDEATION / "compare_historical_replays.py", *compare_args)
    _run(IDEATION / "audit_historical_prefix.py", *prefix_args)
    print("[complete] all 4 S-1 bundle replays & audits finished", flush=True)


if __name__ == "__main__":
    main()
