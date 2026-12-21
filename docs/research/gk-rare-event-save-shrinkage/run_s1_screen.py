"""Run Workstream 2.2 (#398) S-1 (2025-26) ADR 0074 paired screen & ADR 0075 bundle check.

Strictly evaluates 2025-26 (S-1) only: zero S-2 (2024-25) looks, zero 2026-27 touches.
Follows docs/agents/compute-scaling.md (High-spec host: max_concurrent_runs = 4, isolated-work).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading

import pandas as pd

REPO = Path(__file__).resolve().parents[3]
TOPIC = Path(__file__).resolve().parent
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

CANDIDATE_MODEL_PATH = TOPIC / "candidate_model.py"
CANDIDATE_MODEL_REL = str(CANDIDATE_MODEL_PATH.relative_to(REPO))
WORK_ROOT = REPO / ".tmp/agent/gk-shrink-s1"
CHAMP_WORK = WORK_ROOT / "champ_work"
EVIDENCE_ROOT = TOPIC / "evidence"
STANDALONE_EVIDENCE = EVIDENCE_ROOT / "standalone"
BUNDLE_EVIDENCE = EVIDENCE_ROOT / "bundles"
STANDALONE_SUMMARY_PATH = TOPIC / "s1_standalone_summary.csv"
BUNDLE_SUMMARY_PATH = TOPIC / "s1_bundle_summary.csv"
MIN_AVAIL_GIB = 3.0


@dataclass(frozen=True)
class VariantSpec:
    variant: str
    family: str
    slot_dir: str


STANDALONE_SPECS: tuple[VariantSpec, ...] = (
    VariantSpec("a1_rare_kinf", "A1", "w_0"),
    VariantSpec("a2_saves_k1800", "A2", "w_1"),
    VariantSpec("a2_saves_k1080", "A2", "w_2"),
    VariantSpec("a1_rare_k3600", "A1", "w_3"),
)

BUNDLE_MAP: dict[tuple[str, str], str] = {
    ("a1_rare_k3600", "a2_saves_k1080"): "bundle_a1_k3600_a2_k1080",
    ("a1_rare_k3600", "a2_saves_k1800"): "bundle_a1_k3600_a2_k1800",
    ("a1_rare_kinf", "a2_saves_k1080"): "bundle_a1_kinf_a2_k1080",
    ("a1_rare_kinf", "a2_saves_k1800"): "bundle_a1_kinf_a2_k1800",
}

SUMMARY_COLS: tuple[str, ...] = (
    "variant",
    "family",
    "prototype_path",
    "source_sha256",
    "sum_delta_blend50",
    "sum_delta_realized",
    "sum_delta_process",
    "sum_delta_hgw_decayed_blend50",
    "sum_delta_hgw_decayed_realized",
    "sum_delta_hgw_decayed_process",
    "nonzero_delta_gws_blend50",
    "hac_p_sup_blend50",
    "guards_passed_count",
    "guards_total_count",
    "tiered_projection_guards_ok",
    "hard_core_guards_ok",
    "micro_event_tail_ok",
    "prefix_rows_ok",
    "prefix_total_rows",
    "points_mse_delta",
    "minutes_mae_delta",
    "max_playable_shift",
    "decision_max_playable_shift",
    "changed_decision_rows",
    "inert",
    "s1_dev_gate_status",
    "bundle_pool_eligible",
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


def _avail_ram_gib() -> float:
    for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / (1024.0 * 1024.0)
    return 999.0


class _RamGate:
    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._active = 0

    def acquire(self) -> None:
        with self._cond:
            while self._active > 0 and _avail_ram_gib() < MIN_AVAIL_GIB:
                self._cond.wait(timeout=5.0)
            self._active += 1

    def release(self) -> None:
        with self._cond:
            self._active -= 1
            self._cond.notify_all()


def _prepare_worker_fixtures(slot_work: Path) -> None:
    slot_work.mkdir(parents=True, exist_ok=True)
    src_fixtures = CHAMP_WORK / "fixtures"
    dst_fixtures = slot_work / "fixtures"
    if not src_fixtures.exists():
        return
    if not dst_fixtures.exists():
        shutil.copytree(src_fixtures, dst_fixtures)
    else:
        for src_file in src_fixtures.glob("*.json"):
            dst_file = dst_fixtures / src_file.name
            if not dst_file.exists():
                shutil.copy2(src_file, dst_file)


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


def ensure_champion_rolling() -> tuple[Path, str]:
    champ_name, _, champ_source = champion_factory()
    champ_ver = model_version_hash(champ_name, champ_source)
    CHAMP_WORK.mkdir(parents=True, exist_ok=True)
    _, seed = stage_s1_inputs(CHAMP_WORK)
    protocol = s1_protocol_hash(seed)
    champ_dir = replay_directory(CHAMP_WORK, champ_name, 38, champ_ver, protocol, paired=False)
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
        print(f"[champion] running rolling S-1 replay for {champ_name} in {CHAMP_WORK}", flush=True)
        _run_py(
            IDEATION / "run_s1_replay.py",
            "--work",
            str(CHAMP_WORK),
            "--mode",
            "rolling",
            log_path=CHAMP_WORK / "champion_rolling.log",
        )
    else:
        print(f"[champion] reusing verified rolling bank at {champ_dir}", flush=True)
    ev_champ = EVIDENCE_ROOT / "champion"
    ev_champ.mkdir(parents=True, exist_ok=True)
    shutil.copy2(scores_file, ev_champ / "scores.csv")
    return champ_dir, protocol


def _run_one_variant(
    variant: str,
    ev_dir: Path,
    reviewed_sha256: str,
    champ_dir: Path,
    protocol: str,
    slot_work: Path,
    ram_gate: _RamGate,
) -> Path:
    if _evidence_complete(ev_dir):
        print(f"[skip] {variant} evidence already complete at {ev_dir}", flush=True)
        return ev_dir
    ev_dir.mkdir(parents=True, exist_ok=True)
    model_digest = model_version_hash(variant, reviewed_sha256)

    _prepare_worker_fixtures(slot_work)
    paired_dir = replay_directory(slot_work, variant, 38, model_digest, protocol, paired=True)
    if not (paired_dir / "paired_scores.csv").is_file():
        ram_gate.acquire()
        try:
            avail = _avail_ram_gib()
            print(f"[start] {variant} paired S-1 in {slot_work} (avail_ram={avail:.1f} GiB)", flush=True)
            _run_py(
                IDEATION / "run_s1_replay.py",
                "--work",
                str(slot_work),
                "--mode",
                "paired",
                "--champion-dir",
                str(champ_dir),
                "--prototype",
                str(CANDIDATE_MODEL_PATH),
                "--variant",
                variant,
                "--reviewed-sha256",
                reviewed_sha256,
                log_path=slot_work / f"{variant}_paired.log",
            )
        finally:
            ram_gate.release()
    else:
        print(f"[reuse] {variant} paired replay in {paired_dir}", flush=True)

    print(f"[audit] {variant} -> {ev_dir}", flush=True)
    _run_py(
        IDEATION / "audit_historical_prefix.py",
        "--champion",
        str(champ_dir),
        "--candidate",
        str(paired_dir),
        "--prototype",
        str(CANDIDATE_MODEL_PATH),
        "--reviewed-sha256",
        reviewed_sha256,
        "--out",
        str(ev_dir / "prefix_parity.csv"),
    )
    _run_py(
        AFK310_TOPIC / "audit_projection_effects.py",
        "--champion",
        str(champ_dir),
        "--candidate",
        str(paired_dir),
        "--variant",
        variant,
        "--out",
        str(ev_dir / "projection_effects.json"),
    )
    _run_py(
        IDEATION / "compare_historical_replays.py",
        "--champion",
        str(champ_dir),
        "--paired-candidate",
        str(paired_dir),
        "--out",
        str(ev_dir),
    )
    _run_py(
        NON_MINUTES / "export_development_weekly_scores.py",
        "--champion",
        str(champ_dir),
        "--candidate",
        str(paired_dir),
        "--out",
        str(ev_dir / "common_state_weekly_scores.csv"),
    )
    shutil.copy2(paired_dir / "paired_scores.csv", ev_dir / "paired_scores.csv")
    print(f"[done] {variant}", flush=True)
    return ev_dir


def _extract_summary_row(
    spec: VariantSpec,
    ev_dir: Path,
    reviewed_sha256: str,
) -> dict[str, object]:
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
    bundle_pool_eligible = bool(
        delta_blend50 > 0.0
        and delta_realized >= 0.0
        and tiered_ok
        and prefix_rows_ok == 14
        and not inert
    )
    return {
        "variant": spec.variant,
        "family": spec.family,
        "prototype_path": CANDIDATE_MODEL_REL,
        "source_sha256": reviewed_sha256,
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
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--skip-bundle", action="store_true")
    args = parser.parse_args()

    workers = max(1, min(4, int(args.workers)))
    reviewed_sha256 = sha256(CANDIDATE_MODEL_PATH.read_bytes()).hexdigest()
    print(f"[config] prototype={CANDIDATE_MODEL_REL} reviewed_sha256={reviewed_sha256} max_workers={workers}", flush=True)

    champ_dir, protocol = ensure_champion_rolling()
    print(f"[champion] dir={champ_dir} protocol={protocol[:12]}", flush=True)

    ram_gate = _RamGate()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(
                _run_one_variant,
                spec.variant,
                STANDALONE_EVIDENCE / spec.variant,
                reviewed_sha256,
                champ_dir,
                protocol,
                WORK_ROOT / spec.slot_dir,
                ram_gate,
            )
            for spec in STANDALONE_SPECS
        ]
        for fut in futures:
            fut.result()

    rows = [
        _extract_summary_row(spec, STANDALONE_EVIDENCE / spec.variant, reviewed_sha256)
        for spec in STANDALONE_SPECS
    ]
    summary = pd.DataFrame(rows, columns=list(SUMMARY_COLS))
    STANDALONE_SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(STANDALONE_SUMMARY_PATH, index=False)
    print(f"[summary] wrote {len(summary)} rows to {STANDALONE_SUMMARY_PATH}", flush=True)
    display_cols = [
        "variant",
        "family",
        "sum_delta_blend50",
        "sum_delta_realized",
        "nonzero_delta_gws_blend50",
        "hac_p_sup_blend50",
        "guards_passed_count",
        "tiered_projection_guards_ok",
        "prefix_rows_ok",
        "points_mse_delta",
        "inert",
        "s1_dev_gate_status",
        "bundle_pool_eligible",
    ]
    print(summary[display_cols].to_string(index=False), flush=True)

    if args.skip_bundle:
        return

    elig_a1 = summary[(summary["family"] == "A1") & (summary["bundle_pool_eligible"])].sort_values(
        "sum_delta_blend50", ascending=False
    )
    elig_a2 = summary[(summary["family"] == "A2") & (summary["bundle_pool_eligible"])].sort_values(
        "sum_delta_blend50", ascending=False
    )
    if elig_a1.empty or elig_a2.empty:
        print(
            f"[bundle] skipped: eligible A1={len(elig_a1)}, eligible A2={len(elig_a2)} (need >=1 each)",
            flush=True,
        )
        return

    best_a1 = str(elig_a1.iloc[0]["variant"])
    best_a2 = str(elig_a2.iloc[0]["variant"])
    bundle_name = BUNDLE_MAP[(best_a1, best_a2)]
    print(f"[bundle] ADR 0075 eligible: best_A1={best_a1} + best_A2={best_a2} -> {bundle_name}", flush=True)

    bundle_spec = VariantSpec(bundle_name, "A1+A2", "w_bundle")
    bundle_ev = BUNDLE_EVIDENCE / bundle_name
    _run_one_variant(bundle_name, bundle_ev, reviewed_sha256, champ_dir, protocol, WORK_ROOT / "w_bundle", ram_gate)
    bundle_df = pd.DataFrame(
        [_extract_summary_row(bundle_spec, bundle_ev, reviewed_sha256)],
        columns=list(SUMMARY_COLS),
    )
    bundle_df.to_csv(BUNDLE_SUMMARY_PATH, index=False)
    print(f"[bundle-summary] wrote {len(bundle_df)} row to {BUNDLE_SUMMARY_PATH}", flush=True)
    print(bundle_df[display_cols].to_string(index=False), flush=True)


if __name__ == "__main__":
    main()
