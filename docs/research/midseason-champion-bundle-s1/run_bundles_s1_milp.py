"""Resumable serial-safe S-1 certified paired MILP runner for ADR 0075 micro-bundles.

Reads predeclared `registered_batch.json`, verifies `bundle_prototypes.py` SHA-256,
reuses the warm Champion `glm_def_l10_sup_k8` rolling `pre_state` bank in
`.tmp/agent/midseason-bundle-s1-milp/`, runs the 4 bundles sequentially
(`max_concurrent_runs = 1`, HiGHS `threads=1`, `target_gap=0.0`), and writes
`bundle_s1_summary.csv` with exact ADR 0075 leave-one-out comparisons.
"""

from __future__ import annotations

from hashlib import sha256
import json
import math
from pathlib import Path
import shutil
import sys

import pandas as pd

TOPIC = Path(__file__).resolve().parent
if str(TOPIC) not in sys.path:
    sys.path.insert(0, str(TOPIC))

from run_standalone_s1_milp import (  # noqa: E402
    AFK310_TOPIC,
    EVIDENCE_ROOT,
    IDEATION,
    NON_MINUTES,
    REPO,
    SUMMARY_PATH as STANDALONE_SUMMARY_PATH,
    WORK_ROOT,
    _evidence_complete,
    _metric_estimate,
    _run_py,
    ensure_champion_rolling,
    model_version_hash,
    replay_directory,
)

BATCH_PATH = TOPIC / "registered_batch.json"
BUNDLE_EVIDENCE = EVIDENCE_ROOT / "bundles"
BUNDLE_SUMMARY_PATH = TOPIC / "bundle_s1_summary.csv"


def _load_batch() -> tuple[dict[str, object], Path, str]:
    batch = json.loads(BATCH_PATH.read_text(encoding="utf-8"))
    proto_path = REPO / str(batch["bundle_prototype_path"])
    expected_sha = str(batch["bundle_prototype_sha256"])
    actual_sha = sha256(proto_path.read_bytes()).hexdigest()
    if actual_sha != expected_sha:
        raise ValueError(f"Bundle prototype SHA mismatch for {proto_path}: {actual_sha} != {expected_sha}")
    return batch, proto_path, expected_sha


def _run_one_bundle(bundle: str, proto_path: Path, proto_sha: str, champ_dir: Path, protocol: str) -> None:
    ev_dir = BUNDLE_EVIDENCE / bundle
    if _evidence_complete(ev_dir):
        print(f"[skip] {bundle} evidence already complete at {ev_dir}", flush=True)
        return
    ev_dir.mkdir(parents=True, exist_ok=True)
    model_digest = model_version_hash(bundle, proto_sha)
    paired_dir = replay_directory(WORK_ROOT, bundle, 38, model_digest, protocol, paired=True)

    if not (paired_dir / "paired_scores.csv").is_file():
        print(f"[start] {bundle} paired S-1 MILP (serial-safe)...", flush=True)
        _run_py(
            IDEATION / "run_s1_replay.py",
            "--work", str(WORK_ROOT),
            "--mode", "paired",
            "--champion-dir", str(champ_dir),
            "--prototype", str(proto_path),
            "--variant", bundle,
            "--reviewed-sha256", proto_sha,
            log_path=WORK_ROOT / f"{bundle}_paired.log",
        )
    else:
        print(f"[reuse] {bundle} paired replay in {paired_dir}", flush=True)

    print(f"[audit] {bundle} -> {ev_dir}", flush=True)
    _run_py(
        IDEATION / "audit_historical_prefix.py",
        "--champion", str(champ_dir),
        "--candidate", str(paired_dir),
        "--prototype", str(proto_path),
        "--reviewed-sha256", proto_sha,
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


def summarize_bundles(batch: dict[str, object], proto_sha: str) -> pd.DataFrame:
    standalone_df = pd.read_csv(STANDALONE_SUMMARY_PATH)
    blend_lookup: dict[str, float] = {
        str(k): float(v)
        for k, v in zip(standalone_df["variant"], standalone_df["sum_delta_blend50"], strict=True)
    }
    configs = list(batch["configurations"])  # type: ignore[arg-type]
    raw_rows: list[dict[str, object]] = []
    for cfg in configs:
        name = str(cfg["name"])
        ev_dir = BUNDLE_EVIDENCE / name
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
        blend_lookup[name] = delta_blend50

        computed_pool = bool(
            delta_blend50 > 0.0 and delta_realized >= 0.0 and tiered_ok and prefix_rows_ok == 14 and not inert
        )
        reported_pool = paired.get("bundle_pool_eligible")
        bundle_pool_eligible = bool(reported_pool) if reported_pool is not None else computed_pool

        raw_rows.append(
            {
                "bundle": name,
                "members": "+".join(str(m) for m in cfg["members"]),
                "loo_removals": ",".join(str(r) for r in cfg["loo_removals"]),
                "source_sha256": proto_sha,
                "sum_delta_blend50": delta_blend50,
                "sum_delta_realized": delta_realized,
                "sum_delta_process": float(paired["sum_delta_process"]),
                "sum_delta_hgw_decayed_blend50": float(paired["sum_delta_hgw_decayed_blend50"]),
                "nonzero_delta_gws_blend50": int(paired["nonzero_delta_gws_blend50"]),
                "hac_p_sup_blend50": float(paired["hac_p_sup_blend50"]),
                "guards_passed_count": guards_passed_count,
                "guards_total_count": guards_total_count,
                "tiered_projection_guards_ok": tiered_ok,
                "prefix_rows_ok": prefix_rows_ok,
                "prefix_total_rows": prefix_total_rows,
                "points_mse_delta": _metric_estimate(guards, "points_mse"),
                "inert": inert,
                "s1_dev_gate_status": str(paired["s1_dev_gate_status"]),
                "bundle_pool_eligible": bundle_pool_eligible,
                "_loo_list": [str(r) for r in cfg["loo_removals"]],
            }
        )

    out_rows: list[dict[str, object]] = []
    for row in raw_rows:
        loo_names = list(row.pop("_loo_list"))  # type: ignore[arg-type]
        loo_vals = [blend_lookup[n] for n in loo_names if n in blend_lookup]
        if len(loo_vals) == len(loo_names) and loo_vals:
            max_loo = max(loo_vals)
            loo_min_margin = float(row["sum_delta_blend50"]) - max_loo  # type: ignore[arg-type]
            loo_monotonic_ok = loo_min_margin > 0.0
        else:
            max_loo = math.nan
            loo_min_margin = math.nan
            loo_monotonic_ok = False
        selectable = bool(
            row["s1_dev_gate_status"] == "pass"
            and loo_monotonic_ok
            and int(row["prefix_rows_ok"]) == 14  # type: ignore[arg-type]
            and not bool(row["inert"])
        )
        out_rows.append(
            {
                **row,
                "max_loo_blend50": max_loo,
                "loo_min_margin": loo_min_margin,
                "loo_monotonic_ok": loo_monotonic_ok,
                "adr0075_selectable_pass": selectable,
            }
        )

    frame = pd.DataFrame(out_rows)
    frame.to_csv(BUNDLE_SUMMARY_PATH, index=False)
    return frame


def main() -> None:
    batch, proto_path, proto_sha = _load_batch()
    champ_dir, protocol = ensure_champion_rolling()
    configs = list(batch["configurations"])  # type: ignore[arg-type]
    print(f"[bundles] mode=serial-safe max_concurrent_runs=1 count={len(configs)}", flush=True)
    for idx, cfg in enumerate(configs, start=1):
        name = str(cfg["name"])
        _run_one_bundle(name, proto_path, proto_sha, champ_dir, protocol)
        frame = summarize_bundles(batch, proto_sha)
        sub = frame.loc[frame["bundle"] == name]
        if not sub.empty:
            r = sub.iloc[0]
            print(
                f"[{idx}/{len(configs)}] {name}: "
                f"blend50={r['sum_delta_blend50']:+.2f} "
                f"real={r['sum_delta_realized']:+.1f} "
                f"proc={r['sum_delta_process']:+.2f} "
                f"nz={int(r['nonzero_delta_gws_blend50'])} "
                f"p={r['hac_p_sup_blend50']:.4f} "
                f"guards={int(r['guards_passed_count'])}/{int(r['guards_total_count'])} "
                f"pfx={int(r['prefix_rows_ok'])}/{int(r['prefix_total_rows'])} "
                f"loo_margin={r['loo_min_margin']:+.2f} "
                f"loo_ok={bool(r['loo_monotonic_ok'])} "
                f"gate={r['s1_dev_gate_status']} "
                f"sel={bool(r['adr0075_selectable_pass'])}",
                flush=True,
            )

    summary = summarize_bundles(batch, proto_sha)
    print(f"\n[summary] wrote {len(summary)} rows to {BUNDLE_SUMMARY_PATH}", flush=True)
    if not summary.empty:
        cols = [
            "bundle",
            "sum_delta_blend50",
            "sum_delta_realized",
            "nonzero_delta_gws_blend50",
            "hac_p_sup_blend50",
            "guards_passed_count",
            "prefix_rows_ok",
            "max_loo_blend50",
            "loo_min_margin",
            "loo_monotonic_ok",
            "s1_dev_gate_status",
            "adr0075_selectable_pass",
        ]
        print(summary[cols].to_string(index=False), flush=True)


if __name__ == "__main__":
    main()
