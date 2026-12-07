"""Run Stage-1 S-1 paired evaluation and post-replay audits for schedule-adjusted GLMs and Option B arms."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from queue import Queue
import shutil
import subprocess
import sys
import threading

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
WORK_ROOT = REPO / ".tmp/agent/sched-glm-s1"
CHAMP_WORK = WORK_ROOT / "champ_work"
EVIDENCE_ROOT = TOPIC / "evidence"
STANDALONE_EVIDENCE = EVIDENCE_ROOT / "standalone"
SUMMARY_PATH = TOPIC / "standalone_summary.csv"
MIN_AVAIL_GIB = 3.0


@dataclass(frozen=True)
class VariantSpec:
    variant: str
    lane: str
    component_group: str
    prototype_relpath: str
    reviewed_sha256: str


SPECS: tuple[VariantSpec, ...] = (
    VariantSpec(
        "def_sxgc_s00",
        "sched_def_xgc",
        "def_option_b",
        "docs/research/candidate-ideation/prototypes/sched_def_xgc/prototypes.py",
        "07687a209767470388280b1cef322c8c34fb7a0a16b58470b7bc45ee52c0d339",
    ),
    VariantSpec(
        "def_sxgc_s20",
        "sched_def_xgc",
        "def_option_b",
        "docs/research/candidate-ideation/prototypes/sched_def_xgc/prototypes.py",
        "07687a209767470388280b1cef322c8c34fb7a0a16b58470b7bc45ee52c0d339",
    ),
    VariantSpec(
        "def_sxgc_s40",
        "sched_def_xgc",
        "def_option_b",
        "docs/research/candidate-ideation/prototypes/sched_def_xgc/prototypes.py",
        "07687a209767470388280b1cef322c8c34fb7a0a16b58470b7bc45ee52c0d339",
    ),
    VariantSpec(
        "club_ms_l10",
        "sched_club_matchup",
        "club_option_b",
        "docs/research/candidate-ideation/prototypes/sched_club_matchup/prototypes.py",
        "bdfa58fda737a6c0189eb9284508e6c43986f5fdacee000347bfabaea7502da0",
    ),
    VariantSpec(
        "club_ms_l15",
        "sched_club_matchup",
        "club_option_b",
        "docs/research/candidate-ideation/prototypes/sched_club_matchup/prototypes.py",
        "bdfa58fda737a6c0189eb9284508e6c43986f5fdacee000347bfabaea7502da0",
    ),
    VariantSpec(
        "att_deb_s20",
        "sched_att_add_debias",
        "att_option_b",
        "docs/research/candidate-ideation/prototypes/sched_att_add_debias/prototypes.py",
        "2f30309a6205c37cbd5393fc756cf8c0cc54c9a04678eb8a35886bc1798e62a5",
    ),
    VariantSpec(
        "att_deb_s40",
        "sched_att_add_debias",
        "att_option_b",
        "docs/research/candidate-ideation/prototypes/sched_att_add_debias/prototypes.py",
        "2f30309a6205c37cbd5393fc756cf8c0cc54c9a04678eb8a35886bc1798e62a5",
    ),
    VariantSpec(
        "glm_def_l10",
        "sched_glm_def",
        "glm_def",
        "docs/research/candidate-ideation/prototypes/sched_glm_def/prototypes.py",
        "7014e6f86314c537889fdeaf73f08e17d0db5c1cd808251d313e4408ea1006ac",
    ),
    VariantSpec(
        "glm_def_l50",
        "sched_glm_def",
        "glm_def",
        "docs/research/candidate-ideation/prototypes/sched_glm_def/prototypes.py",
        "7014e6f86314c537889fdeaf73f08e17d0db5c1cd808251d313e4408ea1006ac",
    ),
    VariantSpec(
        "glm_gls_l10",
        "sched_glm_gls",
        "glm_gls",
        "docs/research/candidate-ideation/prototypes/sched_glm_gls/prototypes.py",
        "64e0b05a6fe9174c7621ec72d5092b8d692fdff71040265aedf9782a7ba43b44",
    ),
    VariantSpec(
        "glm_gls_l50",
        "sched_glm_gls",
        "glm_gls",
        "docs/research/candidate-ideation/prototypes/sched_glm_gls/prototypes.py",
        "64e0b05a6fe9174c7621ec72d5092b8d692fdff71040265aedf9782a7ba43b44",
    ),
    VariantSpec(
        "glm_ast_l10",
        "sched_glm_ast",
        "glm_ast",
        "docs/research/candidate-ideation/prototypes/sched_glm_ast/prototypes.py",
        "93203e9ba5a6cd9e26a87e7b6e1cec023be4a902fbf77f8709d4b54f86dfee38",
    ),
    VariantSpec(
        "glm_ast_l15",
        "sched_glm_ast",
        "glm_ast",
        "docs/research/candidate-ideation/prototypes/sched_glm_ast/prototypes.py",
        "93203e9ba5a6cd9e26a87e7b6e1cec023be4a902fbf77f8709d4b54f86dfee38",
    ),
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
            kb = int(line.split()[1])
            return kb / (1024.0 * 1024.0)
    return 999.0


def verify_prototype_digests(specs: tuple[VariantSpec, ...]) -> None:
    checked: set[Path] = set()
    for spec in specs:
        proto = REPO / spec.prototype_relpath
        if proto in checked:
            continue
        actual = sha256(proto.read_bytes()).hexdigest()
        if actual != spec.reviewed_sha256:
            raise ValueError(f"Prototype SHA mismatch for {proto}: {actual} != {spec.reviewed_sha256}")
        checked.add(proto)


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
            "--work", str(CHAMP_WORK),
            "--mode", "rolling",
            log_path=CHAMP_WORK / "champion_rolling.log",
        )
    else:
        print(f"[champion] reusing verified rolling bank at {champ_dir}", flush=True)
    ev_champ = EVIDENCE_ROOT / "champion"
    ev_champ.mkdir(parents=True, exist_ok=True)
    shutil.copy2(scores_file, ev_champ / "scores.csv")
    return champ_dir, protocol


def _prepare_worker_fixtures(slot_work: Path) -> None:
    slot_work.mkdir(parents=True, exist_ok=True)
    src_fixtures = CHAMP_WORK / "fixtures"
    dst_fixtures = slot_work / "fixtures"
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


def _run_one_variant(
    spec: VariantSpec,
    champ_dir: Path,
    protocol: str,
    slots: Queue[Path],
    ram_gate: _RamGate,
) -> Path:
    ev_dir = STANDALONE_EVIDENCE / spec.variant
    if _evidence_complete(ev_dir):
        print(f"[skip] {spec.variant} evidence already complete at {ev_dir}", flush=True)
        return ev_dir
    ev_dir.mkdir(parents=True, exist_ok=True)
    proto_path = REPO / spec.prototype_relpath
    model_digest = model_version_hash(spec.variant, spec.reviewed_sha256)

    slot_work = slots.get()
    try:
        _prepare_worker_fixtures(slot_work)
        paired_dir = replay_directory(slot_work, spec.variant, 38, model_digest, protocol, paired=True)
        if not (paired_dir / "paired_scores.csv").is_file():
            ram_gate.acquire()
            try:
                print(f"[start] {spec.variant} paired S-1 in {slot_work}", flush=True)
                _run_py(
                    IDEATION / "run_s1_replay.py",
                    "--work", str(slot_work),
                    "--mode", "paired",
                    "--champion-dir", str(champ_dir),
                    "--prototype", str(proto_path),
                    "--variant", spec.variant,
                    "--reviewed-sha256", spec.reviewed_sha256,
                    log_path=slot_work / f"{spec.variant}_paired.log",
                )
            finally:
                ram_gate.release()
        else:
            print(f"[reuse] {spec.variant} paired replay in {paired_dir}", flush=True)

        print(f"[audit] {spec.variant} -> {ev_dir}", flush=True)
        _run_py(
            IDEATION / "audit_historical_prefix.py",
            "--champion", str(champ_dir),
            "--candidate", str(paired_dir),
            "--prototype", str(proto_path),
            "--reviewed-sha256", spec.reviewed_sha256,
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
        print(f"[done] {spec.variant}", flush=True)
        return ev_dir
    finally:
        slots.put(slot_work)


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
        prefix_rows_ok = int((prefix["solver_forecast_hash_match"].astype(bool) & prefix["settled_outcome_match"].astype(bool)).sum())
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
        rows.append(
            {
                "variant": spec.variant,
                "lane": spec.lane,
                "component_group": spec.component_group,
                "prototype_path": spec.prototype_relpath,
                "source_sha256": spec.reviewed_sha256,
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
        )
    frame = pd.DataFrame(rows)
    SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(SUMMARY_PATH, index=False)
    return frame


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--champ-only", action="store_true")
    parser.add_argument("--variants", nargs="*")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    workers = max(1, min(4, int(args.workers)))
    if args.variants:
        wanted = set(args.variants)
        selected = tuple(s for s in SPECS if s.variant in wanted)
        if len(selected) != len(wanted):
            missing = sorted(wanted - {s.variant for s in selected})
            raise ValueError(f"Unknown variants: {missing}")
    else:
        selected = SPECS

    verify_prototype_digests(SPECS)
    champ_dir, protocol = ensure_champion_rolling()
    if args.champ_only:
        print(json.dumps({"champion_dir": str(champ_dir), "protocol": protocol}, indent=2))
        return

    slots: Queue[Path] = Queue()
    for idx in range(workers):
        slots.put(WORK_ROOT / f"w_{idx}")
    ram_gate = _RamGate()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(_run_one_variant, spec, champ_dir, protocol, slots, ram_gate)
            for spec in selected
        ]
        for fut in futures:
            fut.result()

    summary = summarize_stage1(SPECS)
    print(f"[summary] wrote {len(summary)} rows to {SUMMARY_PATH}", flush=True)
    if not summary.empty:
        cols = [
            "variant", "component_group", "sum_delta_blend50", "sum_delta_realized",
            "nonzero_delta_gws_blend50", "hac_p_sup_blend50", "guards_passed_count",
            "prefix_rows_ok", "inert", "s1_dev_gate_status", "bundle_pool_eligible",
        ]
        print(summary[cols].to_string(index=False), flush=True)


if __name__ == "__main__":
    main()
