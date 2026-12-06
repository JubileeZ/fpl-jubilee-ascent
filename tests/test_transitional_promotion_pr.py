"""TDD specs for 2026-27 transitional operator-approved Provisional Active promotion (ADR 0078)."""

from __future__ import annotations

import csv
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backtesting.adoption_transaction import AUTHORIZED_ADOPTION_DIFF_FILES
from backtesting.portable_evidence import compute_serving_model_closure
from backtesting.promotion_evidence import content_hash
from backtesting.season_rules import load_season_lifecycle
from commands import manage_champion_adoption as mca_cmd
from commands.manage_champion_adoption import CERTIFICATION_DIGEST_EXPECTED, main as adoption_main
from commands.produce_validation_evidence import main as produce_main
from models.selection import ModelSelection, load_model_selection, save_model_selection


def _write_ledger(path: Path, *, status: str = "historically_qualified", candidate: str = "bundle_292_minutes_goals", champion: str = "def_xg_shrink_challenger") -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["status", "lever", "tried_as", "baseline", "result", "evidence_date", "revisit_after", "evidence_path"],
        )
        writer.writeheader()
        writer.writerow(
            {
                "status": status,
                "lever": "Test lever",
                "tried_as": candidate,
                "baseline": champion,
                "result": "test",
                "evidence_date": "2026-12-06",
                "revisit_after": "",
                "evidence_path": "docs/research/non-minutes-legacy-retest/minutes-goals-historical-filter.md",
            }
        )


def _setup_transitional_fixture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    active_season: str = "2026-27",
) -> tuple[Path, Path, Path, Path, Path, ModelSelection, dict[str, object], list[str]]:
    champion = "def_xg_shrink_challenger"
    candidate = "bundle_292_minutes_goals"
    evidence = tmp_path / "validation-evidence"
    base = tmp_path / "base_selection.json"
    head = tmp_path / "config" / "model_selection.json"
    head.parent.mkdir(parents=True, exist_ok=True)
    receipt_path = tmp_path / "config" / "model_selection.adoption.json"
    ledger = tmp_path / "candidate_ledger.csv"
    _write_ledger(ledger, status="historically_qualified", candidate=candidate, champion=champion)

    monkeypatch.setattr(
        mca_cmd,
        "load_season_lifecycle",
        lambda *_a, **_kw: SimpleNamespace(season_for_role=lambda role: active_season if role == "active_validation" else "2025-26"),
    )

    assert produce_main([
        "freeze", "--evidence-root", str(evidence), "--season", active_season,
        "--development-season", "2025-26", "--champion", champion,
        "--candidates", candidate,
        "--slate-id", "test-slate-2026-27", "--approval-reference", "https://github.com/JubileeZ/fpl-jubilee-ascent/issues/297",
        "--time-limit-seconds", "600", "--protocol-version", "v2.0",
    ]) == 0
    base_sel = load_model_selection(evidence / "selection.json")
    save_model_selection(base_sel, base)

    proposed_sel = ModelSelection(champion=candidate, candidates=())
    save_model_selection(proposed_sel, head)

    protocol = json.loads((evidence / "protocol.json").read_bytes())
    closure = compute_serving_model_closure((champion, candidate))
    receipt: dict[str, object] = {
        "schema_version": 1,
        "promotion_mode": "transitional_2026_27_operator_approval",
        "season": active_season,
        "slate_id": "test-slate-2026-27",
        "candidate_name": candidate,
        "former_champion": champion,
        "approved_by": "JubileeZ",
        "approval_reference": "https://github.com/JubileeZ/fpl-jubilee-ascent/issues/297",
        "protocol_hash": content_hash(protocol),
        "certification_digest": CERTIFICATION_DIGEST_EXPECTED,
        "serving_model_closure_hash": closure.serving_model_closure_hash,
        "evaluator_code_hash": closure.evaluator_code_hash,
    }
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    args = [
        "verify-transitional-promotion-pr",
        "--evidence-root", str(evidence),
        "--base-selection-path", str(base),
        "--selection-path", str(head),
        "--ledger-path", str(ledger),
    ]
    for changed in sorted(AUTHORIZED_ADOPTION_DIFF_FILES):
        args.extend(["--changed-file", changed])
    return evidence, base, head, receipt_path, ledger, base_sel, receipt, args


def test_transitional_promotion_accepts_valid_2026_27_pr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ev, _base, _head, _rec_path, _ledger, _base_sel, _rec, args = _setup_transitional_fixture(tmp_path, monkeypatch)
    assert adoption_main(args) == 0


def test_transitional_promotion_rejects_future_season_2027_28(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ev, _base, _head, _rec_path, _ledger, _base_sel, _rec, args = _setup_transitional_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(
        mca_cmd,
        "load_season_lifecycle",
        lambda *_a, **_kw: SimpleNamespace(season_for_role=lambda role: "2027-28" if role == "active_validation" else "2026-27"),
    )
    with pytest.raises(ValueError, match="2026-27"):
        adoption_main(args)


def test_transitional_promotion_rejects_non_provisional_or_unclosed_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ev, base, head, _rec_path, _ledger, base_sel, _rec, args = _setup_transitional_fixture(tmp_path, monkeypatch)

    save_model_selection(replace(base_sel, podium_sealed=False), base)
    with pytest.raises(ValueError, match="sealed 2026-27"):
        adoption_main(args)
    save_model_selection(base_sel, base)

    save_model_selection(ModelSelection(champion="def_xg_shrink_challenger", candidates=()), head)
    with pytest.raises(ValueError, match="Provisional Active"):
        adoption_main(args)

    save_model_selection(
        ModelSelection(
            champion="bundle_292_minutes_goals",
            candidates=("adaptive_causal_challenger",),
            provisional_active="adaptive_causal_challenger",
            podium_frozen_season="2026-27",
            podium_sealed=True,
        ),
        head,
    )
    with pytest.raises(ValueError, match="close the frozen slate"):
        adoption_main(args)


def test_transitional_promotion_rejects_unauthorized_diff_unqualified_ledger_and_bad_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ev, _base, _head, rec_path, ledger, _base_sel, rec, args = _setup_transitional_fixture(tmp_path, monkeypatch)

    with pytest.raises(ValueError, match="unauthorized file diff"):
        adoption_main([*args, "--changed-file", "models/bundle_292_minutes_goals.py"])

    _write_ledger(ledger, status="inconclusive")
    with pytest.raises(ValueError, match="historically_qualified"):
        adoption_main(args)
    _write_ledger(ledger, status="historically_qualified")

    rec_path.write_text(json.dumps({**rec, "approved_by": ""}), encoding="utf-8")
    with pytest.raises(ValueError, match="approved_by"):
        adoption_main(args)

    rec_path.write_text(json.dumps({**rec, "evaluator_code_hash": "0" * 64}), encoding="utf-8")
    with pytest.raises(ValueError, match="evaluator_code_hash"):
        adoption_main(args)


def test_transitional_promotion_rejects_failed_certification_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ev, _base, _head, _rec_path, _ledger, _base_sel, _rec, args = _setup_transitional_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(
        mca_cmd,
        "verify_certification_artifacts",
        lambda *_a, **_kw: {"passed": False, "errors": ["evaluator drift"]},
    )
    with pytest.raises(ValueError, match="certification"):
        adoption_main(args)
    assert load_season_lifecycle().season_for_role("active_validation") == "2026-27"
