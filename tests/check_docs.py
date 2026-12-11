"""Universal, zero-maintenance documentation invariants gate."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MAX_DOC_BYTES = 4096

ROUTING_DOCS: tuple[str, ...] = (
    "ROADMAP.md",
    "docs/agents/current-state.md",
    "CONTEXT-MAP.md",
    "docs/adr/README.md",
    "docs/agents/progress.md",
)

_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
_SKIP_PREFIXES = ("http://", "https://", "mailto:", "#")


def _strip_fenced_blocks(text: str) -> str:
    """Remove triple-backtick fenced code blocks so example links are not checked."""
    lines: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            lines.append(line)
    return "\n".join(lines)


def _check_size_caps(root: Path) -> list[str]:
    errors: list[str] = []
    for rel_path in ROUTING_DOCS:
        path = root / rel_path
        if not path.is_file():
            errors.append(f"missing required doc: {rel_path}")
            continue
        size = path.stat().st_size
        if size > MAX_DOC_BYTES:
            errors.append(f"{rel_path} exceeds {MAX_DOC_BYTES} bytes ({size} bytes)")
    return errors


def _check_champion_sync(root: Path) -> list[str]:
    selection_path = root / "config" / "model_selection.json"
    if not selection_path.is_file():
        return ["missing config/model_selection.json"]
    champion = str(json.loads(selection_path.read_text(encoding="utf-8")).get("champion", "")).strip()
    if not champion:
        return ["config/model_selection.json missing non-empty 'champion'"]

    errors: list[str] = []
    for rel_path in ("docs/agents/current-state.md", "docs/model_name.md"):
        path = root / rel_path
        if not path.is_file():
            errors.append(f"missing champion target doc: {rel_path}")
            continue
        if champion not in path.read_text(encoding="utf-8"):
            errors.append(f"{rel_path} does not mention active champion '{champion}'")
    return errors


def _check_relative_links(root: Path) -> list[str]:
    errors: list[str] = []
    for rel_path in ROUTING_DOCS:
        path = root / rel_path
        if not path.is_file():
            continue
        body = _strip_fenced_blocks(path.read_text(encoding="utf-8"))
        for match in _LINK_RE.finditer(body):
            raw_target = match.group(1).strip()
            if not raw_target or raw_target.startswith(_SKIP_PREFIXES):
                continue
            target_no_title = raw_target.split()[0].strip("<>")
            target_path = target_no_title.split("#", 1)[0]
            if not target_path:
                continue
            resolved = (path.parent / target_path).resolve()
            if not resolved.exists():
                errors.append(f"{rel_path} has broken link '{raw_target}'")
    return errors


def check_docs(root: Path) -> list[str]:
    """Return all universal doc invariant violations under root."""
    return [
        *_check_size_caps(root),
        *_check_champion_sync(root),
        *_check_relative_links(root),
    ]


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    errors = check_docs(repo_root)
    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print(f"OK: all doc invariants passed ({len(ROUTING_DOCS)} routing docs <= {MAX_DOC_BYTES}B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
