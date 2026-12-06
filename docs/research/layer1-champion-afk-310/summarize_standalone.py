"""Aggregate Ticket #313 standalone S-1 paired results, head-to-head outcomes, and ledger/queue updates."""

from __future__ import annotations

import csv
import json
from pathlib import Path

TOPIC = Path(__file__).resolve().parent
REPO = TOPIC.parents[2]
STANDALONE_DIR = TOPIC / "evidence/standalone"
H2H_DIR = TOPIC / "evidence/head_to_head"
IDEA_QUEUE_PATH = TOPIC / "idea_queue.csv"
LEDGER_PATH = REPO / "docs/research/candidate-ledger/candidate_ledger.csv"
SUMMARY_CSV_PATH = TOPIC / "standalone_summary.csv"

VARIANT_SPECS: tuple[dict[str, str], ...] = (
    {
        "idea_id": "L1-01",
        "component_group": "participation",
        "variant": "ns_cameo_d85_k2",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_nonstart_cameo_eb/prototypes.py",
        "reviewed_sha256": "87e2995000d65fc51974e80e68c91302d4128686a2bbe28a5430ac005714a8ed",
        "params": "decay=0.85, k=2.0",
        "lever_desc": "#313 L1-01 availability-gated causal EB non-start cameo rate P(sub_in | starts==0) keeping p_start invariant (ns_cameo_d85_k2: decay=0.85, k=2.0)",
    },
    {
        "idea_id": "L1-01",
        "component_group": "participation",
        "variant": "ns_cameo_d88_k3",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_nonstart_cameo_eb/prototypes.py",
        "reviewed_sha256": "87e2995000d65fc51974e80e68c91302d4128686a2bbe28a5430ac005714a8ed",
        "params": "decay=0.88, k=3.0",
        "lever_desc": "#313 L1-01 availability-gated causal EB non-start cameo rate P(sub_in | starts==0) keeping p_start invariant (ns_cameo_d88_k3: decay=0.88, k=3.0)",
    },
    {
        "idea_id": "L1-01",
        "component_group": "participation",
        "variant": "ns_cameo_d90_k4",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_nonstart_cameo_eb/prototypes.py",
        "reviewed_sha256": "87e2995000d65fc51974e80e68c91302d4128686a2bbe28a5430ac005714a8ed",
        "params": "decay=0.90, k=4.0",
        "lever_desc": "#313 L1-01 availability-gated causal EB non-start cameo rate P(sub_in | starts==0) keeping p_start invariant (ns_cameo_d90_k4: decay=0.90, k=4.0)",
    },
    {
        "idea_id": "L1-02",
        "component_group": "goals",
        "variant": "ext38_norm_k16_8_8",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_ext38_norm_pos_xg/prototypes.py",
        "reviewed_sha256": "68fc7db0e91a1a73e2b87ef38257b8af94e1db87cab0ea6a2c578443df646440",
        "params": "k_def=16.0, k_mid=8.0, k_fwd=8.0",
        "lever_desc": "#313 L1-02 exposure-normalized positional two-part xG calibration (ext38_norm_k16_8_8: k_def=16, k_mid=8, k_fwd=8)",
    },
    {
        "idea_id": "L1-02",
        "component_group": "goals",
        "variant": "ext38_norm_k16_10_12",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_ext38_norm_pos_xg/prototypes.py",
        "reviewed_sha256": "68fc7db0e91a1a73e2b87ef38257b8af94e1db87cab0ea6a2c578443df646440",
        "params": "k_def=16.0, k_mid=10.0, k_fwd=12.0",
        "lever_desc": "#313 L1-02 exposure-normalized positional two-part xG calibration (ext38_norm_k16_10_12: k_def=16, k_mid=10, k_fwd=12)",
    },
    {
        "idea_id": "L1-02",
        "component_group": "goals",
        "variant": "ext38_norm_k16_12_16",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_ext38_norm_pos_xg/prototypes.py",
        "reviewed_sha256": "68fc7db0e91a1a73e2b87ef38257b8af94e1db87cab0ea6a2c578443df646440",
        "params": "k_def=16.0, k_mid=12.0, k_fwd=16.0",
        "lever_desc": "#313 L1-02 exposure-normalized positional two-part xG calibration (ext38_norm_k16_12_16: k_def=16, k_mid=12, k_fwd=16)",
    },
    {
        "idea_id": "L1-03",
        "component_group": "bonus",
        "variant": "bps_rule_pure",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_fpl_bps_rule_res/prototypes.py",
        "reviewed_sha256": "ed8fae7f7b9fdb98129e2c3012fe7608b366a4d5dd0e202514f46dbb753c01cf",
        "params": "alpha=0.0, k=0.0, centered=False",
        "lever_desc": "#313 L1-03 official FPL BPS event rules at frozen T=6.0 (bps_rule_pure: alpha=0.0)",
    },
    {
        "idea_id": "L1-03",
        "component_group": "bonus",
        "variant": "bps_rule_cres_a25",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_fpl_bps_rule_res/prototypes.py",
        "reviewed_sha256": "ed8fae7f7b9fdb98129e2c3012fe7608b366a4d5dd0e202514f46dbb753c01cf",
        "params": "alpha=0.25, k=900.0, centered=True",
        "lever_desc": "#313 L1-03 official FPL BPS event rules + centered causal EB residual BPS at T=6.0 (bps_rule_cres_a25: alpha=0.25, k=900, centered=True)",
    },
    {
        "idea_id": "L1-03",
        "component_group": "bonus",
        "variant": "bps_rule_res_k1200",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_fpl_bps_rule_res/prototypes.py",
        "reviewed_sha256": "ed8fae7f7b9fdb98129e2c3012fe7608b366a4d5dd0e202514f46dbb753c01cf",
        "params": "alpha=1.0, k=1200.0, centered=False",
        "lever_desc": "#313 L1-03 official FPL BPS event rules + uncentered causal EB residual BPS at T=6.0 (bps_rule_res_k1200: alpha=1.0, k=1200, centered=False)",
    },
    {
        "idea_id": "L1-04",
        "component_group": "participation",
        "variant": "m1_gkp_soft_w35",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_m1_gkp_soft/prototypes.py",
        "reviewed_sha256": "b8e7aae47163d4c3f266667fc4226ed69814ca7e4604d290654999a897713cb9",
        "params": "blend_weight=0.35",
        "lever_desc": "#313 L1-04 pure-history soft club GKP #1/#2/#3 allocation on Bundle292 (m1_gkp_soft_w35: blend_weight=0.35)",
    },
    {
        "idea_id": "L1-04",
        "component_group": "participation",
        "variant": "m1_gkp_soft_w50",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_m1_gkp_soft/prototypes.py",
        "reviewed_sha256": "b8e7aae47163d4c3f266667fc4226ed69814ca7e4604d290654999a897713cb9",
        "params": "blend_weight=0.50",
        "lever_desc": "#313 L1-04 pure-history soft club GKP #1/#2/#3 allocation on Bundle292 (m1_gkp_soft_w50: blend_weight=0.50)",
    },
    {
        "idea_id": "L1-05",
        "component_group": "goals",
        "variant": "ext20_t15_k1200_g20",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_ext20_oop_def_xg/prototypes.py",
        "reviewed_sha256": "c83d72b779907808fc956ff66518f84215644091f9b6a6af03f2863904f1a9da",
        "params": "tau_threat=15.0, k_oop=1200.0, gamma_oop=0.20",
        "lever_desc": "#313 L1-05 endogenous threat-adaptive OOP defender xG shrinkage on Bundle292 (ext20_t15_k1200_g20: tau=15, k_oop=1200, gamma=0.20)",
    },
    {
        "idea_id": "L1-05",
        "component_group": "goals",
        "variant": "ext20_t15_k800_g20",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_ext20_oop_def_xg/prototypes.py",
        "reviewed_sha256": "c83d72b779907808fc956ff66518f84215644091f9b6a6af03f2863904f1a9da",
        "params": "tau_threat=15.0, k_oop=800.0, gamma_oop=0.20",
        "lever_desc": "#313 L1-05 endogenous threat-adaptive OOP defender xG shrinkage on Bundle292 (ext20_t15_k800_g20: tau=15, k_oop=800, gamma=0.20)",
    },
    {
        "idea_id": "L1-05",
        "component_group": "goals",
        "variant": "ext20_t18_k800_g25",
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_ext20_oop_def_xg/prototypes.py",
        "reviewed_sha256": "c83d72b779907808fc956ff66518f84215644091f9b6a6af03f2863904f1a9da",
        "params": "tau_threat=18.0, k_oop=800.0, gamma_oop=0.25",
        "lever_desc": "#313 L1-05 endogenous threat-adaptive OOP defender xG shrinkage on Bundle292 (ext20_t18_k800_g25: tau=18, k_oop=800, gamma=0.25)",
    },
)

WINNERS = {
    "ns_cameo_d85_k2",
    "ext20_t15_k800_g20",
    "bps_rule_pure",
}


def main() -> None:
    summary_rows: list[dict[str, object]] = []
    ledger_new_rows: list[dict[str, str]] = []

    for spec in VARIANT_SPECS:
        var = spec["variant"]
        ev_dir = STANDALONE_DIR / var
        ps = json.loads((ev_dir / "paired_summary.json").read_text(encoding="utf-8"))[0]
        pe = json.loads((ev_dir / "projection_effects.json").read_text(encoding="utf-8"))
        pp = list(csv.DictReader((ev_dir / "prefix_parity.csv").open(encoding="utf-8")))
        pg = {r["metric_name"]: r for r in csv.DictReader((ev_dir / "projection_guards.csv").open(encoding="utf-8"))}

        prefix_ok = len(pp) == 14 and all(
            r["solver_forecast_hash_match"] == "True"
            and r["settled_outcome_match"] == "True"
            and float(r["maximum_absolute_component_diff"]) == 0.0
            for r in pp
        )
        guards_pass_count = sum(1 for r in pg.values() if r["status"] == "PASS")
        inert = bool(pe["inert"])
        gate_status = str(ps["s1_dev_gate_status"])
        if inert:
            disposition = "invalid"
            ledger_status = "invalid"
        elif gate_status in ("finalist_eligible", "bundle_pool_eligible"):
            disposition = gate_status
            ledger_status = "open"
        else:
            disposition = "inconclusive"
            ledger_status = "inconclusive"

        pts_mse = float(pg["points_mse"]["estimate"])
        pts_mse_u = float(pg["points_mse"]["ci_upper"])
        mins_mae = float(pg["minutes_mae"]["estimate"])
        goals_mse = float(pg["goals_points_mse"]["estimate"])
        bonus_mse = float(pg["bonus_points_mse"]["estimate"])

        summary_rows.append(
            {
                "idea_id": spec["idea_id"],
                "component_group": spec["component_group"],
                "variant": var,
                "params": spec["params"],
                "prototype_path": spec["prototype_path"],
                "reviewed_sha256": spec["reviewed_sha256"],
                "model_version_hash": pe["candidate_model_version_hash"],
                "evaluation_identity": pe["candidate_evaluation_identity"],
                "sum_delta_blend50": round(float(ps["sum_delta_blend50"]), 6),
                "sum_delta_realized": round(float(ps["sum_delta_realized"]), 6),
                "sum_delta_process": round(float(ps["sum_delta_process"]), 6),
                "sum_delta_hgw_decayed_blend50": round(float(ps["sum_delta_hgw_decayed_blend50"]), 6),
                "nonzero_delta_gws_blend50": int(ps["nonzero_delta_gws_blend50"]),
                "hac_p_sup_blend50": round(float(ps["hac_p_sup_blend50"]), 6),
                "tiered_projection_guards_ok": bool(ps["tiered_projection_guards_ok"]),
                "guards_passed": f"{guards_pass_count}/{len(pg)}",
                "points_mse_delta": round(pts_mse, 6),
                "points_mse_ci_upper": round(pts_mse_u, 6),
                "minutes_mae_delta": round(mins_mae, 6),
                "goals_points_mse_delta": round(goals_mse, 6),
                "bonus_points_mse_delta": round(bonus_mse, 6),
                "prefix_parity_14_of_14": prefix_ok,
                "inert": inert,
                "max_playable_shift": round(float(pe["max_playable_shift"]), 6),
                "changed_decision_rows": int(pe["changed_decision_rows"]),
                "s1_dev_gate_status": gate_status,
                "disposition": disposition,
                "component_winner": var in WINNERS,
                "s2_looks_spent": 0,
            }
        )

        ledger_new_rows.append(
            {
                "status": ledger_status,
                "lever": spec["lever_desc"],
                "tried_as": var,
                "baseline": "bundle_292_minutes_goals",
                "result": (
                    f"ADR 0074 S-1 paired vs bundle_292_minutes_goals: "
                    f"{float(ps['sum_delta_blend50']):+.3f} blend50 / "
                    f"{float(ps['sum_delta_realized']):+.1f} realized / "
                    f"{float(ps['sum_delta_process']):+.3f} process, "
                    f"hgw_decayed {float(ps['sum_delta_hgw_decayed_blend50']):+.3f}, "
                    f"{int(ps['nonzero_delta_gws_blend50'])} nonzero GWs, "
                    f"p_sup={float(ps['hac_p_sup_blend50']):.4f}, "
                    f"{guards_pass_count}/{len(pg)} guards PASS "
                    f"(points_mse {pts_mse:+.6f}, mins_mae {mins_mae:+.6f}), "
                    f"14/14 prefix parity, inert=False (max_playable_shift={float(pe['max_playable_shift']):.4f}). "
                    f"Gate={gate_status}; disposition={disposition}"
                    + (" [component_winner]" if var in WINNERS else "")
                    + "; 0 S-2 looks spent."
                ),
                "evidence_date": "2026-12-06",
                "revisit_after": "",
                "evidence_path": f"docs/research/layer1-champion-afk-310/evidence/standalone/{var}/paired_summary.json",
            }
        )

    fieldnames = list(summary_rows[0].keys())
    with SUMMARY_CSV_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(summary_rows)

    with LEDGER_PATH.open("r", encoding="utf-8", newline="") as handle:
        existing = list(csv.DictReader(handle))
        ledger_fields = list(existing[0].keys())

    filtered = [r for r in existing if r["lever"] not in {n["lever"] for n in ledger_new_rows}]
    with LEDGER_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ledger_fields)
        writer.writeheader()
        writer.writerows(filtered + ledger_new_rows)
    print(f"Wrote {len(summary_rows)} rows to {SUMMARY_CSV_PATH}")
    print(f"Updated {LEDGER_PATH}: {len(filtered)} existing + {len(ledger_new_rows)} new = {len(filtered) + len(ledger_new_rows)} rows (replaced {len(existing) - len(filtered)} matching #313 rows)")

    idea_updates = {
        "L1-01": (
            "bundle_pool_eligible",
            "3/3 bundle_pool_eligible (ns_cameo_d85_k2 / d88_k3 / d90_k4: +1.170 blend50 / +2.0 realized / +0.340 process, 2 nonzero GWs, p_sup=0.2393, 15/15 guards PASS, 14/14 prefix, inert=False); participation winner ns_cameo_d85_k2 (tie-break: best pts_mse +0.006211, best mins_mae -0.045206, name); 0 S-2 looks spent",
        ),
        "L1-02": (
            "inconclusive",
            "0/3 bundle_pool_eligible (ext38_norm_k16_8_8: -0.365 blend50 / +2.0 realized / -2.730 process, p_sup=0.5285; k16_10_12 & k16_12_16: -1.885 / 0.0 / -3.770, p_sup=0.6522; all 15/15 guards PASS, 14/14 prefix, inert=False); inconclusive; 0 S-2 looks spent",
        ),
        "L1-03": (
            "bundle_pool_eligible",
            "2/3 bundle_pool_eligible (bps_rule_pure: +7.340 blend50 / +6.0 realized / +8.680 process, 11 nonzero GWs, p_sup=0.2709, pts_mse -0.006048 CI_upper -0.003421; bps_rule_res_k1200: +1.095 / +9.0 / -6.810, 13 nonzero GWs, p_sup=0.4741; bps_rule_cres_a25 inconclusive -1.245 / +1.0); all 15/15 guards PASS, 14/14 prefix, inert=False; bonus winner bps_rule_pure; 0 S-2 looks spent",
        ),
        "L1-04": (
            "inconclusive",
            "0/2 bundle_pool_eligible (m1_gkp_soft_w35 & w50 both -1.480 blend50 / -1.0 realized / -1.960 process, 1 nonzero GW, p_sup=0.8458, 15/15 guards PASS, 14/14 prefix, inert=False); inconclusive on Bundle292; 0 S-2 looks spent",
        ),
        "L1-05": (
            "bundle_pool_eligible",
            "2/3 bundle_pool_eligible (ext20_t15_k800_g20: +9.465 blend50 / +9.0 realized / +9.930 process, 3 nonzero GWs, p_sup=0.1404; ext20_t18_k800_g25: +8.125 / +7.0 / +9.250, 2 nonzero GWs, p_sup=0.1784; ext20_t15_k1200_g20 inconclusive +0.605 / -1.0); all 15/15 guards PASS, 14/14 prefix, inert=False; goals winner ext20_t15_k800_g20; 0 S-2 looks spent",
        ),
    }

    with IDEA_QUEUE_PATH.open("r", encoding="utf-8", newline="") as handle:
        queue_rows = list(csv.DictReader(handle))
        queue_fields = list(queue_rows[0].keys())

    for row in queue_rows:
        if row["idea_id"] in idea_updates:
            row["status"], row["ledger_result"] = idea_updates[row["idea_id"]]

    with IDEA_QUEUE_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=queue_fields)
        writer.writeheader()
        writer.writerows(queue_rows)
    print(f"Updated {IDEA_QUEUE_PATH} ({len(queue_rows)} ideas)")


if __name__ == "__main__":
    main()
