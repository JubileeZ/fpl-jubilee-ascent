"""Verify a finalized Comparison Slate through the protected PR check."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from backtesting.season_rules import load_season_lifecycle
from commands.manage_champion_adoption import main as adoption_main
from commands.produce_validation_evidence import main as produce_main
from models.selection import ModelSelection, load_model_selection, save_model_selection


def test_seal_requires_matching_frozen_evidence_and_an_unchanged_champion(tmp_path: Path) -> None:
    champion = "def_xg_shrink_challenger"
    candidate = "adaptive_causal_challenger"
    evidence = tmp_path / "validation-evidence"
    base = tmp_path / "base.json"
    head = tmp_path / "head.json"
    lifecycle = load_season_lifecycle()
    save_model_selection(ModelSelection(champion=champion, candidates=(candidate,)), base)
    assert produce_main([
        "freeze", "--evidence-root", str(evidence), "--season", lifecycle.season_for_role("active_validation"),
        "--development-season", lifecycle.season_for_role("development"), "--champion", champion,
        "--candidates", candidate,
        "--slate-id", "comparison-test", "--approval-reference", "test-protocol-review",
        "--time-limit-seconds", "600", "--protocol-version", "v2.0",
    ]) == 0
    selection = load_model_selection(evidence / "selection.json")
    save_model_selection(selection, head)
    args = [
        "verify-slate-freeze-pr", "--evidence-root", str(evidence),
        "--base-selection-path", str(base), "--selection-path", str(head),
    ]

    assert adoption_main(args) == 0

    registry = evidence / "registry.jsonl"
    registered = registry.read_bytes()
    registry.unlink()
    with pytest.raises(ValueError, match="registered finalist"):
        adoption_main(args)
    registry.write_bytes(registered)

    save_model_selection(
        replace(selection, champion=candidate, candidates=(champion,), provisional_active=champion),
        head,
    )
    with pytest.raises(ValueError, match="preserve the Confirmed Champion"):
        adoption_main(args)

    save_model_selection(selection, head)
    save_model_selection(selection, base)
    with pytest.raises(ValueError, match="unsealed Comparison Slate"):
        adoption_main(args)

    save_model_selection(ModelSelection(champion=champion, candidates=(candidate,)), base)
    protocol_path = evidence / "protocol.json"
    protocol = json.loads(protocol_path.read_bytes())
    protocol["statistics"]["approval_reference"] = "different-review"
    protocol_path.write_text(json.dumps(protocol), encoding="utf-8")
    with pytest.raises(ValueError, match="protocol hash"):
        adoption_main(args)
