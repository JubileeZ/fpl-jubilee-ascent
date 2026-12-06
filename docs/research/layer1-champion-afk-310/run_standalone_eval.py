"""Run sequential S-1 paired evaluation and evidence persistence for Ticket #313."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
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
EVIDENCE_ROOT = TOPIC / "evidence/standalone"


@dataclass(frozen=True)
class LaneSpec:
    idea_id: str
    prototype_path: Path
    reviewed_sha256: str
    variants: tuple[str, ...]


LANES: tuple[LaneSpec, ...] = (
    LaneSpec(
        "L1-01",
        IDEATION / "prototypes/afk310_nonstart_cameo_eb/prototypes.py",
        "87e2995000d65fc51974e80e68c91302d4128686a2bbe28a5430ac005714a8ed",
        ("ns_cameo_d85_k2", "ns_cameo_d88_k3", "ns_cameo_d90_k4"),
    ),
    LaneSpec(
        "L1-02",
        IDEATION / "prototypes/afk310_ext38_norm_pos_xg/prototypes.py",
        "68fc7db0e91a1a73e2b87ef38257b8af94e1db87cab0ea6a2c578443df646440",
        ("ext38_norm_k16_8_8", "ext38_norm_k16_10_12", "ext38_norm_k16_12_16"),
    ),
    LaneSpec(
        "L1-03",
        IDEATION / "prototypes/afk310_fpl_bps_rule_res/prototypes.py",
        "ed8fae7f7b9fdb98129e2c3012fe7608b366a4d5dd0e202514f46dbb753c01cf",
        ("bps_rule_pure", "bps_rule_cres_a25", "bps_rule_res_k1200"),
    ),
    LaneSpec(
        "L1-04",
        IDEATION / "prototypes/afk310_m1_gkp_soft/prototypes.py",
        "b8e7aae47163d4c3f266667fc4226ed69814ca7e4604d290654999a897713cb9",
        ("m1_gkp_soft_w35", "m1_gkp_soft_w50"),
    ),
    LaneSpec(
        "L1-05",
        IDEATION / "prototypes/afk310_ext20_oop_def_xg/prototypes.py",
        "c83d72b779907808fc956ff66518f84215644091f9b6a6af03f2863904f1a9da",
        ("ext20_t15_k1200_g20", "ext20_t15_k800_g20", "ext20_t18_k800_g25"),
    ),
)


def _run(script: Path, *args: str) -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO}:{IDEATION}:{NON_MINUTES}"
    subprocess.run([sys.executable, "-B", "-u", str(script), *args], cwd=REPO, env=env, check=True)


def run_lane(lane: LaneSpec, work: Path, champion_dir: Path, protocol: str) -> None:
    actual_sha = sha256(lane.prototype_path.read_bytes()).hexdigest()
    if actual_sha != lane.reviewed_sha256:
        raise ValueError(f"{lane.idea_id} prototype SHA mismatch: {actual_sha} != {lane.reviewed_sha256}")

    for variant in lane.variants:
        ev_dir = EVIDENCE_ROOT / variant
        ev_dir.mkdir(parents=True, exist_ok=True)
        model_digest = model_version_hash(variant, lane.reviewed_sha256)
        paired_dir = replay_directory(work, variant, 38, model_digest, protocol, paired=True)

        print(f"=== [{lane.idea_id}] Running {variant} paired replay ===", flush=True)
        _run(
            IDEATION / "run_s1_replay.py",
            "--work", str(work),
            "--mode", "paired",
            "--champion-dir", str(champion_dir),
            "--prototype", str(lane.prototype_path),
            "--variant", variant,
            "--reviewed-sha256", lane.reviewed_sha256,
        )

        print(f"=== [{lane.idea_id}] Auditing {variant} prefix & projection effects ===", flush=True)
        _run(
            IDEATION / "audit_historical_prefix.py",
            "--champion", str(champion_dir),
            "--candidate", str(paired_dir),
            "--prototype", str(lane.prototype_path),
            "--reviewed-sha256", lane.reviewed_sha256,
            "--out", str(ev_dir / "prefix_parity.csv"),
        )
        _run(
            TOPIC / "audit_projection_effects.py",
            "--champion", str(champion_dir),
            "--candidate", str(paired_dir),
            "--variant", variant,
            "--out", str(ev_dir / "projection_effects.json"),
        )
        _run(
            IDEATION / "compare_historical_replays.py",
            "--champion", str(champion_dir),
            "--paired-candidate", str(paired_dir),
            "--out", str(ev_dir),
        )
        _run(
            NON_MINUTES / "export_development_weekly_scores.py",
            "--champion", str(champion_dir),
            "--candidate", str(paired_dir),
            "--out", str(ev_dir / "common_state_weekly_scores.csv"),
        )
        shutil.copy2(paired_dir / "paired_scores.csv", ev_dir / "paired_scores.csv")
        print(f"=== [{lane.idea_id}] Completed {variant} -> {ev_dir} ===", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--champion-dir", type=Path, required=True)
    parser.add_argument("--ideas", nargs="*", default=[lane.idea_id for lane in LANES])
    args = parser.parse_args()

    work = args.work.resolve()
    champion_dir = args.champion_dir.resolve()
    protocol = s1_protocol_hash(work / "seed/seed_2024-25")
    wanted = set(args.ideas)
    for lane in LANES:
        if lane.idea_id in wanted:
            run_lane(lane, work, champion_dir, protocol)


if __name__ == "__main__":
    main()
