"""Run Stage-2 S-1 paired evaluation, audits, and LOO summary for schedule-adjusted bundles (ADR 0075)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import math
from pathlib import Path
from queue import Queue
import shutil
import sys

import pandas as pd

TOPIC = Path(__file__).resolve().parent
if str(TOPIC) not in sys.path:
    sys.path.insert(0, str(TOPIC))

from run_stage1_s1 import (  # noqa: E402
    AFK310_TOPIC,
    IDEATION,
    NON_MINUTES,
    REPO,
    WORK_ROOT,
    _evidence_complete,
    _metric_estimate,
    _prepare_worker_fixtures,
    _RamGate,
    _run_py,
    ensure_champion_rolling,
    model_version_hash,
    replay_directory,
)

PROTOTYPE_REL = "docs/research/candidate-ideation/prototypes/sched_glm_bundles/prototypes.py"
PROTOTYPE_SHA256 = "d5cd844174b2abe2dbd9a58fc4f5432a77b979a43cc3746f2faf4579ab0fda26"
BUNDLES: tuple[str, ...] = (
    "bundle_sched_glm_def_ast",
    "bundle_sched_all3",
    "bundle_sched_def_att",
    "bundle_sched_ast_att",
)
BUNDLE_EVIDENCE = TOPIC / "evidence/bundles"
STANDALONE_SUMMARY = TOPIC / "standalone_summary.csv"
BUNDLE_SUMMARY = TOPIC / "bundle_summary.csv"


def _run_one_bundle(
    bundle: str,
    champ_dir: Path,
    protocol: str,
    slots: Queue[Path],
    ram_gate: _RamGate,
) -> Path:
    ev_dir = BUNDLE_EVIDENCE / bundle
    if _evidence_complete(ev_dir):
        print(f"[skip] {bundle} evidence already complete at {ev_dir}", flush=True)
        return ev_dir
    ev_dir.mkdir(parents=True, exist_ok=True)
    proto_path = REPO / PROTOTYPE_REL
    model_digest = model_version_hash(bundle, PROTOTYPE_SHA256)

    slot_work = slots.get()
    try:
        _prepare_worker_fixtures(slot_work)
        paired_dir = replay_directory(slot_work, bundle, 38, model_digest, protocol, paired=True)
        if not (paired_dir / "paired_scores.csv").is_file():
            ram_gate.acquire()
            try:
                print(f"[start] {bundle} paired S-1 in {slot_work}", flush=True)
                _run_py(
                    IDEATION / "run_s1_replay.py",
                    "--work", str(slot_work),
                    "--mode", "paired",
                    "--champion-dir", str(champ_dir),
                    "--prototype", str(proto_path),
                    "--variant", bundle,
                    "--reviewed-sha256", PROTOTYPE_SHA256,
                    log_path=slot_work / f"{bundle}_paired.log",
                )
            finally:
                ram_gate.release()
        else:
            print(f"[reuse] {bundle} paired replay in {paired_dir}", flush=True)

        print(f"[audit] {bundle} -> {ev_dir}", flush=True)
        _run_py(
            IDEATION / "audit_historical_prefix.py",
            "--champion", str(champ_dir),
            "--candidate", str(paired_dir),
            "--prototype", str(proto_path),
            "--reviewed-sha256", PROTOTYPE_SHA256,
            "--out", str(ev_dir / "prefix_parity.csv"),
        )
        _run_py(
            AFK310_TOPIC / "audit_projection_effects.py",
            "--champion", str(champ_dir),
            "--candidate", str(paired_dir),
            "--variant", bundle,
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
        print(f"[done] {bundle}", flush=True)
        return ev_dir
    finally:
        slots.put(slot_work)


def summarize_bundles() -> pd.DataFrame:
    standalone = pd.read_csv(STANDALONE_SUMMARY).set_index("variant")["sum_delta_blend50"].to_dict()
    rows: list[dict[str, object]] = []
    by_name: dict[str, float] = {}
    for bundle in BUNDLES:
        ev_dir = BUNDLE_EVIDENCE / bundle
        if not _evidence_complete(ev_dir):
            continue
        paired = json.loads((ev_dir / "paired_summary.json").read_text(encoding="utf-8"))[0]
        guards = pd.read_csv(ev_dir / "projection_guards.csv")
        prefix = pd.read_csv(ev_dir / "prefix_parity.csv")
        effects = json.loads((ev_dir / "projection_effects.json").read_text(encoding="utf-8"))

        delta_blend50 = float(paired["sum_delta_blend50"])
        by_name[bundle] = delta_blend50
        rows.append(
            {
                "variant": bundle,
                "prototype_path": PROTOTYPE_REL,
                "source_sha256": PROTOTYPE_SHA256,
                "sum_delta_blend50": delta_blend50,
                "sum_delta_realized": float(paired["sum_delta_realized"]),
                "sum_delta_process": float(paired["sum_delta_process"]),
                "sum_delta_hgw_decayed_blend50": float(paired["sum_delta_hgw_decayed_blend50"]),
                "sum_delta_hgw_decayed_realized": float(paired["sum_delta_hgw_decayed_realized"]),
                "sum_delta_hgw_decayed_process": float(paired["sum_delta_hgw_decayed_process"]),
                "nonzero_delta_gws_blend50": int(paired["nonzero_delta_gws_blend50"]),
                "hac_p_sup_blend50": float(paired["hac_p_sup_blend50"]),
                "guards_passed_count": int(guards["passed"].astype(bool).sum()),
                "guards_total_count": int(len(guards)),
                "tiered_projection_guards_ok": bool(paired["tiered_projection_guards_ok"]),
                "hard_core_guards_ok": bool(paired["hard_core_guards_ok"]),
                "micro_event_tail_ok": bool(paired["micro_event_tail_ok"]),
                "prefix_rows_ok": int((prefix["solver_forecast_hash_match"].astype(bool) & prefix["settled_outcome_match"].astype(bool)).sum()),
                "prefix_total_rows": int(len(prefix)),
                "points_mse_delta": _metric_estimate(guards, "points_mse"),
                "minutes_mae_delta": _metric_estimate(guards, "minutes_mae"),
                "max_playable_shift": float(effects["max_playable_shift"]),
                "decision_max_playable_shift": float(effects["decision_max_playable_shift"]),
                "changed_decision_rows": int(effects["changed_decision_rows"]),
                "inert": bool(effects["inert"]),
                "s1_dev_gate_status": str(paired["s1_dev_gate_status"]),
            }
        )

    def _loo(val: float | None, base: float | None) -> float:
        if val is None or base is None:
            return float("nan")
        return float(val - base)

    for row in rows:
        name = str(row["variant"])
        b_val = by_name.get(name)
        if name == "bundle_sched_glm_def_ast":
            m_def = _loo(b_val, standalone.get("glm_ast_l15"))
            m_ast = _loo(b_val, standalone.get("glm_def_l10"))
            m_att = float("nan")
        elif name == "bundle_sched_all3":
            m_def = _loo(b_val, by_name.get("bundle_sched_ast_att"))
            m_ast = _loo(b_val, by_name.get("bundle_sched_def_att"))
            m_att = _loo(b_val, by_name.get("bundle_sched_glm_def_ast"))
        elif name == "bundle_sched_def_att":
            m_def = _loo(b_val, standalone.get("att_deb_s20"))
            m_ast = float("nan")
            m_att = _loo(b_val, standalone.get("glm_def_l10"))
        else:
            m_def = float("nan")
            m_ast = _loo(b_val, standalone.get("att_deb_s20"))
            m_att = _loo(b_val, standalone.get("glm_ast_l15"))

        margins = [m for m in (m_def, m_ast, m_att) if not math.isnan(m)]
        all_loo_pos = bool(margins) and all(m > 0.0 for m in margins)
        finalist_ready = bool(
            row["s1_dev_gate_status"] == "finalist_eligible"
            and row["prefix_rows_ok"] == 14
            and not row["inert"]
            and all_loo_pos
        )
        row["loo_margin_def"] = m_def
        row["loo_margin_ast"] = m_ast
        row["loo_margin_att"] = m_att
        row["all_loo_positive"] = all_loo_pos
        row["s1_finalist_ready"] = finalist_ready

    frame = pd.DataFrame(rows)
    BUNDLE_SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(BUNDLE_SUMMARY, index=False)
    return frame


def main() -> None:
    proto = REPO / PROTOTYPE_REL
    actual_sha = sha256(proto.read_bytes()).hexdigest()
    if actual_sha != PROTOTYPE_SHA256:
        raise ValueError(f"Prototype SHA mismatch: {actual_sha} != {PROTOTYPE_SHA256}")

    champ_dir, protocol = ensure_champion_rolling()
    slots: Queue[Path] = Queue()
    for idx in range(4):
        slots.put(WORK_ROOT / f"w_{idx}")
    ram_gate = _RamGate()

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(_run_one_bundle, bundle, champ_dir, protocol, slots, ram_gate)
            for bundle in BUNDLES
        ]
        for fut in futures:
            fut.result()

    summary = summarize_bundles()
    print(f"[summary] wrote {len(summary)} rows to {BUNDLE_SUMMARY}", flush=True)
    if not summary.empty:
        cols = [
            "variant", "sum_delta_blend50", "sum_delta_realized", "nonzero_delta_gws_blend50",
            "hac_p_sup_blend50", "loo_margin_def", "loo_margin_ast", "loo_margin_att",
            "all_loo_positive", "s1_dev_gate_status", "s1_finalist_ready",
        ]
        print(summary[cols].to_string(index=False), flush=True)


if __name__ == "__main__":
    main()
