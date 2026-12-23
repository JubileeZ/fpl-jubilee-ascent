"""Shared Official FPL snapshot manifest, semantic hash, freshness, and atomic publication (2A.1, 2A.2)."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from features.season_archive import OFFICIAL_PROCESSED_FILES

SCHEMA_VERSION = "1.0"
SNAPSHOT_SCHEMA_MAJOR = 1
DEADLINE_WINDOW = timedelta(hours=3)
OVERDUE_THRESHOLD = timedelta(hours=12)

ConsumerKind = Literal["site_scheduled", "site_push", "site_replay", "site_force_fetch", "planner"]
FetchMode = Literal["full", "probe_delta"]

_VOLATILE_BOOTSTRAP_TOP_KEYS = frozenset({"total_players"})
_VOLATILE_ELEMENT_KEYS = frozenset({
    "ep_next",
    "ep_this",
    "selected_by_percent",
    "selected_rank",
    "selected_rank_type",
    "transfers_in",
    "transfers_in_event",
    "transfers_out",
    "transfers_out_event",
})
_HISTORY_TRIGGER_FIXTURE_KEYS = ("started", "finished", "finished_provisional", "team_h_score", "team_a_score", "stats")
_REQUIRED_SNAPSHOT_FILES = (*sorted(OFFICIAL_PROCESSED_FILES), "bootstrap_static.json.gz", "fixtures_all.json.gz")


class SnapshotValidationError(ValueError):
    """Raised when a shared snapshot violates schema, season, coverage, or integrity checks."""


class SnapshotSchemaError(SnapshotValidationError):
    """Raised when snapshot schema_version is invalid or MAJOR-incompatible."""


class SnapshotSeasonError(SnapshotValidationError):
    """Raised when snapshot season does not match expected active season."""


@dataclass(frozen=True)
class FreshnessDecision:
    is_fresh: bool
    should_fetch: bool
    ttl_seconds: int | None
    age_seconds: float | None
    within_deadline_window: bool
    preserves_original_validated_at: bool
    ingestion_overdue: bool
    site_publish_overdue: bool


@dataclass(frozen=True)
class PublishResult:
    status: Literal["published", "unchanged_verified", "rejected_stale_writer"]
    snapshot_id: str
    semantic_content_hash: str
    manifest_path: Path | None


def ensure_utc(value: datetime | str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def canonical_json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    _atomic_write_bytes(path, json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8") + b"\n")


def _parse_schema_version(raw: Any) -> tuple[int, int]:
    if not isinstance(raw, str) or "." not in raw:
        raise SnapshotSchemaError(f"Invalid schema_version: {raw!r}")
    parts = raw.split(".", 1)
    try:
        return int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise SnapshotSchemaError(f"Invalid schema_version: {raw!r}") from exc


def semantic_content_hash(
    bootstrap: Mapping[str, Any],
    fixtures: list[dict[str, Any]],
    element_summaries: Mapping[int, Mapping[str, Any]],
) -> str:
    """Hash canonical decision-relevant Official FPL fields, excluding volatile traffic counters."""
    cleaned_elements = [
        {k: v for k, v in el.items() if k not in _VOLATILE_ELEMENT_KEYS}
        for el in sorted(bootstrap.get("elements", []), key=lambda row: int(row["id"]))
    ]
    cleaned_bootstrap = {
        k: v for k, v in bootstrap.items() if k not in _VOLATILE_BOOTSTRAP_TOP_KEYS and k != "elements"
    }
    cleaned_bootstrap["elements"] = cleaned_elements
    sorted_fixtures = sorted(fixtures, key=lambda row: int(row["id"]))
    cleaned_summaries = {
        str(int(pid)): list(summary.get("history", []))
        for pid, summary in sorted(element_summaries.items(), key=lambda item: int(item[0]))
    }
    digest = hashlib.sha256()
    digest.update(b"bootstrap\0")
    digest.update(canonical_json_bytes(cleaned_bootstrap))
    digest.update(b"\nfixtures\0")
    digest.update(canonical_json_bytes(sorted_fixtures))
    digest.update(b"\nsummaries\0")
    digest.update(canonical_json_bytes(cleaned_summaries))
    return digest.hexdigest()


def evaluate_freshness(
    pointer: Mapping[str, Any] | None,
    *,
    consumer: ConsumerKind,
    now_utc: datetime,
    next_deadline_utc: datetime | None,
    last_site_published_at: datetime | None = None,
) -> FreshnessDecision:
    """Evaluate consumer reuse TTL, deadline tightening, replay semantics, and 12h overdue alerts."""
    now = ensure_utc(now_utc)
    within_deadline = False
    if next_deadline_utc is not None:
        dl = ensure_utc(next_deadline_utc)
        within_deadline = timedelta(0) <= (dl - now) <= DEADLINE_WINDOW

    validated_at = ensure_utc(pointer["validated_at"]) if pointer and pointer.get("validated_at") else None
    last_verified_at = ensure_utc(pointer["last_verified_at"]) if pointer and pointer.get("last_verified_at") else validated_at
    age_seconds = (now - validated_at).total_seconds() if validated_at is not None else None
    ingestion_overdue = (now - last_verified_at) >= OVERDUE_THRESHOLD if last_verified_at is not None else False
    site_publish_overdue = (
        (now - ensure_utc(last_site_published_at)) >= OVERDUE_THRESHOLD if last_site_published_at is not None else False
    )

    if consumer == "site_replay":
        return FreshnessDecision(
            is_fresh=age_seconds is not None and age_seconds >= 0,
            should_fetch=False,
            ttl_seconds=None,
            age_seconds=age_seconds,
            within_deadline_window=within_deadline,
            preserves_original_validated_at=True,
            ingestion_overdue=ingestion_overdue,
            site_publish_overdue=site_publish_overdue,
        )
    if consumer == "site_force_fetch":
        return FreshnessDecision(
            is_fresh=False,
            should_fetch=True,
            ttl_seconds=0,
            age_seconds=age_seconds,
            within_deadline_window=within_deadline,
            preserves_original_validated_at=False,
            ingestion_overdue=ingestion_overdue,
            site_publish_overdue=site_publish_overdue,
        )

    if consumer == "planner":
        ttl = 1800 if within_deadline else 7200
    else:
        ttl = 7200 if within_deadline else 21600
    is_fresh = age_seconds is not None and 0 <= age_seconds < ttl
    return FreshnessDecision(
        is_fresh=is_fresh,
        should_fetch=not is_fresh,
        ttl_seconds=ttl,
        age_seconds=age_seconds,
        within_deadline_window=within_deadline,
        preserves_original_validated_at=False,
        ingestion_overdue=ingestion_overdue,
        site_publish_overdue=site_publish_overdue,
    )


def needs_full_element_summary_fetch(
    prev_bootstrap: Mapping[str, Any] | None,
    prev_fixtures: list[dict[str, Any]] | None,
    new_bootstrap: Mapping[str, Any],
    new_fixtures: list[dict[str, Any]],
    *,
    has_prior_summaries: bool,
    force_fetch: bool = False,
) -> bool:
    """Escalate 2-request probe to full 2+N fetch only when match history or roster could have changed."""
    if force_fetch or not has_prior_summaries or prev_bootstrap is None or prev_fixtures is None:
        return True
    prev_ids = {int(el["id"]) for el in prev_bootstrap.get("elements", [])}
    new_ids = {int(el["id"]) for el in new_bootstrap.get("elements", [])}
    if not new_ids.issubset(prev_ids):
        return True
    prev_by_id = {int(fx["id"]): fx for fx in prev_fixtures}
    for fx in new_fixtures:
        fid = int(fx["id"])
        old = prev_by_id.get(fid)
        if old is None:
            return True
        if any(fx.get(key) != old.get(key) for key in _HISTORY_TRIGGER_FIXTURE_KEYS):
            return True
    return False


def _validate_official_coverage(
    bootstrap: Mapping[str, Any],
    fixtures: list[dict[str, Any]],
    element_summaries: Mapping[int, Mapping[str, Any]],
) -> dict[str, Any]:
    elements = bootstrap.get("elements", [])
    events = bootstrap.get("events", [])
    if not elements or not events or not fixtures:
        raise SnapshotValidationError("Incomplete Official FPL payload: missing elements, events, or fixtures")
    player_ids: list[int] = []
    for el in elements:
        pid = el.get("id")
        code = el.get("code")
        if pid is None or code is None:
            raise SnapshotValidationError(f"Player missing id or immutable code: {el!r}")
        player_ids.append(int(pid))
    if len(set(player_ids)) != len(player_ids):
        raise SnapshotValidationError("Duplicate player id detected in bootstrap_static")
    missing_summaries = set(player_ids) - {int(k) for k in element_summaries}
    if missing_summaries:
        raise SnapshotValidationError(f"Incomplete element_summary coverage: {len(missing_summaries)} missing")
    fixture_ids = [int(fx["id"]) for fx in fixtures if fx.get("id") is not None]
    if len(fixture_ids) != len(fixtures) or len(set(fixture_ids)) != len(fixture_ids):
        raise SnapshotValidationError("Missing or duplicate fixture id detected in fixtures_all")
    next_event = next((ev for ev in events if ev.get("is_next")), None)
    return {
        "player_count": len(player_ids),
        "fixture_count": len(fixtures),
        "finished_fixture_count": sum(1 for fx in fixtures if fx.get("finished")),
        "next_gw": int(next_event["id"]) if next_event and next_event.get("id") is not None else None,
        "next_deadline_utc": next_event.get("deadline_time") if next_event else None,
    }


def _prune_old_directories(container: Path, keep_names: set[str], max_retained: int) -> None:
    if not container.is_dir():
        return
    dirs = sorted(
        (p for p in container.iterdir() if p.is_dir() and not p.name.startswith(".staging-")),
        key=lambda p: p.name,
    )
    excess = len(dirs) - max(1, max_retained)
    for path in dirs:
        if excess <= 0:
            break
        if path.name in keep_names:
            continue
        shutil.rmtree(path)
        excess -= 1


def stage_and_publish_official_snapshot(
    root: Path,
    *,
    season: str,
    processed_dir: Path,
    bootstrap: Mapping[str, Any],
    fixtures: list[dict[str, Any]],
    element_summaries: Mapping[int, Mapping[str, Any]],
    observed_at: datetime,
    validated_at: datetime,
    producing_sha: str,
    producing_run_id: str,
    fetch_mode: FetchMode = "full",
    element_summary_source_snapshot_id: str | None = None,
    max_retained: int = 3,
) -> PublishResult:
    """Stage immutable Official files + manifest, verify hashes, and advance latest_official.json monotonically."""
    obs_dt = ensure_utc(observed_at)
    val_dt = ensure_utc(validated_at)
    coverage = _validate_official_coverage(bootstrap, fixtures, element_summaries)
    if fetch_mode == "probe_delta" and not element_summary_source_snapshot_id:
        raise SnapshotValidationError("probe_delta requires element_summary_source_snapshot_id")

    sem_hash = semantic_content_hash(bootstrap, fixtures, element_summaries)
    official_dir = root / "official"
    snapshots_dir = official_dir / "snapshots"
    pointer_path = official_dir / "latest_official.json"

    current: dict[str, Any] | None = (
        json.loads(pointer_path.read_text(encoding="utf-8")) if pointer_path.is_file() else None
    )
    if current is not None:
        curr_val = ensure_utc(current["validated_at"])
        if val_dt <= curr_val:
            return PublishResult(
                status="rejected_stale_writer",
                snapshot_id=str(current["snapshot_id"]),
                semantic_content_hash=str(current["semantic_content_hash"]),
                manifest_path=official_dir / "snapshots" / str(current["snapshot_id"]) / "manifest.json",
            )
        if current.get("semantic_content_hash") == sem_hash and current.get("season") == season:
            updated_pointer = {**current, "last_verified_at": val_dt.isoformat()}
            atomic_write_json(pointer_path, updated_pointer)
            return PublishResult(
                status="unchanged_verified",
                snapshot_id=str(current["snapshot_id"]),
                semantic_content_hash=sem_hash,
                manifest_path=official_dir / "snapshots" / str(current["snapshot_id"]) / "manifest.json",
            )

    snapshot_id = f"{val_dt.strftime('%Y%m%dT%H%M%SZ')}_{sem_hash[:12]}"
    stage_dir = snapshots_dir / f".staging-{snapshot_id}-{os.getpid()}"
    final_dir = snapshots_dir / snapshot_id
    stage_dir.mkdir(parents=True, exist_ok=True)
    try:
        files_meta: dict[str, dict[str, Any]] = {}
        for name in sorted(OFFICIAL_PROCESSED_FILES):
            src = processed_dir / name
            if not src.is_file():
                raise SnapshotValidationError(f"Missing processed Official file: {name}")
            dest = stage_dir / name
            shutil.copy2(src, dest)
            files_meta[name] = {"sha256": _file_sha256(dest), "bytes": dest.stat().st_size}

        for name, payload in (("bootstrap_static.json.gz", bootstrap), ("fixtures_all.json.gz", fixtures)):
            dest = stage_dir / name
            dest.write_bytes(gzip.compress(canonical_json_bytes(payload), mtime=0))
            files_meta[name] = {"sha256": _file_sha256(dest), "bytes": dest.stat().st_size}

        manifest: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "snapshot_id": snapshot_id,
            "season": season,
            "producing_sha": producing_sha,
            "producing_run_id": producing_run_id,
            "observed_at": obs_dt.isoformat(),
            "validated_at": val_dt.isoformat(),
            "fetch_mode": fetch_mode,
            "element_summary_source_snapshot_id": element_summary_source_snapshot_id,
            "semantic_content_hash": sem_hash,
            "files": files_meta,
            "coverage": coverage,
        }
        atomic_write_json(stage_dir / "manifest.json", manifest)

        for name in _REQUIRED_SNAPSHOT_FILES:
            if _file_sha256(stage_dir / name) != files_meta[name]["sha256"]:
                raise SnapshotValidationError(f"Staged file hash verification failed: {name}")

        if final_dir.exists():
            shutil.rmtree(final_dir)
        os.replace(stage_dir, final_dir)
    except Exception:
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
        raise

    pointer = {
        "schema_version": SCHEMA_VERSION,
        "season": season,
        "snapshot_id": snapshot_id,
        "manifest_path": f"official/snapshots/{snapshot_id}/manifest.json",
        "semantic_content_hash": sem_hash,
        "validated_at": val_dt.isoformat(),
        "last_verified_at": val_dt.isoformat(),
    }
    atomic_write_json(pointer_path, pointer)
    _prune_old_directories(snapshots_dir, keep_names={snapshot_id}, max_retained=max_retained)
    return PublishResult(
        status="published",
        snapshot_id=snapshot_id,
        semantic_content_hash=sem_hash,
        manifest_path=final_dir / "manifest.json",
    )


def publish_planner_prep(
    root: Path,
    *,
    official_snapshot_id: str,
    prep_sha: str,
    payload: Mapping[str, Any],
    generated_at: datetime,
    max_retained: int = 3,
) -> Path:
    """Publish Derived Planner Prep separately from Official Snapshot pointer."""
    gen_dt = ensure_utc(generated_at)
    prep_id = f"{gen_dt.strftime('%Y%m%dT%H%M%SZ')}_{prep_sha[:12]}"
    prep_root = root / "planner_prep"
    prep_dir = prep_root / "runs" / prep_id
    prep_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(
        prep_dir / "prep.json",
        {
            "schema_version": SCHEMA_VERSION,
            "planner_prep_id": prep_id,
            "official_snapshot_id": official_snapshot_id,
            "prep_sha": prep_sha,
            "generated_at": gen_dt.isoformat(),
            "payload": dict(payload),
        },
    )
    pointer_path = prep_root / "latest_planner_prep.json"
    atomic_write_json(
        pointer_path,
        {
            "schema_version": SCHEMA_VERSION,
            "planner_prep_id": prep_id,
            "official_snapshot_id": official_snapshot_id,
            "prep_sha": prep_sha,
            "generated_at": gen_dt.isoformat(),
            "path": f"planner_prep/runs/{prep_id}/prep.json",
        },
    )
    _prune_old_directories(prep_root / "runs", keep_names={prep_id}, max_retained=max_retained)
    return pointer_path


def validate_snapshot_for_consumer(
    root: Path,
    snapshot_id: str,
    *,
    expected_season: str,
    required_minor: int = 0,
) -> dict[str, Any]:
    """Validate schema MAJOR/MINOR, season, presence, and per-file SHA-256 before any consumer load."""
    snap_dir = root / "official" / "snapshots" / snapshot_id
    manifest_path = snap_dir / "manifest.json"
    if not manifest_path.is_file():
        raise SnapshotValidationError(f"Missing manifest for snapshot {snapshot_id}")
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    major, minor = _parse_schema_version(manifest.get("schema_version"))
    if major != SNAPSHOT_SCHEMA_MAJOR:
        raise SnapshotSchemaError(
            f"Incompatible schema MAJOR version {major} (expected {SNAPSHOT_SCHEMA_MAJOR}); upgrade required."
        )
    if minor < required_minor:
        raise SnapshotSchemaError(
            f"Snapshot schema MINOR version {minor} is older than required {required_minor}."
        )
    if manifest.get("season") != expected_season:
        raise SnapshotSeasonError(
            f"Snapshot season mismatch: got {manifest.get('season')!r}, expected {expected_season!r}"
        )
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise SnapshotValidationError("Manifest missing files map")
    for name in _REQUIRED_SNAPSHOT_FILES:
        file_entry = files.get(name)
        target = snap_dir / name
        if not isinstance(file_entry, dict) or not target.is_file():
            raise SnapshotValidationError(f"Missing required snapshot file: {name}")
        actual = _file_sha256(target)
        expected = file_entry.get("sha256")
        if actual != expected:
            raise SnapshotValidationError(
                f"Corrupt snapshot hash for {name}: expected {expected}, got {actual}"
            )
    return manifest
