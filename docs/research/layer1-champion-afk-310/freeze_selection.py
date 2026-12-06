"""Assemble and verify S-1 freeze decision.json and development_selection.json for Ticket #314."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from backtesting.historical_qualification import get_guardrail_calendars
from run_s2_filter import _verified_selection

TOPIC = Path(__file__).resolve().parent
BUNDLES_DIR = TOPIC / "evidence/bundles"
ALL_SUMMARY_DIR = BUNDLES_DIR / "all_bundles_summary"
FREEZE_DIR = TOPIC / "evidence/freeze"
VERIFY_DIR = FREEZE_DIR / "s1_k3_verify"
SELECTED = "bundle_310_all3"


def _sha(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def main() -> None:
    summary_rows = json.loads((ALL_SUMMARY_DIR / "summary.json").read_text(encoding="utf-8"))
    chosen_summary = next(r for r in summary_rows if r["model"] == SELECTED)
    paired_list = json.loads((VERIFY_DIR / "paired_summary.json").read_text(encoding="utf-8"))
    paired_row = next(r for r in paired_list if r["model"] == SELECTED)
    guardrail_row = json.loads((VERIFY_DIR / "guardrail_summary.json").read_text(encoding="utf-8"))[SELECTED]

    calendars = {
        cal_name: [[gw, str(chip)] for gw, chip in cal]
        for cal_name, cal in get_guardrail_calendars("2025-26").items()
    }
    decision = {
        "issue": 314,
        "map_issue": 310,
        "season": "2025-26",
        "champion": chosen_summary["champion"],
        "selectable": [r["model"] for r in summary_rows],
        "selected": SELECTED,
        "members": ["ext20_t15_k800_g20", "bps_rule_pure", "ns_cameo_d85_k2"],
        "registered_calendars": calendars,
        "protocol_hash": chosen_summary["protocol_hash"],
        "source_sha256": chosen_summary["source_sha256"],
        "historical_filter_looks_spent": 0,
        "paired": paired_row,
        "rolling_guardrail": guardrail_row,
        "evidence_sha256": {
            "registered_batch.json": _sha(BUNDLES_DIR / "registered_batch.json"),
            "all_bundles_summary.json": _sha(ALL_SUMMARY_DIR / "summary.json"),
            "all_bundles_paired_summary.json": _sha(ALL_SUMMARY_DIR / "paired_summary.json"),
            "s1_k3_map.json": _sha(FREEZE_DIR / "s1_k3_map.json"),
            "s1_k3_guardrail_summary.json": _sha(VERIFY_DIR / "guardrail_summary.json"),
        },
    }
    decision_path = FREEZE_DIR / "decision.json"
    decision_path.write_text(json.dumps(decision, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    selection = {
        "schema_version": 1,
        "champion": chosen_summary["champion"],
        "champion_evaluation_identity": chosen_summary["champion_evaluation_identity"],
        "champion_model_version_hash": chosen_summary["champion_model_version_hash"],
        "model": SELECTED,
        "source_sha256": chosen_summary["source_sha256"],
        "model_version_hash": chosen_summary["model_version_hash"],
        "evaluation_identity": chosen_summary["evaluation_identity"],
        "protocol_hash": chosen_summary["protocol_hash"],
        "prototype_path": "docs/research/candidate-ideation/prototypes/afk310_bundles/prototypes.py",
        "parameters": {
            "use_ext20": True,
            "tau_threat": 15.0,
            "k_oop": 800.0,
            "gamma_oop": 0.20,
            "use_bps_rule": True,
            "use_cameo_eb": True,
            "cameo_decay": 0.85,
            "cameo_k": 2.0,
        },
        "development_summary": {
            "path": "../bundles/all_bundles_summary/summary.json",
            "sha256": _sha(ALL_SUMMARY_DIR / "summary.json"),
        },
        "development_guard_margins": {
            "path": "../bundles/all_bundles_summary/guard_margins.json",
            "sha256": _sha(ALL_SUMMARY_DIR / "guard_margins.json"),
        },
        "development_prefix_parity": {
            "path": "../bundles/all_bundles_summary/prefix_parity.csv",
            "sha256": _sha(ALL_SUMMARY_DIR / "prefix_parity.csv"),
        },
        "development_followup": {
            "path": "decision.json",
            "sha256": _sha(decision_path),
        },
        "selected_at_utc": "2026-12-06T10:14:00+00:00",
    }
    selection_path = FREEZE_DIR / "development_selection.json"
    selection_path.write_text(json.dumps(selection, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    verified = _verified_selection(selection_path)
    print(f"Verified FrozenSelection: lane={verified.lane} arms={list(verified.arms)} pin={verified.pin_digest[:12]}")


if __name__ == "__main__":
    main()
