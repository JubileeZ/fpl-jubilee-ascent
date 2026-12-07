"""Assemble and verify S-1 freeze decision.json and development_selection.json for glm_def_l10_sup_k8."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[3]
TOPIC = Path(__file__).resolve().parent
IDEATION = REPO / "docs/research/candidate-ideation"
NON_MINUTES = REPO / "docs/research/non-minutes-legacy-retest"
for _p in (REPO, IDEATION, NON_MINUTES):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from backtesting.historical_qualification import get_guardrail_calendars  # noqa: E402
from run_s2_filter import _verified_selection  # noqa: E402

EV_DIR = TOPIC / "evidence/standalone/glm_def_l10_sup_k8"
FREEZE_DIR = TOPIC / "evidence/freeze"
VERIFY_DIR = FREEZE_DIR / "s1_k3_verify"
SELECTED = "glm_def_l10_sup_k8"


def _sha(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def main() -> None:
    summary_rows = json.loads((EV_DIR / "summary.json").read_text(encoding="utf-8"))
    chosen_summary = next(r for r in summary_rows if r["model"] == SELECTED)
    paired_list = json.loads((VERIFY_DIR / "paired_summary.json").read_text(encoding="utf-8"))
    paired_row = next(r for r in paired_list if r["model"] == SELECTED)
    guardrail_row = json.loads((VERIFY_DIR / "guardrail_summary.json").read_text(encoding="utf-8"))[SELECTED]

    calendars = {
        cal_name: [[gw, str(chip)] for gw, chip in cal]
        for cal_name, cal in get_guardrail_calendars("2025-26").items()
    }
    decision = {
        "season": "2025-26",
        "champion": chosen_summary["champion"],
        "selectable": [r["model"] for r in summary_rows],
        "selected": SELECTED,
        "registered_calendars": calendars,
        "protocol_hash": chosen_summary["protocol_hash"],
        "source_sha256": chosen_summary["source_sha256"],
        "historical_filter_looks_spent": 0,
        "paired": paired_row,
        "rolling_guardrail": guardrail_row,
        "evidence_sha256": {
            "summary.json": _sha(EV_DIR / "summary.json"),
            "paired_summary.json": _sha(EV_DIR / "paired_summary.json"),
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
        "prototype_path": "docs/research/candidate-ideation/prototypes/sched_glm_def_sup/prototypes.py",
        "parameters": {
            "ridge_lam": 10.0,
            "l2_club": 15.0,
            "support_k": 8.0,
        },
        "development_summary": {
            "path": "../standalone/glm_def_l10_sup_k8/summary.json",
            "sha256": _sha(EV_DIR / "summary.json"),
        },
        "development_guard_margins": {
            "path": "../standalone/glm_def_l10_sup_k8/guard_margins.json",
            "sha256": _sha(EV_DIR / "guard_margins.json"),
        },
        "development_prefix_parity": {
            "path": "../standalone/glm_def_l10_sup_k8/prefix_parity.csv",
            "sha256": _sha(EV_DIR / "prefix_parity.csv"),
        },
        "development_followup": {
            "path": "decision.json",
            "sha256": _sha(decision_path),
        },
    }
    selection_path = FREEZE_DIR / "development_selection.json"
    selection_path.write_text(json.dumps(selection, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    verified = _verified_selection(selection_path)
    print(f"Verified FrozenSelection: lane={verified.lane} arms={list(verified.arms)} pin={verified.pin_digest[:12]}")


if __name__ == "__main__":
    main()
