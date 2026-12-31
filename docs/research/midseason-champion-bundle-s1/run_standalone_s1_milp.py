"""Resumable serial-safe S-1 certified paired MILP sweep for Map #476 Track 1.3 (Phase 1.3A).

Strictly evaluates 2025-26 (S-1 Dev, seed 2024-25) only:
- Zero S-2 (2024-25) looks spent.
- Zero 2026-27 (S) touches.
- Host concurrency: serial-safe (max_concurrent_runs = 1; 4 physical cores / 16 GiB RAM),
  BLAS single-threaded, HiGHS threads=1, target_gap=0.0.
- Builds/reuses Champion (`glm_def_l10_sup_k8`) 38-GW rolling pre_state bank once, then runs
  all 10 standalone candidates sequentially, updating `standalone_s1_summary.csv` after each.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pandas as pd

REPO = Path(__file__).resolve().parents[3]
IDEATION = REPO / "docs/research/candidate-ideation"
NON_MINUTES = REPO / "docs/research/non-minutes-legacy-retest"
AFK310_TOPIC = REPO / "docs/research/layer1-champion-afk-310"
for _p in (REPO, IDEATION, NON_MINUTES):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from run_s1_replay import (  # noqa: E402
    champion_factory,
    model_version_hash,
    replay_directory,
    s1_protocol_hash,
    stage_s1_inputs,
)

TOPIC = Path(__file__).resolve().parent
WORK_ROOT = REPO / ".tmp/agent/midseason-bundle-s1-milp"
EVIDENCE_ROOT = TOPIC / "evidence"
STANDALONE_EVIDENCE = EVIDENCE_ROOT / "standalone"
SUMMARY_PATH = TOPIC / "standalone_s1_summary.csv"
PROTOTYPE_RELPATH = "docs/research/midseason-champion-bundle-s1/prototypes.py"
REVIEWED_SHA256 = "e688d0509725dad03f4b198b3e92378a66cf2dd1c82aaa502c55b97c4c5bf3f3"


@dataclass(frozen=True)
class VariantSpec:
    variant: str
    arm_group: str


SPECS: tuple[VariantSpec, ...] = (
    VariantSpec("arm3_gk_saves_pen_midcs", "arm3_gk_mid_def"),
    VariantSpec("arm3_mid_cs_glm_only", "arm3_mid_cs"),
    VariantSpec("arm3_gk_saves_k1800", "arm3_gk_saves"),
    VariantSpec("arm2_cal_rate", "arm2_cal_rate"),
    VariantSpec("arm2_ast86_half_only", "arm2_ast86"),
    VariantSpec("arm2_cal_rate_ast86_half", "arm2_cal_rate_ast86"),
    VariantSpec("arm1_bonus_bugfix", "arm1_bonus_bugfix"),
    VariantSpec("arm1_bonus_adr86_a30", "arm1_bonus_adr86"),
    VariantSpec("arm1_bonus_adr86_a45", "arm1_bonus_adr86"),
    VariantSpec("arm4_dc_split_k180", "arm4_defcon"),
)


def _sub_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO}:{IDEATION}:{NON_MINUTES}"
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    env["NUMEXPR_NUM_THREADS"] = "1"
    return env


def _run_py(script: Path, *args: str, log_path: Path | None = None) -> None:
    cmd = [sys.executable, "-B", "-u", str(script), *args]
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8") as handle:
            subprocess.run(cmd, cwd=REPO, env=_sub_env(), stdout=handle, stderr=subprocess.STDOUT, check=True)
    else:
        subprocess.run(cmd, cwd=REPO, env=_sub_env(), check=True)


def verify_prototype_digest() -> Path:
    proto_path = REPO / PROTOTYPE_RELPATH
    actual = sha256(proto_path.read_bytes()).hexdigest()
    if actual != REVIEWED_SHA256:
        raise ValueError(f"Prototype SHA mismatch for {proto_path}: {actual} != {REVIEWED_SHA256}")
    return proto_path


def ensure_champion_rolling() -> tuple[Path, str]:
    champ_name, _, champ_source = champion_factory()
    champ_ver = model_version_hash(champ_name, champ_source)
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    _, seed = stage_s1_inputs(WORK_ROOT)
    protocol = s1_protocol_hash(seed)
    champ_dir = replay_directory(WORK_ROOT, champ_name, 38, champ_ver, protocol, paired=False)
    scores_file = champ_dir / "scores.csv"
    valid = False
    if scores_file.is_file():
        df = pd.read_csv(scores_file)
        if (
            len(df) == 38
            and str(df.at[0, "model"]) == champ_name
            and str(df.at[0, "source_sha256"]) == champ_source
            and str(df.at[0, "model_version_hash"]) == champ_ver
            and str(df.at[0, "protocol_hash"]) == protocol
        ):
            valid = True
    if not valid:
        print(f"[champion] running rolling S-1 replay for {champ_name} in {WORK_ROOT}", flush=True)
        _run_py(
            IDEATION / "run_s1_replay.py",
            "--work", str(WORK_ROOT),
            "--mode", "rolling",
            log_path=WORK_ROOT / "champion_rolling.log",
        )
    else:
        print(f"[champion] reusing verified rolling bank at {champ_dir}", flush=True)
    ev_champ = EVIDENCE_ROOT / "champion"
    ev_champ.mkdir(parents=True, exist_ok=True)
    shutil.copy2(scores_file, ev_champ / "scores.csv")
    return champ_dir, protocol


def _evidence_complete(ev_dir: Path) -> bool:
    required = (
        ev_dir / "prefix_parity.csv",
        ev_dir / "projection_effects.json",
        ev_dir / "paired_summary.json",
        ev_dir / "projection_guards.csv",
        ev_dir / "common_state_weekly_scores.csv",
        ev_dir / "paired_scores.csv",
    )
    return all(path.is_file() for path in required)


def _metric_estimate(guards_df: pd.DataFrame, metric: str) -> float:
    sub = guards_df.loc[guards_df["metric_name"] == metric, "estimate"]
    return float(sub.iloc[0]) if not sub.empty else float("nan")


def summarize_stage1(specs: tuple[VariantSpec, ...]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for spec in specs:
        ev_dir = STANDALONE_EVIDENCE / spec.variant
        if not _evidence_complete(ev_dir):
            continue
        paired = json.loads((ev_dir / "paired_summary.json").read_text(encoding="utf-8"))[0]
        guards = pd.read_csv(ev_dir / "projection_guards.csv")
        prefix = pd.read_csv(ev_dir / "prefix_parity.csv")
        effects = json.loads((ev_dir / "projection_effects.json").read_text(encoding="utf-8"))

        guards_passed_count = int(guards["passed"].astype(bool).sum())
        guards_total_count = int(len(guards))
        prefix_rows_ok = int(
            (prefix["solver_forecast_hash_match"].astype(bool) & prefix["settled_outcome_match"].astype(bool)).sum()
        )
        prefix_total_rows = int(len(prefix))
        tiered_ok = bool(paired["tiered_projection_guards_ok"])
        inert = bool(effects["inert"])
        delta_blend50 = float(paired["sum_delta_blend50"])
        delta_realized = float(paired["sum_delta_realized"])
        computed_pool = bool(
            delta_blend50 > 0.0
            and delta_realized >= 0.0
            and tiered_ok
            and prefix_rows_ok == 14
            and not inert
        )
        reported_pool = paired.get("bundle_pool_eligible")
        bundle_pool_eligible = bool(reported_pool) if reported_pool is not None else computed_pool
        if reported_pool is not None and bool(reported_pool) != computed_pool:
            print(
                f"[warn] {spec.variant}: paired.bundle_pool_eligible={reported_pool} != computed={computed_pool}",
                flush=True,
            )
        rows.append(
            {
                "variant": spec.variant,
                "arm_group": spec.arm_group,
                "prototype_path": PROTOTYPE_RELPATH,
                "source_sha256": REVIEWED_SHA256,
                "sum_delta_blend50": delta_blend50,
                "sum_delta_realized": delta_realized,
                "sum_delta_process": float(paired["sum_delta_process"]),
                "sum_delta_hgw_decayed_blend50": float(paired["sum_delta_hgw_decayed_blend50"]),
                "sum_delta_hgw_decayed_realized": float(paired["sum_delta_hgw_decayed_realized"]),
                "sum_delta_hgw_decayed_process": float(paired["sum_delta_hgw_decayed_process"]),
                "nonzero_delta_gws_blend50": int(paired["nonzero_delta_gws_blend50"]),
                "hac_p_sup_blend50": float(paired["hac_p_sup_blend50"]),
                "guards_passed_count": guards_passed_count,
                "guards_total_count": guards_total_count,
                "tiered_projection_guards_ok": tiered_ok,
                "hard_core_guards_ok": bool(paired["hard_core_guards_ok"]),
                "micro_event_tail_ok": bool(paired["micro_event_tail_ok"]),
                "prefix_rows_ok": prefix_rows_ok,
                "prefix_total_rows": prefix_total_rows,
                "points_mse_delta": _metric_estimate(guards, "points_mse"),
                "minutes_mae_delta": _metric_estimate(guards, "minutes_mae"),
                "max_playable_shift": float(effects["max_playable_shift"]),
                "decision_max_playable_shift": float(effects["decision_max_playable_shift"]),
                "changed_decision_rows": int(effects["changed_decision_rows"]),
                "inert": inert,
                "s1_dev_gate_status": str(paired["s1_dev_gate_status"]),
                "bundle_pool_eligible": bundle_pool_eligible,
                "bundle_pool_computed": computed_pool,
            }
        )
    frame = pd.DataFrame(rows)
    SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(SUMMARY_PATH, index=False)
    return frame


def _run_one_variant(spec: VariantSpec, proto_path: Path, champ_dir: Path, protocol: str) -> None:
    ev_dir = STANDALONE_EVIDENCE / spec.variant
    if _evidence_complete(ev_dir):
        print(f"[skip] {spec.variant} evidence already complete at {ev_dir}", flush=True)
        return
    ev_dir.mkdir(parents=True, exist_ok=True)
    model_digest = model_version_hash(spec.variant, REVIEWED_SHA256)
    paired_dir = replay_directory(WORK_ROOT, spec.variant, 38, model_digest, protocol, paired=True)

    if not (paired_dir / "paired_scores.csv").is_file():
        print(f"[start] {spec.variant} paired S-1 MILP (serial-safe)...", flush=True)
        _run_py(
            IDEATION / "run_s1_replay.py",
            "--work", str(WORK_ROOT),
            "--mode", "paired",
            "--champion-dir", str(champ_dir),
            "--prototype", str(proto_path),
            "--variant", spec.variant,
            "--reviewed-sha256", REVIEWED_SHA256,
            log_path=WORK_ROOT / f"{spec.variant}_paired.log",
        )
    else:
        print(f"[reuse] {spec.variant} paired replay in {paired_dir}", flush=True)

    print(f"[audit] {spec.variant} -> {ev_dir}", flush=True)
    _run_py(
        IDEATION / "audit_historical_prefix.py",
        "--champion", str(champ_dir),
        "--candidate", str(paired_dir),
        "--prototype", str(proto_path),
        "--reviewed-sha256", REVIEWED_SHA256,
        "--out", str(ev_dir / "prefix_parity.csv"),
    )
    _run_py(
        AFK310_TOPIC / "audit_projection_effects.py",
        "--champion", str(champ_dir),
        "--candidate", str(paired_dir),
        "--variant", spec.variant,
        "--out", str(ev_dir / "projection_effects.json"),
    )
    _run_py(
        IDEATION / "compare_historical_replays.py",
        "--champion", str(champ_dir),
        "--paired-candidate", str(paired_dir),
        "--out", str(ev_dir),
    )
    _run_py(
        NON_MINUTES / "export_development_weekly_scores.py",
        "--champion", str(champ_dir),
        "--candidate", str(paired_dir),
        "--out", str(ev_dir / "common_state_weekly_scores.csv"),
    )
    shutil.copy2(paired_dir / "paired_scores.csv", ev_dir / "paired_scores.csv")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--champ-only", action="store_true")
    parser.add_argument("--variants", nargs="*")
    args = parser.parse_args()

    if args.variants:
        wanted = set(args.variants)
        selected = tuple(s for s in SPECS if s.variant in wanted)
        if len(selected) != len(wanted):
            missing = sorted(wanted - {s.variant for s in selected})
            raise ValueError(f"Unknown variants: {missing}")
    else:
        selected = SPECS

    proto_path = verify_prototype_digest()
    champ_dir, protocol = ensure_champion_rolling()
    if args.champ_only:
        print(json.dumps({"champion_dir": str(champ_dir), "protocol": protocol, "max_concurrent_runs": 1}, indent=2))
        return

    print(f"[sweep] mode=serial-safe max_concurrent_runs=1 variants={len(selected)}", flush=True)
    for idx, spec in enumerate(selected, start=1):
        _run_one_variant(spec, proto_path, champ_dir, protocol)
        frame = summarize_stage1(SPECS)
        row = frame.loc[frame["variant"] == spec.variant]
        if not row.empty:
            r = row.iloc[0]
            print(
                f"[{idx}/{len(selected)}] {spec.variant}: "
                f"blend50={r['sum_delta_blend50']:+.2f} "
                f"real={r['sum_delta_realized']:+.1f} "
                f"proc={r['sum_delta_process']:+.2f} "
                f"nz={int(r['nonzero_delta_gws_blend50'])} "
                f"p={r['hac_p_sup_blend50']:.4f} "
                f"guards={int(r['guards_passed_count'])}/{int(r['guards_total_count'])} "
                f"pfx={int(r['prefix_rows_ok'])}/{int(r['prefix_total_rows'])} "
                f"inert={bool(r['inert'])} "
                f"gate={r['s1_dev_gate_status']} "
                f"pool={bool(r['bundle_pool_eligible'])}",
                flush=True,
            )

    summary = summarize_stage1(SPECS)
    print(f"\n[summary] wrote {len(summary)} rows to {SUMMARY_PATH}", flush=True)
    if not summary.empty:
        cols = [
            "variant",
            "arm_group",
            "sum_delta_blend50",
            "sum_delta_realized",
            "nonzero_delta_gws_blend50",
            "hac_p_sup_blend50",
            "guards_passed_count",
            "prefix_rows_ok",
            "inert",
            "s1_dev_gate_status",
            "bundle_pool_eligible",
        ]
        print(summary[cols].to_string(index=False), flush=True)


if __name__ == "__main__":
    main()
