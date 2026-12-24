"""Allowlist guard, public observations, and two-device hydration for live-football-data (2B.1, 2B.2)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from features.live_snapshot import (
    SnapshotSchemaError,
    SnapshotSeasonError,
    SnapshotValidationError,
    atomic_write_json,
    canonical_json_bytes,
    ensure_utc,
    evaluate_freshness,
    validate_snapshot_for_consumer,
)

_SAFE_OBS_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _observation_path(root: Path, observation_id: str) -> Path:
    if not _SAFE_OBS_ID_RE.fullmatch(observation_id):
        raise ValueError(f"Invalid observation_id: {observation_id!r}")
    return root / f"{observation_id}.json"
_SEASON_DIR_RE = re.compile(r"^\d{4}-\d{2}$")

COMPACTION_SOFT_LIMIT_BYTES = 100 * 1024 * 1024
MIGRATION_PACK_LIMIT_BYTES = 250 * 1024 * 1024
MIGRATION_FETCH_SECONDS_LIMIT = 15.0

ALLOWED_TOP_DIRS = frozenset({"official", "planner_prep", "observations"})
_VALID_CLAIM_TYPES = frozenset({"injury", "suspension", "role", "transfer", "fixture_change", "retraction"})
_VALID_STATUSES = frozenset({"active", "superseded", "withdrawn", "expired"})
_CLUB_SCOPED_CLAIMS = frozenset({"role", "fixture_change"})
_REQUIRED_OBS_KEYS = frozenset({
    "observation_id",
    "player_code",
    "player_id",
    "club_id",
    "fixture_scope",
    "source_url",
    "source_name",
    "published_at",
    "retrieved_at",
    "claim_type",
    "expires_at",
    "status",
})
_FORBIDDEN_PAYLOAD_KEYS = frozenset({
    "entry_id",
    "fpl_token",
    "fpl_password",
    "fpl_email",
    "token",
    "jwt",
    "secret",
    "api_key",
    "user_picks",
    "my_team",
    "watchlist",
    "shortlist",
    "preferences",
})
_FORBIDDEN_PATH_TOKENS = (
    "me.json",
    "my_team",
    "user_picks",
    "user_state",
    "user_chips",
    "element_summary_",
    "availability-snapshots",
    "validation-evidence",
    "data/external",
    "watchlist",
    "shortlist",
    "preferences",
    "xmins_override",
    "solution.json",
    "receipt",
)


@dataclass(frozen=True)
class MergedObservations:
    active: list[dict[str, Any]]
    audit: list[dict[str, Any]]
    conflict_count: int
    active_observations_digest: str


@dataclass(frozen=True)
class HydrationDigest:
    official_snapshot_id: str | None
    semantic_content_hash: str | None
    planner_prep_id: str | None
    active_observations_digest: str
    conflict_count: int
    pending_local_count: int
    hydration_status: Literal["fresh", "stale_offline", "local_fallback"]
    last_known_good_snapshot_id: str | None


@dataclass(frozen=True)
class HydrationResult:
    digest: HydrationDigest
    manifest: dict[str, Any] | None
    observations: MergedObservations
    warnings: list[str]


def evaluate_branch_health(pack_bytes: int, fetch_seconds: float) -> dict[str, bool]:
    """Evaluate 100 MB compaction and 250 MB / 15s object-storage migration thresholds."""
    return {
        "needs_compaction": pack_bytes >= COMPACTION_SOFT_LIMIT_BYTES,
        "needs_object_storage_migration": (
            pack_bytes >= MIGRATION_PACK_LIMIT_BYTES or fetch_seconds > MIGRATION_FETCH_SECONDS_LIMIT
        ),
    }


def _scan_forbidden_keys(obj: Any, path: str, violations: list[str]) -> None:
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            key_str = str(key).lower()
            if key_str in _FORBIDDEN_PAYLOAD_KEYS:
                violations.append(f"{path}: forbidden field '{key}'")
            _scan_forbidden_keys(value, path, violations)
    elif isinstance(obj, list):
        for item in obj:
            _scan_forbidden_keys(item, path, violations)


def validate_live_branch_paths(
    paths: Iterable[str],
    payloads: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[str]:
    """Reject any path or JSON key disallowed on live-football-data."""
    violations: list[str] = []
    for raw_path in paths:
        norm = raw_path.replace("\\", "/").lstrip("./")
        top = norm.split("/", 1)[0] if "/" in norm else norm
        if top not in ALLOWED_TOP_DIRS:
            violations.append(f"{norm}: top-level path outside allowlist {sorted(ALLOWED_TOP_DIRS)}")
            continue
        if top == "observations":
            parts = norm.split("/")
            if len(parts) < 3 or not _SEASON_DIR_RE.match(parts[1]) or not parts[-1].endswith(".json"):
                violations.append(f"{norm}: observations must live under observations/<YYYY-YY>/<id>.json")
                continue
        lower = norm.lower()
        for token in _FORBIDDEN_PATH_TOKENS:
            if token in lower:
                violations.append(f"{norm}: contains forbidden token '{token}'")
                break
        if lower.endswith(".csv"):
            violations.append(f"{norm}: CSV files are prohibited on live-football-data")
        if payloads and raw_path in payloads:
            _scan_forbidden_keys(payloads[raw_path], norm, violations)
    return violations


def default_expiry_utc(
    claim_type: str,
    *,
    observed_at: datetime,
    fixture_kickoff_utc: datetime | None = None,
    next_deadline_utc: datetime | None = None,
    stated_return_utc: datetime | None = None,
) -> datetime:
    """Compute default expiry: kickoff/deadline for fixture-scoped claims; return date or 14 days for long-term."""
    obs_dt = ensure_utc(observed_at)
    if claim_type in {"injury", "suspension"}:
        if stated_return_utc is not None:
            return ensure_utc(stated_return_utc)
        if fixture_kickoff_utc is not None:
            return ensure_utc(fixture_kickoff_utc)
        return obs_dt + timedelta(days=14)
    if fixture_kickoff_utc is not None:
        return ensure_utc(fixture_kickoff_utc)
    if next_deadline_utc is not None:
        return ensure_utc(next_deadline_utc)
    return obs_dt + timedelta(days=7)


def validate_public_observation(obs: Mapping[str, Any]) -> dict[str, Any]:
    """Validate required provenance fields and forbid private fields on a public observation."""
    missing = _REQUIRED_OBS_KEYS - set(obs.keys())
    if missing:
        raise ValueError(f"Public observation missing required fields: {sorted(missing)}")
    if obs["claim_type"] not in _VALID_CLAIM_TYPES:
        raise ValueError(f"Invalid claim_type: {obs['claim_type']!r}")
    if obs["status"] not in _VALID_STATUSES:
        raise ValueError(f"Invalid observation status: {obs['status']!r}")
    source_url = str(obs["source_url"])
    if not source_url.startswith("https://"):
        raise ValueError(f"Public observation source_url must be HTTPS: {source_url!r}")
    scope = obs["fixture_scope"]
    if not isinstance(scope, Mapping) or "season" not in scope:
        raise ValueError("Public observation fixture_scope must include season")
    violations: list[str] = []
    _scan_forbidden_keys(obs, str(obs["observation_id"]), violations)
    if violations:
        raise ValueError(f"Public observation contains forbidden fields: {violations}")
    return dict(obs)


def write_observation_file(observations_root: Path, obs: Mapping[str, Any]) -> Path:
    """Persist one immutable JSON file per observation_id under observations/<season>/."""
    validated = validate_public_observation(obs)
    season = str(validated["fixture_scope"]["season"])
    obs_id = str(validated["observation_id"])
    if not _SEASON_DIR_RE.match(season):
        raise ValueError(f"Invalid season directory: {season!r}")
    target = _observation_path(observations_root / season, obs_id)
    if target.exists():
        raise FileExistsError(f"Observation file already exists and is immutable: {target}")
    atomic_write_json(target, validated)
    return target


def supersede_club_scoped_on_transfer(
    observations: Iterable[Mapping[str, Any]],
    *,
    player_code: int,
    new_club_id: int,
    observed_at: datetime,
) -> list[dict[str, Any]]:
    """Mark prior club-scoped role/fixture observations superseded while retaining injury continuity."""
    obs_dt = ensure_utc(observed_at).isoformat()
    result: list[dict[str, Any]] = []
    for raw in observations:
        row = dict(raw)
        if (
            int(row.get("player_code", -1)) == int(player_code)
            and int(row.get("club_id", -1)) != int(new_club_id)
            and row.get("claim_type") in _CLUB_SCOPED_CLAIMS
            and row.get("status") == "active"
        ):
            row["status"] = "superseded"
            row["supersede_reason"] = "club_transfer"
            row["superseded_at"] = obs_dt
        result.append(row)
    return result


def merge_observations(
    observations: Iterable[Mapping[str, Any]],
    *,
    now_utc: datetime,
) -> MergedObservations:
    """Deterministically deduplicate, expire, apply supersession/withdrawal chains, and flag conflicts."""
    now = ensure_utc(now_utc)
    by_id: dict[str, dict[str, Any]] = {}
    for raw in observations:
        obs_id = str(raw["observation_id"])
        row_copy = dict(raw)
        if obs_id in by_id:
            if canonical_json_bytes(by_id[obs_id]) != canonical_json_bytes(row_copy):
                raise ValueError(f"Conflicting duplicate payloads for immutable observation_id {obs_id!r}")
            continue
        by_id[obs_id] = row_copy

    expiry: dict[str, datetime] = {}
    superseded_ids: set[str] = set()
    for obs_id, row in by_id.items():
        try:
            expiry[obs_id] = ensure_utc(str(row["expires_at"]))
        except (KeyError, ValueError):
            continue
        target = row.get("supersedes_id")
        if target:
            superseded_ids.add(str(target))

    audit: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    for obs_id in sorted(by_id):
        row = dict(by_id[obs_id])
        row["conflict"] = False
        if obs_id not in expiry:
            row["effective_status"] = "invalid_expiry"
        elif obs_id in superseded_ids and row.get("status") == "active":
            row["effective_status"] = "superseded"
        elif row.get("status") == "withdrawn":
            row["effective_status"] = "withdrawn"
        elif row.get("status") == "superseded":
            row["effective_status"] = "superseded"
        elif expiry[obs_id] <= now:
            row["effective_status"] = "expired"
        else:
            row["effective_status"] = "active"
            candidates.append(row)
        audit.append(row)

    grouped: dict[tuple[int, str, str], list[dict[str, Any]]] = {}
    for row in candidates:
        scope_key = json.dumps(row.get("fixture_scope", {}), sort_keys=True, separators=(",", ":"))
        key = (int(row["player_code"]), scope_key, str(row["claim_type"]))
        grouped.setdefault(key, []).append(row)

    conflict_count = 0
    for group in grouped.values():
        distinct_values = {json.dumps(item.get("value"), sort_keys=True) for item in group}
        if len(group) > 1 and len(distinct_values) > 1:
            conflict_count += 1
            for item in group:
                item["conflict"] = True

    digest_payload = [
        {
            "observation_id": row["observation_id"],
            "sha256": hashlib.sha256(canonical_json_bytes(row)).hexdigest(),
        }
        for row in sorted(candidates, key=lambda item: str(item["observation_id"]))
    ]
    digest = hashlib.sha256(canonical_json_bytes(digest_payload)).hexdigest()
    return MergedObservations(
        active=sorted(candidates, key=lambda item: str(item["observation_id"])),
        audit=audit,
        conflict_count=conflict_count,
        active_observations_digest=digest,
    )


class PendingObservationOutbox:
    """Local outbox holding public observations whose push to live-football-data failed."""

    def __init__(self, outbox_dir: Path) -> None:
        self.outbox_dir = outbox_dir

    def enqueue(self, obs: Mapping[str, Any]) -> Path:
        validated = validate_public_observation(obs)
        obs_id = str(validated["observation_id"])
        path = _observation_path(self.outbox_dir, obs_id)
        atomic_write_json(path, validated)
        return path

    def load(self) -> list[dict[str, Any]]:
        if not self.outbox_dir.is_dir():
            return []
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(self.outbox_dir.glob("*.json"))]

    def clear(self, observation_id: str) -> None:
        target = _observation_path(self.outbox_dir, observation_id)
        if target.is_file():
            target.unlink()


def _copy_snapshot_to_cache(remote_root: Path, cache_root: Path, season: str, snapshot_id: str) -> None:
    src = remote_root / "official" / "snapshots" / snapshot_id
    season_root = cache_root / season
    dest = season_root / "official" / "snapshots" / snapshot_id
    if dest.is_dir():
        try:
            validate_snapshot_for_consumer(season_root, snapshot_id, expected_season=season)
            return
        except SnapshotValidationError:
            shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest)


def _find_latest_valid_local_snapshot(
    cache_root: Path,
    *,
    active_season: str,
) -> tuple[str | None, dict[str, Any] | None]:
    season_root = cache_root / active_season
    snap_dir = season_root / "official" / "snapshots"
    if not snap_dir.is_dir():
        return None, None
    for candidate in sorted((p.name for p in snap_dir.iterdir() if p.is_dir()), reverse=True):
        try:
            manifest = validate_snapshot_for_consumer(season_root, candidate, expected_season=active_season)
            return candidate, manifest
        except SnapshotValidationError:
            continue
    return None, None


def _load_observations_dir(root: Path, season: str) -> list[dict[str, Any]]:
    obs_dir = root / "observations" / season
    if not obs_dir.is_dir():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(obs_dir.glob("*.json"))]


def hydrate_device_inputs(
    remote_root: Path | None,
    local_cache_root: Path,
    *,
    active_season: str,
    now_utc: datetime,
    online: bool,
    pending_outbox: PendingObservationOutbox | None = None,
) -> HydrationResult:
    """Hydrate validated public inputs with Stop/Warn/Recover semantics and emit a HydrationDigest."""
    now = ensure_utc(now_utc)
    warnings: list[str] = []
    pending = pending_outbox.load() if pending_outbox is not None else []
    obs_rows = [obs for obs in pending if obs["fixture_scope"]["season"] == active_season]
    planner_prep_id: str | None = None

    manifest: dict[str, Any] | None = None
    snapshot_id: str | None = None
    hydration_status: Literal["fresh", "stale_offline", "local_fallback"] = "fresh"

    if remote_root is not None:
        pointer_path = remote_root / "official" / "latest_official.json"
        if pointer_path.is_file():
            pointer: dict[str, Any] = json.loads(pointer_path.read_text(encoding="utf-8"))
            if pointer.get("season") != active_season:
                raise ValueError(
                    f"Remote snapshot season mismatch: got {pointer.get('season')!r}, expected {active_season!r}"
                )
            candidate_ids = [str(pointer["snapshot_id"])]
            snap_dir = remote_root / "official" / "snapshots"
            if snap_dir.is_dir():
                for extra in sorted((p.name for p in snap_dir.iterdir() if p.is_dir()), reverse=True):
                    if extra not in candidate_ids:
                        candidate_ids.append(extra)
            for idx, cid in enumerate(candidate_ids):
                try:
                    loaded = validate_snapshot_for_consumer(remote_root, cid, expected_season=active_season)
                except (SnapshotSchemaError, SnapshotSeasonError):
                    raise
                except SnapshotValidationError as exc:
                    warnings.append(f"Rejected snapshot {cid}: {exc}")
                    continue
                _copy_snapshot_to_cache(remote_root, local_cache_root, active_season, cid)
                snapshot_id = cid
                manifest = loaded
                if idx > 0:
                    warnings.append(f"Recovered using prior retained snapshot {cid}")
                break
        obs_rows.extend(obs for obs in _load_observations_dir(remote_root, active_season)
                        if obs["fixture_scope"]["season"] == active_season)
        prep_pointer = remote_root / "planner_prep" / "latest_planner_prep.json"
        if prep_pointer.is_file():
            planner_prep_id = str(json.loads(prep_pointer.read_text(encoding="utf-8")).get("planner_prep_id") or "")

    merged = merge_observations(obs_rows, now_utc=now)
    last_good_id, last_good_manifest = _find_latest_valid_local_snapshot(local_cache_root, active_season=active_season)

    if manifest is not None and snapshot_id is not None:
        next_dl_raw = manifest.get("coverage", {}).get("next_deadline_utc")
        next_dl = ensure_utc(next_dl_raw) if next_dl_raw else None
        fresh = evaluate_freshness(
            {"validated_at": manifest["validated_at"], "last_verified_at": manifest["validated_at"]},
            consumer="planner",
            now_utc=now,
            next_deadline_utc=next_dl,
        )
        if not fresh.is_fresh or (next_dl is not None and now >= next_dl):
            if online:
                hydration_status = "local_fallback"
                warnings.append(f"Remote snapshot {snapshot_id} is stale; using local_fallback")
            else:
                hydration_status = "stale_offline"
                warnings.append(f"Offline with stale snapshot {snapshot_id}")
        return HydrationResult(
            digest=HydrationDigest(
                official_snapshot_id=snapshot_id,
                semantic_content_hash=str(manifest["semantic_content_hash"]),
                planner_prep_id=planner_prep_id or None,
                active_observations_digest=merged.active_observations_digest,
                conflict_count=merged.conflict_count,
                pending_local_count=len(pending),
                hydration_status=hydration_status,
                last_known_good_snapshot_id=last_good_id or snapshot_id,
            ),
            manifest=manifest,
            observations=merged,
            warnings=warnings,
        )

    if not online:
        if last_good_id is not None and last_good_manifest is not None:
            warnings.append(f"Offline: serving last known good snapshot {last_good_id}")
            return HydrationResult(
                digest=HydrationDigest(
                    official_snapshot_id=last_good_id,
                    semantic_content_hash=str(last_good_manifest["semantic_content_hash"]),
                    planner_prep_id=None,
                    active_observations_digest=merged.active_observations_digest,
                    conflict_count=merged.conflict_count,
                    pending_local_count=len(pending),
                    hydration_status="stale_offline",
                    last_known_good_snapshot_id=last_good_id,
                ),
                manifest=last_good_manifest,
                observations=merged,
                warnings=warnings,
            )
        raise RuntimeError(f"Offline with no valid cached snapshot for season {active_season}")

    return HydrationResult(
        digest=HydrationDigest(
            official_snapshot_id=None,
            semantic_content_hash=None,
            planner_prep_id=planner_prep_id or None,
            active_observations_digest=merged.active_observations_digest,
            conflict_count=merged.conflict_count,
            pending_local_count=len(pending),
            hydration_status="local_fallback",
            last_known_good_snapshot_id=last_good_id,
        ),
        manifest=None,
        observations=merged,
        warnings=[*warnings, "No valid remote snapshot; using local_fallback"],
    )
