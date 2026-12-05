"""Verify a finalized Comparison Slate through the protected PR check."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from backtesting.confirmation_registry import ConfirmationRegistry
from backtesting.promotion_evidence import content_hash, current_model_source_hash
from backtesting.season_rules import load_season_lifecycle
from commands import manage_champion_adoption as mca_cmd
from commands.manage_champion_adoption import main as adoption_main
from commands.produce_validation_evidence import main as produce_main
from models.selection import ModelSelection, load_model_selection, save_model_selection


def _setup_valid_freeze_pr_fixture(tmp_path: Path) -> tuple[Path, Path, Path, ModelSelection, list[str]]:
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
    return evidence, base, head, selection, args


def test_seal_requires_matching_frozen_evidence_and_an_unchanged_champion(tmp_path: Path) -> None:
    champion = "def_xg_shrink_challenger"
    candidate = "adaptive_causal_challenger"
    evidence, base, head, selection, args = _setup_valid_freeze_pr_fixture(tmp_path)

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


def test_seal_rejects_evaluator_code_hash_mismatch_in_slate(tmp_path: Path) -> None:
    evidence, _base, _head, _selection, args = _setup_valid_freeze_pr_fixture(tmp_path)
    slate_path = evidence / "slate.json"
    slate = json.loads(slate_path.read_bytes())
    slate["evaluator_code_hash"] = "0" * 64
    slate_path.write_text(json.dumps(slate), encoding="utf-8")

    with pytest.raises(ValueError, match="serving closure|evaluator"):
        adoption_main(args)


def test_seal_rejects_tampered_certified_protocol_parameters_even_when_rehashed(tmp_path: Path) -> None:
    evidence, _base, head, selection, args = _setup_valid_freeze_pr_fixture(tmp_path)
    candidate = selection.candidates[0]
    protocol_path = evidence / "protocol.json"
    protocol = json.loads(protocol_path.read_bytes())
    protocol["statistics"]["gw1_4_material_loss_limit"] = 999.0
    protocol_path.write_text(json.dumps(protocol), encoding="utf-8")
    new_protocol_hash = content_hash(protocol)

    rebound_selection = replace(selection, frozen_protocol_hash=new_protocol_hash)
    save_model_selection(rebound_selection, evidence / "selection.json")
    save_model_selection(rebound_selection, head)

    dev_path = evidence / "development_selections" / f"{candidate}.json"
    dev_payload = json.loads(dev_path.read_bytes())
    dev_payload["protocol_hash"] = new_protocol_hash
    dev_bytes = (json.dumps(dev_payload, sort_keys=True) + "\n").encode("utf-8")
    dev_path.write_bytes(dev_bytes)
    dev_sha = hashlib.sha256(dev_bytes).hexdigest()

    registry_path = evidence / "registry.jsonl"
    registry_path.unlink()
    params_hash = content_hash(json.loads((evidence / "parameters.json").read_bytes()))
    ConfirmationRegistry(registry_path).register_finalist(
        candidate,
        selection.champion,
        f"family-{candidate}",
        current_model_source_hash(),
        params_hash,
        dev_sha,
        new_protocol_hash,
        requested_seasons=(selection.podium_frozen_season or "2026-27",),
        max_family_attempts=1,
    )

    with pytest.raises(ValueError, match="certified"):
        adoption_main(args)


def test_seal_rejects_failed_certification_artifacts_verification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _evidence, _base, _head, _selection, args = _setup_valid_freeze_pr_fixture(tmp_path)
    monkeypatch.setattr(
        mca_cmd,
        "verify_certification_artifacts",
        lambda *_a, **_kw: {"passed": False, "errors": ["evaluator revision drift"]},
    )

    with pytest.raises(ValueError, match="certification"):
        adoption_main(args)
