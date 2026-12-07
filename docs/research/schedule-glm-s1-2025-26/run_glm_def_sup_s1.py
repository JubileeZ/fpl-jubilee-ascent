"""Run certified Stage-1 S-1 paired evaluation for support-weighted Defence GLM (glm_def_l10_sup_k8)."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

import pandas as pd

REPO = Path(__file__).resolve().parents[3]
TOPIC = Path(__file__).resolve().parent
IDEATION = REPO / "docs/research/candidate-ideation"
NON_MINUTES = REPO / "docs/research/non-minutes-legacy-retest"
AFK310_TOPIC = REPO / "docs/research/layer1-champion-afk-310"
for _p in (REPO, TOPIC, IDEATION, NON_MINUTES):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from compare_historical_replays import _actuals, _load_paired_dir, _load_run  # noqa: E402
from run_s1_replay import (  # noqa: E402
    champion_factory,
    model_version_hash,
    replay_directory,
    s1_protocol_hash,
    stage_s1_inputs,
)
from run_stage1_s1 import _metric_estimate, _run_py  # noqa: E402

WORK_ROOT = REPO / ".tmp/agent/sched-glm-def-sup-s1"
CHAMP_REF_SCORES = TOPIC / "evidence/champion/scores.csv"
EV_DIR = TOPIC / "evidence/standalone/glm_def_l10_sup_k8"
SUMMARY_PATH = TOPIC / "glm_def_sup_summary.csv"
PHASE_SUMMARY_PATH = TOPIC / "glm_def_sup_phase_summary.csv"

VARIANT = "glm_def_l10_sup_k8"
LANE = "sched_glm_def_sup"
COMPONENT_GROUP = "glm_def_sup"
PROTOTYPE_REL = "docs/research/candidate-ideation/prototypes/sched_glm_def_sup/prototypes.py"
REVIEWED_SHA256 = "d3e86d878e23dbfe55942c2e33ded7d8e71fb8a8ab59a0efdb785b72151483ef"


def verify_prototype_digest() -> Path:
    proto = REPO / PROTOTYPE_REL
    actual = sha256(proto.read_bytes()).hexdigest()
    if actual != REVIEWED_SHA256:
        raise ValueError(f"Prototype SHA mismatch for {proto}: {actual} != {REVIEWED_SHA256}")
    return proto


def ensure_champion_rolling() -> tuple[Path, str]:
    champ_name, _, champ_source = champion_factory()
    champ_ver = model_version_hash(champ_name, champ_source)
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    _, seed = stage_s1_inputs(WORK_ROOT)
    protocol = s1_protocol_hash(seed)
    champ_dir = replay_directory(WORK_ROOT, champ_name, 38, champ_ver, protocol, paired=False)
    scores_file = champ_dir / "scores.csv"
    if not scores_file.is_file():
        print(f"[champion] running serial S-1 rolling replay for {champ_name} in {WORK_ROOT}", flush=True)
        _run_py(
            IDEATION / "run_s1_replay.py",
            "--work", str(WORK_ROOT),
            "--mode", "rolling",
            log_path=WORK_ROOT / "champion_rolling.log",
        )
    else:
        print(f"[champion] reusing cached S-1 rolling replay at {champ_dir}", flush=True)

    cur = pd.read_csv(scores_file)
    ref = pd.read_csv(CHAMP_REF_SCORES)
    deterministic_cols = [
        "season",
        "model",
        "gameweek",
        "net_points",
        "gross_points",
        "hit_points",
        "anchor_id",
        "evaluation_identity",
        "model_version_hash",
        "protocol_hash",
        "source_sha256",
    ]
    pd.testing.assert_frame_equal(cur[deterministic_cols], ref[deterministic_cols], check_exact=True)

    ref_weekly = pd.read_csv(TOPIC / "evidence/standalone/glm_def_l10/common_state_weekly_scores.csv")
    for row in ref_weekly.itertuples():
        gw = int(row.gameweek)
        ckpt_files = sorted(champ_dir.glob(f"checkpoint_gw_{gw}_*.json"))
        if len(ckpt_files) != 1:
            raise RuntimeError(f"Expected 1 Champion checkpoint for GW{gw}, found {len(ckpt_files)}")
        ckpt = json.loads(ckpt_files[0].read_text(encoding="utf-8"))
        if str(ckpt["pre_state_hash"]) != str(row.pre_state_hash):
            raise RuntimeError(
                f"Champion GW{gw} pre_state_hash mismatch: {ckpt['pre_state_hash']} != {row.pre_state_hash}"
            )
    print(
        f"[champion] verified 38/38 exact score & pre_state_hash parity with {CHAMP_REF_SCORES} (protocol={protocol[:12]})",
        flush=True,
    )
    return champ_dir, protocol


def export_decision_diffs(champ_dir: Path, paired_dir: Path, weekly_scores_csv: Path, out_csv: Path) -> None:
    players, actuals = _actuals("2025-26")
    _, _, champ_trace, _ = _load_run(champ_dir, "2025-26", players, actuals)
    champ_records = {rec.deadline: rec for rec in champ_trace.records}
    _, _, cand_records, _, _ = _load_paired_dir(paired_dir, "2025-26", players, actuals, champ_records)

    players_df = pd.read_parquet(REPO / "data/archive/2025-26/processed/players.parquet")
    names = {int(pid): str(name) for pid, name in zip(players_df["id"], players_df["web_name"], strict=True)}

    def _fmt(pid: int) -> str:
        return f"{names.get(pid, str(pid))}({pid})"

    def _fmt_tx(transfers: tuple[tuple[int, object], ...]) -> list[str]:
        pairs: list[tuple[int, int]] = []
        for sold_id, bought_p in transfers:
            bought_id = int(getattr(bought_p, "player_id"))
            pairs.append((int(sold_id), bought_id))
        return [f"{_fmt(s)}->{_fmt(b)}" for s, b in sorted(pairs)]

    weekly = pd.read_csv(weekly_scores_csv).sort_values("gameweek")
    rows: list[dict[str, object]] = []
    for row in weekly.to_dict(orient="records"):
        gw = int(row["gameweek"])
        ch = champ_records[gw]
        ca = cand_records[gw]

        ch_cap = int(ch.decision.lineup.captain)
        ca_cap = int(ca.decision.lineup.captain)
        ch_tx = _fmt_tx(ch.decision.transfers)
        ca_tx = _fmt_tx(ca.decision.transfers)
        tx_diff = "" if ch_tx == ca_tx else f"champ:[{'; '.join(ch_tx) or 'none'}] | cand:[{'; '.join(ca_tx) or 'none'}]"

        ch_xi = set(int(p) for p in ch.decision.lineup.starters)
        ca_xi = set(int(p) for p in ca.decision.lineup.starters)
        xi_added = "; ".join(_fmt(p) for p in sorted(ca_xi - ch_xi))
        xi_removed = "; ".join(_fmt(p) for p in sorted(ch_xi - ca_xi))

        rows.append(
            {
                "gameweek": gw,
                "chip": "" if pd.isna(row["chip"]) else str(row["chip"]),
                "champ_blend50": float(row["champion_blend50"]),
                "cand_blend50": float(row["candidate_blend50"]),
                "delta_blend50": float(row["candidate_blend50"]) - float(row["champion_blend50"]),
                "delta_realized": float(row["candidate_realized"]) - float(row["champion_realized"]),
                "delta_process": float(row["candidate_process"]) - float(row["champion_process"]),
                "champ_captain": _fmt(ch_cap),
                "cand_captain": _fmt(ca_cap),
                "transfers_diff": tx_diff,
                "xi_added": xi_added,
                "xi_removed": xi_removed,
            }
        )
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out_csv, index=False)


def export_phase_summary() -> pd.DataFrame:
    """Summarize phase-level blend50/realized/process deltas and weekly SE into a companion CSV."""
    phases = (("GW1-3", 1, 3), ("GW4-11", 4, 11), ("GW12-19", 12, 19), ("GW20-28", 20, 28), ("GW29-38", 29, 38), ("GW1-38", 1, 38))
    sources = (
        ("glm_def_l10", TOPIC / "evidence/standalone/glm_def_l10/common_state_weekly_scores.csv"),
        (VARIANT, EV_DIR / "common_state_weekly_scores.csv"),
    )
    rows: list[dict[str, object]] = []
    for model_name, path in sources:
        df = pd.read_csv(path).copy()
        df["d_blend50"] = df["candidate_blend50"] - df["champion_blend50"]
        df["d_realized"] = df["candidate_realized"] - df["champion_realized"]
        df["d_process"] = df["candidate_process"] - df["champion_process"]
        for phase, lo, hi in phases:
            sub = df[df["gameweek"].between(lo, hi)]
            n_gws = len(sub)
            rows.append(
                {
                    "variant": model_name,
                    "phase": phase,
                    "n_gws": n_gws,
                    "sum_delta_blend50": round(float(sub["d_blend50"].sum()), 6),
                    "sum_delta_realized": round(float(sub["d_realized"].sum()), 6),
                    "sum_delta_process": round(float(sub["d_process"].sum()), 6),
                    "nonzero_gws": int((sub["d_blend50"].abs() > 1e-9).sum()),
                    "weekly_blend50_se": round(float(sub["d_blend50"].std(ddof=1) / (n_gws**0.5)), 6) if n_gws > 1 else 0.0,
                }
            )
    frame = pd.DataFrame(rows)
    PHASE_SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(PHASE_SUMMARY_PATH, index=False)
    return frame


def write_summary() -> pd.DataFrame:
    paired = json.loads((EV_DIR / "paired_summary.json").read_text(encoding="utf-8"))[0]
    guards = pd.read_csv(EV_DIR / "projection_guards.csv")
    prefix = pd.read_csv(EV_DIR / "prefix_parity.csv")
    effects = json.loads((EV_DIR / "projection_effects.json").read_text(encoding="utf-8"))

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
    row = {
        "variant": VARIANT,
        "lane": LANE,
        "component_group": COMPONENT_GROUP,
        "prototype_path": PROTOTYPE_REL,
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
    }
    frame = pd.DataFrame([row])
    SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(SUMMARY_PATH, index=False)
    return frame


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep-work", action="store_true", help="Keep .tmp work directory after exporting evidence.")
    parser.add_argument("--post-only", action="store_true", help="Regenerate summary CSVs from existing evidence only.")
    args = parser.parse_args()

    if args.post_only:
        summary = write_summary()
        phase = export_phase_summary()
        print(f"[post-only] wrote {SUMMARY_PATH} ({len(summary)} row) and {PHASE_SUMMARY_PATH} ({len(phase)} rows)", flush=True)
        return

    proto_path = verify_prototype_digest()
    champ_dir, protocol = ensure_champion_rolling()
    model_digest = model_version_hash(VARIANT, REVIEWED_SHA256)
    paired_dir = replay_directory(WORK_ROOT, VARIANT, 38, model_digest, protocol, paired=True)

    if not (paired_dir / "paired_scores.csv").is_file():
        print(f"[start] {VARIANT} paired S-1 replay in {WORK_ROOT}", flush=True)
        _run_py(
            IDEATION / "run_s1_replay.py",
            "--work", str(WORK_ROOT),
            "--mode", "paired",
            "--champion-dir", str(champ_dir),
            "--prototype", str(proto_path),
            "--variant", VARIANT,
            "--reviewed-sha256", REVIEWED_SHA256,
            log_path=WORK_ROOT / f"{VARIANT}_paired.log",
        )
    else:
        print(f"[reuse] {VARIANT} paired replay in {paired_dir}", flush=True)

    EV_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[audit] {VARIANT} -> {EV_DIR}", flush=True)
    _run_py(
        IDEATION / "audit_historical_prefix.py",
        "--champion", str(champ_dir),
        "--candidate", str(paired_dir),
        "--prototype", str(proto_path),
        "--reviewed-sha256", REVIEWED_SHA256,
        "--out", str(EV_DIR / "prefix_parity.csv"),
    )
    _run_py(
        AFK310_TOPIC / "audit_projection_effects.py",
        "--champion", str(champ_dir),
        "--candidate", str(paired_dir),
        "--variant", VARIANT,
        "--out", str(EV_DIR / "projection_effects.json"),
    )
    _run_py(
        IDEATION / "compare_historical_replays.py",
        "--champion", str(champ_dir),
        "--paired-candidate", str(paired_dir),
        "--out", str(EV_DIR),
    )
    _run_py(
        NON_MINUTES / "export_development_weekly_scores.py",
        "--champion", str(champ_dir),
        "--candidate", str(paired_dir),
        "--out", str(EV_DIR / "common_state_weekly_scores.csv"),
    )
    shutil.copy2(paired_dir / "paired_scores.csv", EV_DIR / "paired_scores.csv")
    export_decision_diffs(
        champ_dir,
        paired_dir,
        EV_DIR / "common_state_weekly_scores.csv",
        EV_DIR / "decision_diffs.csv",
    )

    summary = write_summary()
    export_phase_summary()
    print(f"[summary] wrote {SUMMARY_PATH} and {PHASE_SUMMARY_PATH}", flush=True)
    print(summary.to_string(index=False), flush=True)

    if not args.keep_work and WORK_ROOT.exists():
        shutil.rmtree(WORK_ROOT)
        print(f"[cleanup] removed {WORK_ROOT}", flush=True)


if __name__ == "__main__":
    main()
