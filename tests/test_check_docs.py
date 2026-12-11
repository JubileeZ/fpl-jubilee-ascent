"""Tests for tests/check_docs.py universal doc invariants."""

from __future__ import annotations

import json
from pathlib import Path

from tests.check_docs import MAX_DOC_BYTES, check_docs


def _seed_valid_repo(root: Path, champion: str = "glm_def_l10_sup_k8") -> None:
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "agents").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "adr").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "glossary").mkdir(parents=True, exist_ok=True)

    (root / "config" / "model_selection.json").write_text(
        json.dumps({"schema_version": 1, "champion": champion}),
        encoding="utf-8",
    )
    (root / "docs" / "glossary" / "fpl.md").write_text("# FPL\n", encoding="utf-8")
    (root / "ROADMAP.md").write_text(
        "# Roadmap\n\nSee [State](docs/agents/current-state.md) and [External](https://example.com).\n",
        encoding="utf-8",
    )
    (root / "docs" / "agents" / "current-state.md").write_text(
        f"# Current State\n\nChampion: `{champion}`. [Roadmap](../../ROADMAP.md#active).\n",
        encoding="utf-8",
    )
    (root / "CONTEXT-MAP.md").write_text(
        "# Context Map\n\n- [FPL](docs/glossary/fpl.md)\n",
        encoding="utf-8",
    )
    (root / "docs" / "adr" / "README.md").write_text(
        "# ADRs\n\nSee [Current State](../agents/current-state.md).\n",
        encoding="utf-8",
    )
    (root / "docs" / "agents" / "progress.md").write_text(
        "# Progress\n\nSee [Roadmap](../../ROADMAP.md).\n",
        encoding="utf-8",
    )
    (root / "docs" / "model_name.md").write_text(
        f"# Models\n\nActive Champion: `{champion}`.\n",
        encoding="utf-8",
    )


def test_check_docs_passes_on_valid_repo(tmp_path: Path) -> None:
    _seed_valid_repo(tmp_path)
    assert check_docs(tmp_path) == []


def test_check_docs_fails_on_oversized_routing_doc(tmp_path: Path) -> None:
    _seed_valid_repo(tmp_path)
    (tmp_path / "ROADMAP.md").write_text("x" * (MAX_DOC_BYTES + 1), encoding="utf-8")
    errors = check_docs(tmp_path)
    assert any("ROADMAP.md" in err and "exceeds" in err for err in errors)


def test_check_docs_fails_on_champion_mismatch(tmp_path: Path) -> None:
    _seed_valid_repo(tmp_path)
    (tmp_path / "docs" / "model_name.md").write_text("# Models\n\nLegacy only.\n", encoding="utf-8")
    errors = check_docs(tmp_path)
    assert any("docs/model_name.md" in err and "glm_def_l10_sup_k8" in err for err in errors)


def test_check_docs_fails_on_broken_relative_link(tmp_path: Path) -> None:
    _seed_valid_repo(tmp_path)
    (tmp_path / "CONTEXT-MAP.md").write_text(
        "# Context Map\n\n- [Missing](docs/glossary/missing.md#section)\n",
        encoding="utf-8",
    )
    errors = check_docs(tmp_path)
    assert any("CONTEXT-MAP.md" in err and "missing.md" in err for err in errors)


def test_check_docs_ignores_fenced_code_urls_and_anchors(tmp_path: Path) -> None:
    _seed_valid_repo(tmp_path)
    (tmp_path / "docs" / "agents" / "progress.md").write_text(
        "# Progress\n\n"
        "[Anchor](#section)\n"
        "[Mail](mailto:test@example.com)\n"
        "[Web](https://github.com/org/repo)\n"
        "```markdown\n[Fake](nonexistent/file.md)\n```\n",
        encoding="utf-8",
    )
    assert check_docs(tmp_path) == []


def test_check_docs_live_repo_invariants() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    assert check_docs(repo_root) == []
