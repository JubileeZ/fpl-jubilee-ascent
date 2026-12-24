"""Availability Evidence Receipt schema validation, admissibility, resolution, and replay (ADR 0082)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence, cast
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import pandas as pd

LONDON_TZ = ZoneInfo("Europe/London")
DEFAULT_SOURCE_REGISTRY_PATH = Path("config/planner_source_registry.json")
RESOLVER_VERSION = "1.0.0"

_DIGEST_RE = re.compile(r"^[a-f0-9]{64}$")
_SEASON_RE = re.compile(r"^[0-9]{4}-[0-9]{2}$")
_UTC_TS_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](?:\.[0-9]{1,6})?Z$")

VALID_SEARCH_STATES = frozenset({"complete", "incomplete", "failed"})
VALID_OUTCOMES = frozenset({"resolved", "no_change", "unresolved"})
VALID_ADDED_FOR = frozenset({"initial", "solution_player", "required_counterpart"})
VALID_WINDOW_KINDS = frozenset({"exact", "estimate", "interval", "event", "unknown"})
VALID_CLAIMS = frozenset({
    "fixture_ruled_out",
    "absence_expected",
    "return_timeline",
    "training_individual",
    "training_group",
    "training_full",
    "training_unspecified",
    "not_ready",
    "available_for_selection",
    "workload_restricted",
    "fully_fit",
    "assessment_pending",
    "chance_25",
    "chance_50",
    "chance_75",
    "start_ready",
    "start_confirmed",
    "start_expected",
    "rotation_risk",
    "bench_confirmed",
    "role_lost",
    "suspended",
    "ineligible",
    "restriction_lifted",
    "ambiguous",
    "availability_possible",
})
VALID_CERTAINTIES = frozenset({"confirmed", "expected", "possible"})
VALID_SCOPES = frozenset({"named", "next", "continuing"})
VALID_DIMENSIONS = frozenset({"availability", "selection", "both"})
VALID_REJECTION_REASONS = frozenset({
    "invalid_source",
    "invalid_time",
    "invalid_identity",
    "invalid_claim",
    "invalid_scope",
    "invalid_format",
})
VALID_REJECTION_DIMENSIONS = frozenset({"availability", "selection", "both", "unbound"})
VALID_AVAILABILITY_STATES = frozenset({
    "unchanged",
    "ruled_out_until",
    "ruled_out_unknown",
    "absence_expected",
    "training_not_ready",
    "comeback_managed",
    "comeback_ready",
    "minor_doubt_25",
    "minor_doubt_50",
    "minor_doubt_75",
    "doubt_unspecified",
    "available",
    "unresolved",
})
VALID_SELECTION_STATES = frozenset({
    "starter_confirmed",
    "starter_plausible",
    "rotation_risk",
    "bench_confirmed",
    "tactical_dropped",
    "unchanged",
    "unresolved",
})
VALID_REASON_CODES = frozenset({
    "no_signal",
    "direct_evidence",
    "training_only",
    "estimated_return",
    "boundary_reached",
    "role_history",
    "corroborated",
    "injury_cover",
    "expired",
    "conflict",
    "ambiguous",
    "insufficient",
    "search_failed",
    "superseded",
    "lower_tier",
    "duplicate_origin",
    "protected_dnp",
    "clearance",
    "blank",
    "no_admissible_evidence",
    "incomplete_search",
    "later_setback",
    "selection_conflict",
    "continuing_restriction",
    "fixture_priority",
    "tactical_rest",
})
VALID_ABSENCE_REASONS = frozenset({
    "injury",
    "illness",
    "suspension",
    "ineligible",
    "tactical_rest",
    "personal",
    "other",
    "unknown",
})
VALID_HARD_DNP_EXCEPTIONS = frozenset({"injury_clearance", "authority_clearance"})

_TOP_LEVEL_KEYS = frozenset({
    "schema_version",
    "season",
    "target_gw",
    "horizon",
    "evaluated_at",
    "deadline_at",
    "source_policy_version",
    "resolver_version",
    "snapshots",
    "revision",
    "parent_digest",
    "reviewed_player_ids",
    "reviews",
    "observations",
    "rejections",
    "resolutions",
    "input_digest",
    "evidence_digest",
    "resolution_digest",
})
_SNAPSHOT_KEYS = frozenset({"fixtures", "availability", "review_list", "source_policy", "role_history"})
_REVIEW_KEYS = frozenset({"player_id", "search", "outcome", "reason_codes", "added_for"})
_WINDOW_KEYS = frozenset({"kind", "earliest", "latest", "event_id"})
_OBSERVATION_KEYS = frozenset({
    "id",
    "player_id",
    "source_id",
    "source_url",
    "origin_id",
    "published_at",
    "stated_at",
    "fixture_ids",
    "claim",
    "certainty",
    "return_window",
    "excerpt",
    "absence_reason",
    "scope",
    "dimension",
})
_REJECTION_KEYS = frozenset({"id", "player_id", "raw_digest", "reason", "dimension", "fixture_ids"})
_RESOLUTION_KEYS = frozenset({
    "player_id",
    "gameweek_id",
    "fixture_id",
    "availability",
    "selection",
    "outcome",
    "return_window",
    "supporting_ids",
    "rejected_ids",
    "reason_codes",
    "hard_dnp_exception",
    "absence_reason",
})


class EvidenceValidationError(ValueError):
    """Raised when an Availability Evidence Receipt or source registry fails validation."""


@dataclass(frozen=True)
class SourceEntry:
    """Single approved source entry from the versioned planner source registry."""

    source_id: str
    tier: int
    kind: str
    publisher: str
    author: str | None
    allowed_hosts: tuple[str, ...]
    club_scope: str | tuple[str, ...]
    competition_scope: tuple[str, ...]
    valid_from: date
    valid_to: date | None


@dataclass(frozen=True)
class SourceRegistry:
    """Versioned allowlist of admissible news sources."""

    source_policy_version: str
    sources: Mapping[str, SourceEntry]
    digest: str


def _no_duplicate_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in pairs:
        if key in out:
            raise EvidenceValidationError(f"Duplicate JSON key: {key!r}")
        out[key] = val
    return out


def load_receipt_json(source: Path | str) -> Any:
    """Parse JSON string or file path strictly, rejecting duplicate keys."""
    if isinstance(source, Path):
        text = source.read_text(encoding="utf-8")
    else:
        stripped = source.lstrip()
        if not stripped.startswith(("{", "[")) and Path(source).exists():
            text = Path(source).read_text(encoding="utf-8")
        else:
            text = source
    try:
        return json.loads(text, object_pairs_hook=_no_duplicate_pairs_hook)
    except EvidenceValidationError:
        raise
    except json.JSONDecodeError as exc:
        raise EvidenceValidationError(f"Malformed JSON: {exc}") from exc


def parse_utc_timestamp(value: Any, *, field_name: str = "timestamp") -> datetime:
    """Parse strict UTC ISO-8601 timestamp (`...Z`) and validate calendar date/time."""
    if not isinstance(value, str) or not _UTC_TS_RE.match(value):
        raise EvidenceValidationError(f"Invalid UTC timestamp for {field_name}: {value!r}")
    try:
        dt = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise EvidenceValidationError(f"Invalid calendar timestamp for {field_name}: {value!r}") from exc
    return dt.astimezone(UTC)


def normalize_utc_timestamp(value: str) -> str:
    """Normalize valid UTC timestamp to canonical `YYYY-MM-DDTHH:MM:SS(.ffffff)?Z` string."""
    dt = parse_utc_timestamp(value)
    if dt.microsecond:
        return dt.strftime("%Y-%m-%dT%H:%M:%S.%f").rstrip("0") + "Z"
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_calendar_date(value: Any, *, field_name: str = "date") -> date:
    """Parse strict `YYYY-MM-DD` calendar date."""
    if not isinstance(value, str) or not re.match(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", value):
        raise EvidenceValidationError(f"Invalid calendar date for {field_name}: {value!r}")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise EvidenceValidationError(f"Invalid calendar date for {field_name}: {value!r}") from exc


def validate_https_url(value: Any, *, field_name: str = "source_url") -> str:
    """Verify HTTPS URL with non-empty host and no whitespace, returning lowercased hostname."""
    if not isinstance(value, str) or any(ch.isspace() for ch in value):
        raise EvidenceValidationError(f"Invalid https URL for {field_name}: {value!r}")
    parts = urlsplit(value)
    if parts.scheme.lower() != "https" or not parts.hostname:
        raise EvidenceValidationError(f"Invalid https URL for {field_name}: {value!r}")
    return parts.hostname.lower()


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize object to canonical compact UTF-8 JSON with sorted keys."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_canonical(obj: Any) -> str:
    """Compute SHA-256 hex digest over canonical JSON bytes."""
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def _sort_set(items: list[Any]) -> list[Any]:
    return sorted(items, key=lambda x: canonical_json_bytes(x))


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _check_exact_keys(obj: Any, required: frozenset[str], ctx: str) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise EvidenceValidationError(f"{ctx} must be an object")
    keys = set(obj.keys())
    missing = sorted(required - keys)
    extra = sorted(keys - required)
    if missing:
        raise EvidenceValidationError(f"{ctx} missing required fields: {missing}")
    if extra:
        raise EvidenceValidationError(f"{ctx} has unexpected fields: {extra}")
    return obj


def _check_nonempty_str(val: Any, ctx: str) -> str:
    if not isinstance(val, str) or len(val) < 1:
        raise EvidenceValidationError(f"{ctx} must be a non-empty string")
    return val


def _check_digest(val: Any, ctx: str) -> str:
    if not isinstance(val, str) or not _DIGEST_RE.match(val):
        raise EvidenceValidationError(f"{ctx} must be a 64-char hex digest")
    return val


def _check_unique_list(val: Any, ctx: str, *, min_items: int = 0) -> list[Any]:
    if not isinstance(val, list):
        raise EvidenceValidationError(f"{ctx} must be an array")
    if len(val) < min_items:
        raise EvidenceValidationError(f"{ctx} requires at least {min_items} items")
    seen: set[bytes] = set()
    for item in val:
        raw = canonical_json_bytes(item)
        if raw in seen:
            raise EvidenceValidationError(f"{ctx} contains duplicate items")
        seen.add(raw)
    return val


def _validate_window(win: Any, ctx: str) -> dict[str, Any]:
    obj = _check_exact_keys(win, _WINDOW_KEYS, ctx)
    kind = obj["kind"]
    if kind not in VALID_WINDOW_KINDS:
        raise EvidenceValidationError(f"{ctx}.kind invalid: {kind!r}")
    earliest, latest, event_id = obj["earliest"], obj["latest"], obj["event_id"]
    if kind in {"exact", "estimate", "interval"}:
        if event_id is not None:
            raise EvidenceValidationError(f"{ctx}.event_id must be null for kind={kind}")
        d_early = parse_calendar_date(earliest, field_name=f"{ctx}.earliest")
        d_late = parse_calendar_date(latest, field_name=f"{ctx}.latest")
        if kind in {"exact", "estimate"} and d_early != d_late:
            raise EvidenceValidationError(f"{ctx} exact/estimate requires earliest == latest")
        if kind == "interval" and d_early > d_late:
            raise EvidenceValidationError(f"{ctx} interval requires earliest <= latest")
    elif kind == "event":
        _check_nonempty_str(event_id, f"{ctx}.event_id")
        if earliest is not None or latest is not None:
            raise EvidenceValidationError(f"{ctx} event window must have null dates")
    else:
        if earliest is not None or latest is not None or event_id is not None:
            raise EvidenceValidationError(f"{ctx} unknown window must have all null endpoints")
    return obj


def _validate_observation(obs: Any, ctx: str) -> None:
    obj = _check_exact_keys(obs, _OBSERVATION_KEYS, ctx)
    _check_nonempty_str(obj["id"], f"{ctx}.id")
    if not _is_int(obj["player_id"]) or obj["player_id"] < 1:
        raise EvidenceValidationError(f"{ctx}.player_id must be positive integer")
    _check_nonempty_str(obj["source_id"], f"{ctx}.source_id")
    validate_https_url(obj["source_url"], field_name=f"{ctx}.source_url")
    _check_nonempty_str(obj["origin_id"], f"{ctx}.origin_id")
    parse_utc_timestamp(obj["published_at"], field_name=f"{ctx}.published_at")
    if obj["stated_at"] is not None:
        parse_utc_timestamp(obj["stated_at"], field_name=f"{ctx}.stated_at")
    fids = _check_unique_list(obj["fixture_ids"], f"{ctx}.fixture_ids")
    for fid in fids:
        if not _is_int(fid) or fid < 1:
            raise EvidenceValidationError(f"{ctx}.fixture_ids must contain positive integers")
    claim = obj["claim"]
    if claim not in VALID_CLAIMS:
        raise EvidenceValidationError(f"{ctx}.claim invalid: {claim!r}")
    certainty = obj["certainty"]
    if certainty not in VALID_CERTAINTIES:
        raise EvidenceValidationError(f"{ctx}.certainty invalid: {certainty!r}")
    if obj["return_window"] is not None:
        _validate_window(obj["return_window"], f"{ctx}.return_window")
    _check_nonempty_str(obj["excerpt"], f"{ctx}.excerpt")
    abs_reason = obj["absence_reason"]
    if abs_reason is not None and abs_reason not in VALID_ABSENCE_REASONS:
        raise EvidenceValidationError(f"{ctx}.absence_reason invalid: {abs_reason!r}")
    scope = obj["scope"]
    if scope not in VALID_SCOPES:
        raise EvidenceValidationError(f"{ctx}.scope invalid: {scope!r}")
    if obj["dimension"] not in VALID_DIMENSIONS:
        raise EvidenceValidationError(f"{ctx}.dimension invalid: {obj['dimension']!r}")

    if claim in {"start_confirmed", "bench_confirmed", "fixture_ruled_out"}:
        if certainty != "confirmed" or len(fids) < 1:
            raise EvidenceValidationError(
                f"{ctx} claim={claim} requires certainty='confirmed' and >= 1 fixture_ids"
            )
    if claim == "return_timeline" and not isinstance(obj["return_window"], dict):
        raise EvidenceValidationError(f"{ctx} claim='return_timeline' requires return_window object")
    if scope == "continuing" and len(fids) != 0:
        raise EvidenceValidationError(f"{ctx} scope='continuing' requires empty fixture_ids")
    if scope == "next" and len(fids) != 1:
        raise EvidenceValidationError(f"{ctx} scope='next' requires exactly 1 fixture_id")
    if scope == "named" and len(fids) < 1:
        raise EvidenceValidationError(f"{ctx} scope='named' requires >= 1 fixture_ids")
    if claim in {"fixture_ruled_out", "not_ready", "absence_expected"} and not isinstance(abs_reason, str):
        raise EvidenceValidationError(f"{ctx} claim={claim} requires non-null absence_reason")
    if claim == "suspended" and abs_reason != "suspension":
        raise EvidenceValidationError(f"{ctx} claim='suspended' requires absence_reason='suspension'")
    if claim == "ineligible" and abs_reason != "ineligible":
        raise EvidenceValidationError(f"{ctx} claim='ineligible' requires absence_reason='ineligible'")


def _validate_rejection(rej: Any, ctx: str) -> None:
    obj = _check_exact_keys(rej, _REJECTION_KEYS, ctx)
    _check_nonempty_str(obj["id"], f"{ctx}.id")
    pid = obj["player_id"]
    if pid is not None and (not _is_int(pid) or pid < 1):
        raise EvidenceValidationError(f"{ctx}.player_id must be null or positive integer")
    _check_digest(obj["raw_digest"], f"{ctx}.raw_digest")
    if obj["reason"] not in VALID_REJECTION_REASONS:
        raise EvidenceValidationError(f"{ctx}.reason invalid: {obj['reason']!r}")
    if obj["dimension"] not in VALID_REJECTION_DIMENSIONS:
        raise EvidenceValidationError(f"{ctx}.dimension invalid: {obj['dimension']!r}")
    fids = _check_unique_list(obj["fixture_ids"], f"{ctx}.fixture_ids")
    for fid in fids:
        if not _is_int(fid) or fid < 1:
            raise EvidenceValidationError(f"{ctx}.fixture_ids must contain positive integers")


def _validate_resolution(res: Any, ctx: str) -> None:
    obj = _check_exact_keys(res, _RESOLUTION_KEYS, ctx)
    if not _is_int(obj["player_id"]) or obj["player_id"] < 1:
        raise EvidenceValidationError(f"{ctx}.player_id must be positive integer")
    if not _is_int(obj["gameweek_id"]) or not (1 <= obj["gameweek_id"] <= 38):
        raise EvidenceValidationError(f"{ctx}.gameweek_id must be in 1..38")
    if not _is_int(obj["fixture_id"]) or obj["fixture_id"] < 1:
        raise EvidenceValidationError(f"{ctx}.fixture_id must be positive integer")
    if obj["availability"] not in VALID_AVAILABILITY_STATES:
        raise EvidenceValidationError(f"{ctx}.availability invalid: {obj['availability']!r}")
    if obj["selection"] not in VALID_SELECTION_STATES:
        raise EvidenceValidationError(f"{ctx}.selection invalid: {obj['selection']!r}")
    if obj["outcome"] not in VALID_OUTCOMES:
        raise EvidenceValidationError(f"{ctx}.outcome invalid: {obj['outcome']!r}")
    if obj["return_window"] is not None:
        _validate_window(obj["return_window"], f"{ctx}.return_window")
    sup = _check_unique_list(obj["supporting_ids"], f"{ctx}.supporting_ids")
    for sid in sup:
        _check_nonempty_str(sid, f"{ctx}.supporting_ids[]")
    rej = _check_unique_list(obj["rejected_ids"], f"{ctx}.rejected_ids")
    for rid in rej:
        _check_nonempty_str(rid, f"{ctx}.rejected_ids[]")
    rcodes = _check_unique_list(obj["reason_codes"], f"{ctx}.reason_codes", min_items=1)
    for rc in rcodes:
        if rc not in VALID_REASON_CODES:
            raise EvidenceValidationError(f"{ctx}.reason_codes invalid: {rc!r}")
    exc = _check_unique_list(obj["hard_dnp_exception"], f"{ctx}.hard_dnp_exception")
    for ex in exc:
        if ex not in VALID_HARD_DNP_EXCEPTIONS:
            raise EvidenceValidationError(f"{ctx}.hard_dnp_exception invalid: {ex!r}")
    abs_list = _check_unique_list(obj["absence_reason"], f"{ctx}.absence_reason")
    for ar in abs_list:
        if ar not in VALID_ABSENCE_REASONS:
            raise EvidenceValidationError(f"{ctx}.absence_reason invalid: {ar!r}")

    if len(exc) >= 1 and len(sup) < 1:
        raise EvidenceValidationError(f"{ctx} hard_dnp_exception requires >= 1 supporting_ids")
    if obj["outcome"] == "no_change" and (obj["availability"] != "unchanged" or obj["selection"] != "unchanged"):
        raise EvidenceValidationError(f"{ctx} outcome='no_change' requires availability='unchanged' and selection='unchanged'")


def validate_receipt_schema(receipt: Any) -> None:
    """Validate receipt dict against JSON Schema 2020-12 and explicit calendar/URL rules."""
    obj = _check_exact_keys(receipt, _TOP_LEVEL_KEYS, "receipt")
    if obj["schema_version"] != "1.0":
        raise EvidenceValidationError(f"Unsupported schema_version: {obj['schema_version']!r}")
    if not isinstance(obj["season"], str) or not _SEASON_RE.match(obj["season"]):
        raise EvidenceValidationError(f"Invalid season format: {obj['season']!r}")
    if not _is_int(obj["target_gw"]) or not (1 <= obj["target_gw"] <= 38):
        raise EvidenceValidationError(f"Invalid target_gw: {obj['target_gw']!r}")
    if not _is_int(obj["horizon"]) or not (1 <= obj["horizon"] <= 38):
        raise EvidenceValidationError(f"Invalid horizon: {obj['horizon']!r}")
    parse_utc_timestamp(obj["evaluated_at"], field_name="evaluated_at")
    parse_utc_timestamp(obj["deadline_at"], field_name="deadline_at")
    _check_nonempty_str(obj["source_policy_version"], "source_policy_version")
    _check_nonempty_str(obj["resolver_version"], "resolver_version")

    snaps = _check_exact_keys(obj["snapshots"], _SNAPSHOT_KEYS, "snapshots")
    for s_key in _SNAPSHOT_KEYS:
        _check_digest(snaps[s_key], f"snapshots.{s_key}")

    rev = obj["revision"]
    if not _is_int(rev) or rev not in {0, 1}:
        raise EvidenceValidationError(f"Invalid revision: {rev!r}")
    if rev == 0 and obj["parent_digest"] is not None:
        raise EvidenceValidationError("revision=0 requires parent_digest=null")
    if rev == 1:
        if obj["parent_digest"] is None:
            raise EvidenceValidationError("revision=1 requires non-null parent_digest")
        _check_digest(obj["parent_digest"], "parent_digest")

    rev_pids = _check_unique_list(obj["reviewed_player_ids"], "reviewed_player_ids", min_items=1)
    for pid in rev_pids:
        if not _is_int(pid) or pid < 1:
            raise EvidenceValidationError("reviewed_player_ids must contain positive integers")

    reviews = _check_unique_list(obj["reviews"], "reviews", min_items=1)
    for idx, item in enumerate(reviews):
        r_obj = _check_exact_keys(item, _REVIEW_KEYS, f"reviews[{idx}]")
        if not _is_int(r_obj["player_id"]) or r_obj["player_id"] < 1:
            raise EvidenceValidationError(f"reviews[{idx}].player_id must be positive integer")
        if r_obj["search"] not in VALID_SEARCH_STATES:
            raise EvidenceValidationError(f"reviews[{idx}].search invalid: {r_obj['search']!r}")
        if r_obj["outcome"] not in VALID_OUTCOMES:
            raise EvidenceValidationError(f"reviews[{idx}].outcome invalid: {r_obj['outcome']!r}")
        rcodes = _check_unique_list(r_obj["reason_codes"], f"reviews[{idx}].reason_codes", min_items=1)
        for rc in rcodes:
            if rc not in VALID_REASON_CODES:
                raise EvidenceValidationError(f"reviews[{idx}].reason_codes invalid: {rc!r}")
        if r_obj["added_for"] not in VALID_ADDED_FOR:
            raise EvidenceValidationError(f"reviews[{idx}].added_for invalid: {r_obj['added_for']!r}")

    observations = _check_unique_list(obj["observations"], "observations")
    for idx, item in enumerate(observations):
        _validate_observation(item, f"observations[{idx}]")

    rejections = _check_unique_list(obj["rejections"], "rejections")
    for idx, item in enumerate(rejections):
        _validate_rejection(item, f"rejections[{idx}]")

    resolutions = _check_unique_list(obj["resolutions"], "resolutions")
    for idx, item in enumerate(resolutions):
        _validate_resolution(item, f"resolutions[{idx}]")

    _check_digest(obj["input_digest"], "input_digest")
    _check_digest(obj["evidence_digest"], "evidence_digest")
    _check_digest(obj["resolution_digest"], "resolution_digest")


def load_source_registry(path: Path | str | None = None) -> SourceRegistry:
    """Load and validate the versioned planner source allowlist."""
    reg_path = Path(path) if path is not None else DEFAULT_SOURCE_REGISTRY_PATH
    data = load_receipt_json(reg_path)
    if not isinstance(data, dict) or set(data.keys()) != {"source_policy_version", "sources"}:
        raise EvidenceValidationError(f"Invalid source registry envelope in {reg_path}")
    version = _check_nonempty_str(data["source_policy_version"], "source_policy_version")
    raw_sources = data["sources"]
    if not isinstance(raw_sources, list) or not raw_sources:
        raise EvidenceValidationError("source registry 'sources' must be a non-empty array")

    entries: dict[str, SourceEntry] = {}
    for item in raw_sources:
        if not isinstance(item, dict):
            raise EvidenceValidationError("source entry must be an object")
        sid = _check_nonempty_str(item.get("source_id"), "source_id")
        if sid in entries:
            raise EvidenceValidationError(f"Duplicate source_id in registry: {sid!r}")
        tier = item.get("tier")
        if not _is_int(tier) or tier not in {1, 2, 3}:
            raise EvidenceValidationError(f"Invalid tier for {sid!r}: {tier!r}")
        kind = _check_nonempty_str(item.get("kind"), f"{sid}.kind")
        if kind not in {"official_lineup", "official_club", "official_authority", "beat_reporter", "injury_aggregator"}:
            raise EvidenceValidationError(f"Invalid kind for {sid!r}: {kind!r}")
        publisher = _check_nonempty_str(item.get("publisher"), f"{sid}.publisher")
        author = item.get("author")
        if author is not None and not isinstance(author, str):
            raise EvidenceValidationError(f"Invalid author for {sid!r}")
        hosts_raw = item.get("allowed_hosts")
        if not isinstance(hosts_raw, list) or not hosts_raw:
            raise EvidenceValidationError(f"Invalid allowed_hosts for {sid!r}")
        hosts = tuple(str(h).strip().lower() for h in hosts_raw)
        c_scope_raw = item.get("club_scope")
        if c_scope_raw == "all":
            c_scope: str | tuple[str, ...] = "all"
        elif isinstance(c_scope_raw, list) and c_scope_raw:
            c_scope = tuple(str(c).upper() for c in c_scope_raw)
        else:
            raise EvidenceValidationError(f"Invalid club_scope for {sid!r}")
        comp_raw = item.get("competition_scope")
        if not isinstance(comp_raw, list) or not comp_raw:
            raise EvidenceValidationError(f"Invalid competition_scope for {sid!r}")
        comp_scope = tuple(str(c).upper() for c in comp_raw)
        v_from = parse_calendar_date(item.get("valid_from"), field_name=f"{sid}.valid_from")
        v_to = parse_calendar_date(item["valid_to"], field_name=f"{sid}.valid_to") if item.get("valid_to") is not None else None
        if v_to is not None and v_from > v_to:
            raise EvidenceValidationError(f"valid_from > valid_to for {sid!r}")
        entries[sid] = SourceEntry(
            source_id=sid,
            tier=int(tier),
            kind=kind,
            publisher=publisher,
            author=author,
            allowed_hosts=hosts,
            club_scope=c_scope,
            competition_scope=comp_scope,
            valid_from=v_from,
            valid_to=v_to,
        )
    digest = sha256_canonical(data)
    return SourceRegistry(source_policy_version=version, sources=entries, digest=digest)


def compute_input_digest(receipt: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 over run context, frozen snapshots, and versions."""
    payload = {
        "schema_version": receipt["schema_version"],
        "season": receipt["season"],
        "target_gw": int(receipt["target_gw"]),
        "horizon": int(receipt["horizon"]),
        "evaluated_at": normalize_utc_timestamp(str(receipt["evaluated_at"])),
        "deadline_at": normalize_utc_timestamp(str(receipt["deadline_at"])),
        "source_policy_version": receipt["source_policy_version"],
        "resolver_version": receipt["resolver_version"],
        "snapshots": {
            key: receipt["snapshots"][key]
            for key in sorted(_SNAPSHOT_KEYS)
        },
    }
    return sha256_canonical(payload)


def compute_evidence_digest(receipt: Mapping[str, Any], *, registry: SourceRegistry | None = None) -> str:
    """Compute canonical SHA-256 over Player search coverage, normalized observations, and semantic rejections."""
    reg = registry or load_source_registry()
    coverage = _sort_set([
        {
            "player_id": int(r["player_id"]),
            "search": r["search"],
            "added_for": r["added_for"],
        }
        for r in receipt["reviews"]
    ])
    norm_obs = _sort_set([
        {
            "player_id": int(o["player_id"]),
            "source_id": o["source_id"],
            "source_kind": reg.sources[o["source_id"]].kind if o["source_id"] in reg.sources else "unknown",
            "tier": reg.sources[o["source_id"]].tier if o["source_id"] in reg.sources else 0,
            "origin_id": o["origin_id"],
            "published_at": normalize_utc_timestamp(str(o["published_at"])),
            "stated_at": normalize_utc_timestamp(str(o["stated_at"])) if o["stated_at"] is not None else None,
            "fixture_ids": sorted(int(fid) for fid in o["fixture_ids"]),
            "claim": o["claim"],
            "certainty": o["certainty"],
            "return_window": o["return_window"],
            "absence_reason": o["absence_reason"],
            "scope": o["scope"],
            "dimension": o["dimension"],
        }
        for o in receipt["observations"]
    ])
    norm_rej = _sort_set([
        {
            "player_id": int(r["player_id"]) if r["player_id"] is not None else None,
            "dimension": r["dimension"],
            "fixture_ids": sorted(int(fid) for fid in r["fixture_ids"]),
            "reason": r["reason"],
        }
        for r in receipt["rejections"]
    ])
    return sha256_canonical({
        "coverage": coverage,
        "observations": norm_obs,
        "rejections": norm_rej,
    })


def compute_resolution_digest(receipt: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 over fixture resolutions and Player review outcomes."""
    fixture_outcomes = sorted(
        [
            {
                "player_id": int(res["player_id"]),
                "gameweek_id": int(res["gameweek_id"]),
                "fixture_id": int(res["fixture_id"]),
                "availability": res["availability"],
                "selection": res["selection"],
                "outcome": res["outcome"],
                "return_window": res["return_window"],
                "hard_dnp_exception": sorted(res["hard_dnp_exception"]),
                "absence_reason": sorted(res["absence_reason"]),
            }
            for res in receipt["resolutions"]
        ],
        key=lambda x: (x["player_id"], x["gameweek_id"], x["fixture_id"]),
    )
    player_outcomes = sorted(
        [
            {
                "player_id": int(r["player_id"]),
                "outcome": r["outcome"],
            }
            for r in receipt["reviews"]
        ],
        key=lambda x: x["player_id"],
    )
    return sha256_canonical({
        "resolutions": fixture_outcomes,
        "player_outcomes": player_outcomes,
    })


_AVAILABILITY_CLAIMS = frozenset({
    "fixture_ruled_out",
    "absence_expected",
    "return_timeline",
    "training_individual",
    "training_group",
    "training_full",
    "training_unspecified",
    "not_ready",
    "available_for_selection",
    "workload_restricted",
    "fully_fit",
    "assessment_pending",
    "chance_25",
    "chance_50",
    "chance_75",
    "suspended",
    "ineligible",
    "restriction_lifted",
    "ambiguous",
    "availability_possible",
})
_SELECTION_CLAIMS = frozenset({
    "start_ready",
    "start_confirmed",
    "start_expected",
    "rotation_risk",
    "bench_confirmed",
    "role_lost",
})
_SHORT_LIVED_72H_CLAIMS = frozenset({
    "training_individual",
    "training_group",
    "training_full",
    "training_unspecified",
    "chance_25",
    "chance_50",
    "chance_75",
    "assessment_pending",
    "availability_possible",
})
_CLEARANCE_CLAIMS = frozenset({"available_for_selection", "fully_fit", "start_confirmed"})
_SETBACK_CLAIMS = frozenset({
    "fixture_ruled_out",
    "not_ready",
    "absence_expected",
    "workload_restricted",
    "assessment_pending",
    "chance_25",
    "chance_50",
    "chance_75",
    "availability_possible",
})


def _effective_dt(obs: Mapping[str, Any]) -> datetime:
    return parse_utc_timestamp(obs["stated_at"] or obs["published_at"], field_name="effective_time")


def _is_fresh_72h(obs: Mapping[str, Any], eval_dt: datetime) -> bool:
    delta = (eval_dt - _effective_dt(obs)).total_seconds()
    return 0.0 <= delta <= 72.0 * 3600.0


def observation_source_error(source: SourceEntry, url: str, effective_at: datetime) -> str | None:
    """Check the source URL and its registry validity on the stated London date."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "invalid_format"
    if not url or any(ch.isspace() for ch in url) or not parts.hostname:
        return "invalid_format"
    if parts.scheme.lower() != "https" or parts.hostname.lower() not in source.allowed_hosts:
        return "invalid_source"
    london_date = effective_at.astimezone(LONDON_TZ).date()
    if london_date < source.valid_from or (source.valid_to is not None and london_date > source.valid_to):
        return "invalid_source"
    return None


def requires_recent_observation(claim: str) -> bool:
    return claim not in VALID_CLAIMS or claim in _SHORT_LIVED_72H_CLAIMS


def _extract_rejection_attribution(raw: Any, known_player_ids: set[int]) -> tuple[int | None, str, list[int]]:
    if not isinstance(raw, dict):
        return None, "unbound", []
    raw_pid = raw.get("player_id")
    pid = int(cast(int, raw_pid)) if _is_int(raw_pid) and int(cast(int, raw_pid)) in known_player_ids else None
    raw_dim = raw.get("dimension")
    dim = str(raw_dim) if pid is not None and raw_dim in VALID_DIMENSIONS else "unbound"
    raw_fids = raw.get("fixture_ids")
    fids: list[int] = []
    if pid is not None and isinstance(raw_fids, list):
        seen: set[int] = set()
        for item in raw_fids:
            if _is_int(item) and int(item) >= 1 and int(item) not in seen:
                seen.add(int(item))
                fids.append(int(item))
    return pid, dim, fids


def _derive_default_fpl_causes(status: str, chance: float, news: str) -> list[str]:
    low = news.lower()
    if status == "i":
        return ["injury"]
    if status == "s":
        return ["suspension"]
    if status == "u":
        return ["unknown"]
    if status == "n":
        return ["ineligible"] if ("parent club" in low or "loan" in low) else ["other"]
    if status == "d" and chance <= 0.0:
        return ["injury"]
    return []


def _normalize_availability_snapshot(
    players_df: pd.DataFrame,
    availability_snapshot: Mapping[int, Mapping[str, Any]] | None = None,
) -> dict[int, dict[str, Any]]:
    snap: dict[int, dict[str, Any]] = {}
    override = availability_snapshot or {}
    for row in players_df.to_dict("records"):
        pid = int(cast(Any, row["id"]))
        ov = override.get(pid, {})
        status = str(ov.get("status", row.get("status", "a")) or "a").lower()
        raw_ch = ov.get("chance", row.get("chance_of_playing_next_round", 100.0))
        chance = 100.0 if raw_ch is None or pd.isna(raw_ch) else float(cast(Any, raw_ch))
        news = str(ov.get("news", row.get("news", "")) or "")
        causes = (
            sorted({str(c) for c in ov["causes"]})
            if "causes" in ov
            else _derive_default_fpl_causes(status, chance, news)
        )
        snap[pid] = {
            "player_id": pid,
            "club_id": int(cast(Any, row["club_id"])),
            "position_id": int(cast(Any, row["position_id"])),
            "status": status,
            "chance": round(chance, 4),
            "causes": causes,
        }
    return snap


def compute_fixtures_snapshot_digest(fixtures_df: pd.DataFrame, target_gw: int, horizon: int) -> str:
    """Compute canonical SHA-256 of frozen in-horizon fixtures."""
    planning_gws = list(range(int(target_gw), int(target_gw) + max(1, int(horizon))))
    rows: list[dict[str, Any]] = []
    if not fixtures_df.empty:
        sub = cast(pd.DataFrame, fixtures_df[fixtures_df["gameweek_id"].isin(planning_gws)])
        for r in sub.to_dict(orient="records"):
            k_raw = r.get("kickoff_time")
            k_valid = k_raw is not None and bool(pd.notna(k_raw))
            k_str = normalize_utc_timestamp(str(k_raw)) if k_valid and str(k_raw).endswith("Z") else (str(k_raw) if k_valid else None)
            rows.append({
                "id": int(cast(Any, r["id"])),
                "gameweek_id": int(cast(Any, r["gameweek_id"])),
                "home_club_id": int(cast(Any, r["home_club_id"])),
                "away_club_id": int(cast(Any, r["away_club_id"])),
                "kickoff_time": k_str,
            })
    rows.sort(key=lambda x: (x["gameweek_id"], x["id"]))
    return sha256_canonical(rows)


def compute_availability_snapshot_digest(
    players_df: pd.DataFrame,
    availability_snapshot: Mapping[int, Mapping[str, Any]] | None = None,
) -> str:
    """Compute canonical SHA-256 of frozen player availability snapshot."""
    norm = _normalize_availability_snapshot(players_df, availability_snapshot)
    rows = [norm[pid] for pid in sorted(norm)]
    return sha256_canonical(rows)


def compute_review_list_snapshot_digest(review_list: Sequence[Mapping[str, Any]]) -> str:
    """Compute canonical SHA-256 of frozen bounded review list."""
    rows = sorted(
        [
            {
                "player_id": int(item["player_id"]),
                "added_for": str(item.get("added_for", "initial")),
                "trigger": item.get("trigger"),
            }
            for item in review_list
        ],
        key=lambda x: x["player_id"],
    )
    return sha256_canonical(rows)


def compute_role_history_snapshot_digest(role_history: Sequence[Mapping[str, Any]] | None) -> str:
    """Compute canonical SHA-256 of frozen GKP/role history snapshot."""
    if not role_history:
        return sha256_canonical([])
    rows = sorted(
        [
            {
                "player_id": int(item["player_id"]),
                "club_id": int(item["club_id"]),
                "position_id": int(item.get("position_id", 1)),
                "consecutive_starts_over_available_incumbent": int(item.get("consecutive_starts_over_available_incumbent", 0)),
                "starts_during_incumbent_absence": int(item.get("starts_during_incumbent_absence", 0)),
                "incumbent_id": int(item["incumbent_id"]) if item.get("incumbent_id") is not None else None,
                "incumbent_fit": item.get("incumbent_fit"),
            }
            for item in role_history
        ],
        key=lambda x: x["player_id"],
    )
    return sha256_canonical(rows)


def _club_short_name_map(players_df: pd.DataFrame, clubs_df: pd.DataFrame | None) -> dict[int, str]:
    out: dict[int, str] = {}
    if clubs_df is not None and not clubs_df.empty and {"id", "short_name"}.issubset(clubs_df.columns):
        for r in clubs_df.to_dict("records"):
            out[int(cast(Any, r["id"]))] = str(r["short_name"]).upper()
    if "club_short_name" in players_df.columns:
        for r in players_df.to_dict("records"):
            raw_sn = r.get("club_short_name")
            if raw_sn is not None and bool(pd.notna(raw_sn)):
                out[int(cast(Any, r["club_id"]))] = str(raw_sn).upper()
    return out


def _build_club_fixtures_index(
    fixtures_df: pd.DataFrame,
    target_gw: int,
    horizon: int,
) -> tuple[dict[int, dict[str, Any]], dict[int, list[dict[str, Any]]]]:
    planning_gws = list(range(int(target_gw), int(target_gw) + max(1, int(horizon))))
    by_id: dict[int, dict[str, Any]] = {}
    by_club: dict[int, list[dict[str, Any]]] = {}
    if fixtures_df.empty:
        return by_id, by_club
    sub = cast(pd.DataFrame, fixtures_df[fixtures_df["gameweek_id"].isin(planning_gws)])
    for r in sub.to_dict(orient="records"):
        fid = int(cast(Any, r["id"]))
        gw = int(cast(Any, r["gameweek_id"]))
        hc = int(cast(Any, r["home_club_id"]))
        ac = int(cast(Any, r["away_club_id"]))
        k_raw = r.get("kickoff_time")
        k_dt: datetime | None = None
        if k_raw is not None and pd.notna(k_raw):
            parsed = pd.to_datetime(k_raw, utc=True, errors="coerce")
            if pd.notna(parsed):
                k_dt = parsed.to_pydatetime().astimezone(UTC)
        rec = {
            "fixture_id": fid,
            "gameweek_id": gw,
            "home_club_id": hc,
            "away_club_id": ac,
            "kickoff_dt": k_dt,
        }
        by_id[fid] = rec
        by_club.setdefault(hc, []).append(rec)
        by_club.setdefault(ac, []).append(rec)
    for cid in by_club:
        by_club[cid].sort(key=lambda x: (x["gameweek_id"], x["kickoff_dt"] or datetime.max.replace(tzinfo=UTC), x["fixture_id"]))
    return by_id, by_club


def _check_claim_authority(claim: str, certainty: str, source: SourceEntry, absence_reason: str | None) -> str | None:
    """Validate Normalization table authority ceilings; return rejection reason or None."""
    tier = source.tier
    if claim in {"fixture_ruled_out", "not_ready", "start_confirmed", "bench_confirmed"}:
        if tier != 1 or certainty != "confirmed":
            return "invalid_claim"
    elif claim in {"suspended", "ineligible", "restriction_lifted"}:
        if tier != 1 or source.kind != "official_authority" or certainty != "confirmed":
            return "invalid_claim"
    elif claim in {"available_for_selection", "fully_fit", "start_ready", "workload_restricted"}:
        if tier not in {1, 2} or certainty != "confirmed":
            return "invalid_claim"
    elif claim in {"absence_expected", "start_expected"}:
        if tier not in {1, 2} or certainty != "expected":
            return "invalid_claim"
    elif claim == "rotation_risk":
        if tier not in {1, 2} or certainty not in {"possible", "expected"}:
            return "invalid_claim"
    elif claim == "role_lost":
        if tier not in {1, 2} or certainty != "confirmed":
            return "invalid_claim"
    elif claim in {
        "training_individual",
        "training_group",
        "training_full",
        "training_unspecified",
        "chance_25",
        "chance_50",
        "chance_75",
        "assessment_pending",
    }:
        if certainty != "confirmed":
            return "invalid_claim"
    elif claim in {"availability_possible", "ambiguous"}:
        if certainty != "possible":
            return "invalid_claim"
    elif claim == "return_timeline":
        if certainty not in VALID_CERTAINTIES:
            return "invalid_claim"

    if claim in {"fixture_ruled_out", "not_ready", "absence_expected"} and not isinstance(absence_reason, str):
        return "invalid_claim"
    if claim == "suspended" and absence_reason != "suspension":
        return "invalid_claim"
    if claim == "ineligible" and absence_reason != "ineligible":
        return "invalid_claim"
    return None


def _resolve_next_fixture_id(club_fixtures: list[dict[str, Any]], eff_dt: datetime) -> int | None:
    upcoming = [f for f in club_fixtures if f["kickoff_dt"] is not None and f["kickoff_dt"] > eff_dt]
    if not upcoming:
        return None
    upcoming.sort(key=lambda x: (x["kickoff_dt"], x["fixture_id"]))
    if len(upcoming) > 1 and upcoming[0]["kickoff_dt"] == upcoming[1]["kickoff_dt"]:
        return None
    return int(upcoming[0]["fixture_id"])


def admit_observations(
    raw_observations: list[Any],
    *,
    players_df: pd.DataFrame,
    fixtures_df: pd.DataFrame,
    clubs_df: pd.DataFrame | None = None,
    target_gw: int,
    horizon: int,
    evaluated_at: str,
    deadline_at: str,
    registry: SourceRegistry | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate and normalize raw submissions into accepted observations and classified rejections."""
    reg = registry or load_source_registry()
    eval_dt = parse_utc_timestamp(evaluated_at, field_name="evaluated_at")
    dead_dt = parse_utc_timestamp(deadline_at, field_name="deadline_at")
    if eval_dt >= dead_dt:
        raise EvidenceValidationError("evaluated_at must be strictly before deadline_at")

    player_club: dict[int, int] = {
        int(cast(Any, r["id"])): int(cast(Any, r["club_id"]))
        for r in players_df.to_dict("records")
    }
    known_pids = set(player_club.keys())
    club_short = _club_short_name_map(players_df, clubs_df)
    fixtures_by_id, fixtures_by_club = _build_club_fixtures_index(fixtures_df, target_gw, horizon)

    accepted: list[dict[str, Any]] = []
    rejections: list[dict[str, Any]] = []
    seen_obs_ids: set[str] = set()
    rej_counter = 0

    def _reject(raw: Any, reason: str, override_id: str | None = None) -> None:
        nonlocal rej_counter
        rej_counter += 1
        pid, dim, fids = _extract_rejection_attribution(raw, known_pids)
        rid = override_id or (
            str(raw["id"])
            if isinstance(raw, dict) and isinstance(raw.get("id"), str) and raw["id"]
            else f"rej_{rej_counter}"
        )
        rejections.append({
            "id": rid,
            "player_id": pid,
            "raw_digest": sha256_canonical(raw),
            "reason": reason,
            "dimension": dim,
            "fixture_ids": fids,
        })

    for raw in raw_observations:
        if not isinstance(raw, dict) or set(raw.keys()) != _OBSERVATION_KEYS:
            _reject(raw, "invalid_format")
            continue
        obs = dict(raw)
        if not isinstance(obs["id"], str) or not obs["id"] or obs["id"] in seen_obs_ids:
            _reject(raw, "invalid_format")
            continue
        if not isinstance(obs["source_id"], str) or not obs["source_id"]:
            _reject(raw, "invalid_format")
            continue
        if not isinstance(obs["origin_id"], str) or not obs["origin_id"] or not isinstance(obs["excerpt"], str) or not obs["excerpt"]:
            _reject(raw, "invalid_format")
            continue
        if not isinstance(obs["fixture_ids"], list) or any(not _is_int(f) or f < 1 for f in obs["fixture_ids"]):
            _reject(raw, "invalid_format")
            continue
        if len(set(obs["fixture_ids"])) != len(obs["fixture_ids"]):
            _reject(raw, "invalid_format")
            continue
        if obs["claim"] not in VALID_CLAIMS or obs["certainty"] not in VALID_CERTAINTIES:
            _reject(raw, "invalid_claim" if obs["claim"] not in VALID_CLAIMS else "invalid_format")
            continue
        if obs["scope"] not in VALID_SCOPES or obs["dimension"] not in VALID_DIMENSIONS:
            _reject(raw, "invalid_scope" if obs["scope"] not in VALID_SCOPES else "invalid_format")
            continue
        if obs["absence_reason"] is not None and obs["absence_reason"] not in VALID_ABSENCE_REASONS:
            _reject(raw, "invalid_claim")
            continue

        # Time validation
        try:
            pub_dt = parse_utc_timestamp(obs["published_at"], field_name="published_at")
            st_dt = parse_utc_timestamp(obs["stated_at"], field_name="stated_at") if obs["stated_at"] is not None else None
            if obs["return_window"] is not None:
                _validate_window(obs["return_window"], "return_window")
        except EvidenceValidationError:
            _reject(raw, "invalid_time")
            continue
        if pub_dt > eval_dt or (st_dt is not None and st_dt > pub_dt):
            _reject(raw, "invalid_time")
            continue
        eff_dt = st_dt or pub_dt

        # Identity validation
        pid_val = obs["player_id"]
        if not _is_int(pid_val) or int(pid_val) not in known_pids:
            _reject(raw, "invalid_identity")
            continue
        pid = int(pid_val)
        cid = player_club[pid]

        # Source allowlist validation
        source = reg.sources.get(obs["source_id"])
        if source is None:
            _reject(raw, "invalid_source")
            continue
        source_error = observation_source_error(source, str(obs["source_url"]), eff_dt)
        if source_error is not None:
            _reject(raw, source_error)
            continue
        c_code = club_short.get(cid, "")
        if source.club_scope != "all" and c_code not in source.club_scope:
            _reject(raw, "invalid_source")
            continue

        # Fixture identity and scope validation
        fids = [int(f) for f in obs["fixture_ids"]]
        bad_club_fid = any(
            fid in fixtures_by_id and cid not in {fixtures_by_id[fid]["home_club_id"], fixtures_by_id[fid]["away_club_id"]}
            for fid in fids
        )
        unknown_fid = any(fid not in fixtures_by_id for fid in fids)
        if bad_club_fid:
            _reject(raw, "invalid_identity")
            continue
        if unknown_fid:
            _reject(raw, "invalid_identity")
            continue

        scope = obs["scope"]
        claim = obs["claim"]
        if scope == "continuing" and fids:
            _reject(raw, "invalid_scope")
            continue
        if scope == "named" and not fids:
            _reject(raw, "invalid_scope")
            continue
        if scope == "next":
            bound_fid = _resolve_next_fixture_id(fixtures_by_club.get(cid, []), eff_dt)
            if bound_fid is None:
                _reject(raw, "invalid_scope")
                continue
            if not fids:
                obs["fixture_ids"] = [bound_fid]
                fids = [bound_fid]
            elif len(fids) != 1 or fids[0] != bound_fid:
                _reject(raw, "invalid_scope")
                continue

        if claim in {"start_confirmed", "bench_confirmed", "fixture_ruled_out"} and not fids:
            _reject(raw, "invalid_scope")
            continue
        if source.kind == "official_lineup" and scope == "continuing":
            _reject(raw, "invalid_scope")
            continue
        if obs["absence_reason"] == "tactical_rest" and scope == "continuing":
            _reject(raw, "invalid_scope")
            continue
        if claim == "return_timeline" and not isinstance(obs["return_window"], dict):
            _reject(raw, "invalid_claim")
            continue

        claim_err = _check_claim_authority(claim, obs["certainty"], source, obs["absence_reason"])
        if claim_err is not None:
            _reject(raw, claim_err)
            continue

        seen_obs_ids.add(obs["id"])
        obs["published_at"] = normalize_utc_timestamp(obs["published_at"])
        if obs["stated_at"] is not None:
            obs["stated_at"] = normalize_utc_timestamp(obs["stated_at"])
        accepted.append(obs)

    return accepted, rejections


def _window_intersect(w1: dict[str, Any], w2: dict[str, Any]) -> dict[str, Any] | None:
    if w1 == w2:
        return w1
    if w1["kind"] in {"exact", "estimate", "interval"} and w2["kind"] in {"exact", "estimate", "interval"}:
        d1_e, d1_l = date.fromisoformat(w1["earliest"]), date.fromisoformat(w1["latest"])
        d2_e, d2_l = date.fromisoformat(w2["earliest"]), date.fromisoformat(w2["latest"])
        lo = max(d1_e, d2_e)
        hi = min(d1_l, d2_l)
        if lo > hi:
            return None
        kind = "estimate" if lo == hi else "interval"
        return {"kind": kind, "earliest": lo.isoformat(), "latest": hi.isoformat(), "event_id": None}
    return None


def resolve_evidence(
    *,
    players_df: pd.DataFrame,
    fixtures_df: pd.DataFrame,
    target_gw: int,
    horizon: int,
    evaluated_at: str,
    review_list: Sequence[Mapping[str, Any]],
    accepted_observations: Sequence[Mapping[str, Any]],
    rejections: Sequence[Mapping[str, Any]],
    registry: SourceRegistry | None = None,
    availability_snapshot: Mapping[int, Mapping[str, Any]] | None = None,
    role_history: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deterministically resolve per-fixture availability & selection and Player review summaries."""
    reg = registry or load_source_registry()
    eval_dt = parse_utc_timestamp(evaluated_at, field_name="evaluated_at")
    eval_london_date = eval_dt.astimezone(LONDON_TZ).date()
    avail_snap = _normalize_availability_snapshot(players_df, availability_snapshot)
    _, fixtures_by_club = _build_club_fixtures_index(fixtures_df, target_gw, horizon)
    role_map: dict[int, Mapping[str, Any]] = {int(r["player_id"]): r for r in (role_history or [])}

    obs_by_player: dict[int, list[Mapping[str, Any]]] = {}
    for obs in accepted_observations:
        obs_by_player.setdefault(int(obs["player_id"]), []).append(obs)
    rej_by_player: dict[int, list[Mapping[str, Any]]] = {}
    for rej in rejections:
        if rej["player_id"] is not None:
            rej_by_player.setdefault(int(rej["player_id"]), []).append(rej)

    resolutions: list[dict[str, Any]] = []
    reviews_out: list[dict[str, Any]] = []
    res_meta: dict[tuple[int, int, int], tuple[int, int, tuple[int, int, float] | None]] = {}

    def _source_rank(obs: Mapping[str, Any]) -> tuple[int, int, float]:
        src = reg.sources[obs["source_id"]]
        lineup_pri = 0 if src.kind == "official_lineup" else 1
        return (src.tier, lineup_pri, -_effective_dt(obs).timestamp())

    # Resolve each reviewed player's in-horizon fixtures independently
    sorted_reviews = sorted(review_list, key=lambda r: int(r["player_id"]))
    for rev in sorted_reviews:
        pid = int(rev["player_id"])
        search = str(rev["search"])
        added_for = str(rev.get("added_for", "initial"))
        p_snap = avail_snap[pid]
        cid = int(p_snap["club_id"])
        pos = int(p_snap["position_id"])
        fpl_causes = set(p_snap["causes"])
        has_active_fpl_concern = p_snap["status"] != "a" or p_snap["chance"] < 100.0 or bool(fpl_causes)
        p_obs = obs_by_player.get(pid, [])
        p_rej = rej_by_player.get(pid, [])

        # Deduplicate syndicated copies by origin_id
        by_origin: dict[str, list[Mapping[str, Any]]] = {}
        for o in p_obs:
            by_origin.setdefault(str(o["origin_id"]), []).append(o)
        has_dup_origin = any(len(g) > 1 for g in by_origin.values())
        dedup_obs: list[Mapping[str, Any]] = []
        for g in by_origin.values():
            ordered = sorted(g, key=lambda o: (_source_rank(o), str(o["id"])))
            dedup_obs.append(ordered[0])

        # Count distinct Tier 1 / independent Tier 2 origin_ids for role_lost
        role_lost_obs = [o for o in dedup_obs if o["claim"] == "role_lost"]
        role_lost_t1 = [o for o in role_lost_obs if reg.sources[o["source_id"]].tier == 1]
        role_lost_t2_origins = {o["origin_id"] for o in role_lost_obs if reg.sources[o["source_id"]].tier == 2}
        sustained_role_lost = bool(role_lost_t1) or len(role_lost_t2_origins) >= 2

        club_fixtures = fixtures_by_club.get(cid, [])
        if not club_fixtures:
            reviews_out.append({
                "player_id": pid,
                "search": search,
                "outcome": "no_change" if search == "complete" and not has_active_fpl_concern else "unresolved",
                "reason_codes": ["blank"] if search == "complete" and not has_active_fpl_concern else ["blank", "incomplete_search" if search == "incomplete" else "search_failed"],
                "added_for": added_for,
            })
            continue

        for fix in club_fixtures:
            fid = int(fix["fixture_id"])
            gw = int(fix["gameweek_id"])
            app_obs = [o for o in dedup_obs if o["scope"] == "continuing" or fid in o["fixture_ids"]]
            all_raw_app_ids = sorted({str(o["id"]) for o in p_obs if o["scope"] == "continuing" or fid in o["fixture_ids"]})
            app_rej_ids = sorted({
                str(r["id"]) for r in p_rej
                if not r["fixture_ids"] or fid in r["fixture_ids"]
            })
            reasons: set[str] = set()
            if has_dup_origin:
                reasons.add("duplicate_origin")

            # Check 72h freshness for short-lived claims
            expired_short = [o for o in app_obs if o["claim"] in _SHORT_LIVED_72H_CLAIMS and not _is_fresh_72h(o, eval_dt)]
            if expired_short:
                reasons.add("expired")
            fresh_obs = [
                o for o in app_obs
                if o["claim"] not in _SHORT_LIVED_72H_CLAIMS or _is_fresh_72h(o, eval_dt)
            ]

            # 1. Return window resolution
            timeline_obs = [o for o in fresh_obs if o["claim"] == "return_timeline" and o["return_window"] is not None]
            active_window: dict[str, Any] | None = None
            timeline_conflict = False
            if timeline_obs:
                timeline_obs.sort(key=lambda o: (_source_rank(o), str(o["id"])))
                top_rank = _source_rank(timeline_obs[0])
                tied = [o for o in timeline_obs if _source_rank(o)[:2] == top_rank[:2] and _effective_dt(o) == _effective_dt(timeline_obs[0])]
                win = dict(tied[0]["return_window"])
                for extra_o in tied[1:]:
                    inter = _window_intersect(win, dict(extra_o["return_window"]))
                    if inter is None:
                        timeline_conflict = True
                        break
                    win = inter
                if not timeline_conflict:
                    active_window = win

            # 2. Hard DNP exception & surviving causes
            surviving_causes = set(fpl_causes)
            exceptions: set[str] = set()
            later_setback_suspended = False

            # Check if selection has tied/contradictory start vs bench confirmation on this fixture
            has_contradictory_bench = any(
                o["claim"] == "bench_confirmed" and fid in o["fixture_ids"] and reg.sources[o["source_id"]].tier == 1
                for o in fresh_obs
            )

            # Explicit named Tier-1 injury clearance candidates within 72h
            named_t1_clearances = [
                o for o in fresh_obs
                if o["scope"] in {"named", "next"}
                and fid in o["fixture_ids"]
                and reg.sources[o["source_id"]].tier == 1
                and _is_fresh_72h(o, eval_dt)
                and (
                    o["claim"] in {"available_for_selection", "fully_fit"}
                    or (reg.sources[o["source_id"]].kind == "official_lineup" and o["claim"] in {"start_confirmed", "bench_confirmed"})
                    or (o["claim"] == "start_confirmed" and not has_contradictory_bench and o["dimension"] in {"availability", "both"})
                )
            ]
            latest_t1_clearance_dt = max((_effective_dt(o) for o in named_t1_clearances), default=None)

            # Check later Tier 1/2 setback after clearance
            if latest_t1_clearance_dt is not None:
                setbacks = [
                    o for o in fresh_obs
                    if reg.sources[o["source_id"]].tier in {1, 2}
                    and o["claim"] in _SETBACK_CLAIMS
                    and _effective_dt(o) > latest_t1_clearance_dt
                ]
                if setbacks:
                    later_setback_suspended = True
                    reasons.add("later_setback")

            if "injury" in surviving_causes:
                if search == "complete" and named_t1_clearances and not later_setback_suspended:
                    surviving_causes.discard("injury")
                    exceptions.add("injury_clearance")
                    reasons.add("clearance")
                elif named_t1_clearances and search != "complete":
                    reasons.add("incomplete_search" if search == "incomplete" else "search_failed")
                    reasons.add("protected_dnp")
                else:
                    reasons.add("protected_dnp")

            # Governing authority clearance for suspension / ineligible
            auth_lifts = [
                o for o in fresh_obs
                if reg.sources[o["source_id"]].kind == "official_authority"
                and o["claim"] == "restriction_lifted"
            ]
            for auth_cause, auth_claim in (("suspension", "suspended"), ("ineligible", "ineligible")):
                if auth_cause in surviving_causes:
                    matching_lifts = [
                        o for o in auth_lifts
                        if o["absence_reason"] in {None, auth_cause}
                    ]
                    if search == "complete" and matching_lifts:
                        latest_lift = max(_effective_dt(o) for o in matching_lifts)
                        later_ban = any(
                            o["claim"] == auth_claim and _effective_dt(o) > latest_lift
                            for o in fresh_obs
                        )
                        if not later_ban:
                            surviving_causes.discard(auth_cause)
                            exceptions.add("authority_clearance")
                            reasons.add("clearance")
                    elif matching_lifts:
                        reasons.add("incomplete_search" if search == "incomplete" else "search_failed")
                        reasons.add("protected_dnp")
                    else:
                        reasons.add("protected_dnp")

            if "unknown" in surviving_causes or "other" in surviving_causes:
                reasons.add("protected_dnp")

            # Observation-level confirmed exclusions
            obs_exclusions = [
                o for o in fresh_obs
                if o["claim"] in {"fixture_ruled_out", "not_ready", "suspended", "ineligible"}
            ]
            active_obs_exclusions: list[Mapping[str, Any]] = []
            for ex in obs_exclusions:
                ex_dt = _effective_dt(ex)
                if ex["claim"] in {"suspended", "ineligible"}:
                    target_cause = "suspension" if ex["claim"] == "suspended" else "ineligible"
                    lifted = any(
                        o["absence_reason"] in {None, target_cause} and _effective_dt(o) > ex_dt
                        for o in auth_lifts
                    )
                    if not lifted or search != "complete":
                        active_obs_exclusions.append(ex)
                        surviving_causes.add(target_cause)
                else:
                    # fixture_ruled_out or not_ready superseded only by strictly newer Tier 1 clearance on named fixture (or continuing)
                    cleared_later = (
                        search == "complete"
                        and not later_setback_suspended
                        and any(
                            _effective_dt(c) > ex_dt
                            for c in named_t1_clearances
                        )
                    )
                    if not cleared_later:
                        active_obs_exclusions.append(ex)
                        if ex["absence_reason"]:
                            surviving_causes.add(str(ex["absence_reason"]))

            has_tactical_rest = any(ex.get("absence_reason") == "tactical_rest" for ex in active_obs_exclusions)
            if has_tactical_rest:
                reasons.add("tactical_rest")

            # Post-boundary horizon release for FPL injury forecast when no explicit exclusion names this future fixture
            post_return_horizon_fixture = False
            if (
                active_window is not None
                and active_window["kind"] in {"exact", "estimate", "interval"}
                and gw > int(target_gw)
                and fix["kickoff_dt"] is not None
                and fix["kickoff_dt"].astimezone(LONDON_TZ).date() >= date.fromisoformat(active_window["latest"])
                and not active_obs_exclusions
                and "injury" in surviving_causes
                and surviving_causes == {"injury"}
                and eval_london_date < date.fromisoformat(active_window["earliest"])
            ):
                surviving_causes.discard("injury")
                post_return_horizon_fixture = True

            # 3. Availability resolution
            avail_obs = [o for o in fresh_obs if o["claim"] in _AVAILABILITY_CLAIMS or reg.sources[o["source_id"]].kind == "official_lineup"]
            has_training = any(o["claim"].startswith("training_") for o in fresh_obs)
            has_not_ready = any(ex["claim"] == "not_ready" for ex in active_obs_exclusions)
            has_clearance_obs = bool(named_t1_clearances) and not later_setback_suspended and search == "complete"

            boundary_arrived = False
            if active_window is not None and active_window["kind"] in {"exact", "estimate", "interval"}:
                earliest_d = date.fromisoformat(active_window["earliest"])
                if eval_london_date >= earliest_d and not has_clearance_obs:
                    boundary_arrived = True

            # Determine availability state
            avail_state = "unchanged"
            if search == "failed":
                if active_obs_exclusions or surviving_causes:
                    avail_state = "ruled_out_until" if (active_window and active_window["kind"] in {"exact", "estimate", "interval"}) else "ruled_out_unknown"
                else:
                    avail_state = "unresolved"
                reasons.add("search_failed")
            elif later_setback_suspended and surviving_causes:
                avail_state = "unresolved"
            elif boundary_arrived and not active_obs_exclusions:
                avail_state = "unresolved"
                reasons.add("boundary_reached")
            elif active_obs_exclusions or surviving_causes or post_return_horizon_fixture:
                if has_not_ready and has_training:
                    avail_state = "training_not_ready"
                    reasons.add("direct_evidence")
                elif active_window and active_window["kind"] in {"exact", "estimate", "interval"}:
                    avail_state = "ruled_out_until"
                    reasons.add("direct_evidence")
                else:
                    avail_state = "ruled_out_unknown"
                    reasons.add("direct_evidence")
            elif timeline_conflict:
                avail_state = "unresolved"
                reasons.add("conflict")
            else:
                # Non-exclusion availability claims ranked by authority and recency
                ranked_avail = [
                    o for o in avail_obs
                    if o["claim"] not in {"return_timeline", "training_individual", "training_group", "training_full", "training_unspecified", "restriction_lifted"}
                    and not (reg.sources[o["source_id"]].kind == "official_lineup" and o["claim"] in {"start_confirmed", "bench_confirmed"})
                ]
                if not ranked_avail and any(reg.sources[o["source_id"]].kind == "official_lineup" for o in avail_obs):
                    avail_state = "available"
                    reasons.add("direct_evidence")
                elif ranked_avail:
                    ranked_avail.sort(key=lambda o: (_source_rank(o), str(o["id"])))
                    top_tier = reg.sources[ranked_avail[0]["source_id"]].tier
                    top_dt = _effective_dt(ranked_avail[0])
                    top_claims = {
                        o["claim"] for o in ranked_avail
                        if reg.sources[o["source_id"]].tier == top_tier and _effective_dt(o) == top_dt
                    }
                    # Note: fully_fit + available_for_selection are compatible
                    if top_claims == {"fully_fit", "available_for_selection"}:
                        top_claims = {"fully_fit"}
                    elif top_claims == {"workload_restricted", "available_for_selection"}:
                        top_claims = {"workload_restricted"}
                    if len(top_claims) > 1:
                        avail_state = "unresolved"
                        reasons.add("conflict")
                    else:
                        top_c = next(iter(top_claims))
                        if top_c == "ambiguous":
                            avail_state = "unresolved"
                            reasons.add("ambiguous")
                        elif top_c == "workload_restricted":
                            avail_state = "comeback_managed"
                            reasons.add("direct_evidence")
                        elif top_c == "fully_fit":
                            avail_state = "comeback_ready" if has_active_fpl_concern else "available"
                            reasons.add("direct_evidence")
                        elif top_c == "available_for_selection":
                            avail_state = "available"
                            reasons.add("direct_evidence")
                        elif top_c == "absence_expected":
                            avail_state = "absence_expected"
                            reasons.add("direct_evidence")
                        elif top_c == "chance_25":
                            avail_state = "minor_doubt_25"
                            reasons.add("direct_evidence")
                        elif top_c == "chance_50":
                            avail_state = "minor_doubt_50"
                            reasons.add("direct_evidence")
                        elif top_c == "chance_75":
                            avail_state = "minor_doubt_75"
                            reasons.add("direct_evidence")
                        elif top_c in {"assessment_pending", "availability_possible"}:
                            avail_state = "doubt_unspecified"
                            reasons.add("direct_evidence")
                elif timeline_obs and has_active_fpl_concern:
                    avail_state = "unresolved"
                    reasons.add("estimated_return")
                elif has_training and has_active_fpl_concern:
                    avail_state = "unresolved"
                    reasons.add("training_only")
                elif search == "incomplete" and (has_active_fpl_concern or app_obs):
                    avail_state = "unresolved"
                    reasons.add("incomplete_search")
                elif any(r["dimension"] in {"availability", "both", "unbound"} and (not r["fixture_ids"] or fid in r["fixture_ids"]) for r in p_rej):
                    avail_state = "unresolved"
                    reasons.add("no_admissible_evidence")
                elif has_active_fpl_concern:
                    avail_state = "unresolved"
                    reasons.add("expired" if expired_short else "no_admissible_evidence")
                else:
                    avail_state = "unchanged"
                    reasons.add("no_signal")

            # 4. Selection resolution (independent)
            sel_state = "unchanged"
            sel_obs = [o for o in fresh_obs if o["claim"] in _SELECTION_CLAIMS]
            lineup_obs = [o for o in sel_obs if reg.sources[o["source_id"]].kind == "official_lineup"]
            lineup_meta: tuple[int, int, float] | None = None

            if lineup_obs:
                lineup_obs.sort(key=lambda o: (-_effective_dt(o).timestamp(), str(o["id"])))
                l_claims = {o["claim"] for o in lineup_obs if _effective_dt(o) == _effective_dt(lineup_obs[0])}
                if len(l_claims) > 1:
                    sel_state = "unresolved"
                    reasons.add("conflict")
                else:
                    lc = next(iter(l_claims))
                    sel_state = "starter_confirmed" if lc == "start_confirmed" else "bench_confirmed"
                    reasons.add("fixture_priority")
                    lineup_meta = (0, 1, -_effective_dt(lineup_obs[0]).timestamp())
            else:
                named_sel = [o for o in sel_obs if o["scope"] in {"named", "next"} and o["claim"] != "start_ready"]
                cont_sel = [o for o in sel_obs if o["scope"] == "continuing" and o["claim"] != "start_ready"]
                if any(o["claim"] == "start_ready" for o in sel_obs):
                    reasons.add("direct_evidence")

                # Filter invalid single-origin Tier 2 role_lost
                def _usable_sel(pool: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
                    out: list[Mapping[str, Any]] = []
                    for o in pool:
                        if o["claim"] == "role_lost" and not sustained_role_lost:
                            reasons.add("insufficient")
                            continue
                        out.append(o)
                    return out

                chosen_pool = _usable_sel(named_sel) or _usable_sel(cont_sel)
                if chosen_pool:
                    chosen_pool.sort(key=lambda o: (_source_rank(o), str(o["id"])))
                    top_tier = reg.sources[chosen_pool[0]["source_id"]].tier
                    top_dt = _effective_dt(chosen_pool[0])
                    top_sels = {
                        o["claim"] for o in chosen_pool
                        if reg.sources[o["source_id"]].tier == top_tier and _effective_dt(o) == top_dt
                    }
                    if len(top_sels) > 1:
                        sel_state = "unresolved"
                        reasons.add("conflict")
                    else:
                        sc = next(iter(top_sels))
                        if sc == "start_confirmed":
                            sel_state = "starter_confirmed"
                            lineup_meta = (1, top_tier, -top_dt.timestamp())
                        elif sc == "bench_confirmed":
                            sel_state = "bench_confirmed"
                        elif sc == "start_expected":
                            sel_state = "starter_plausible"
                        elif sc == "rotation_risk":
                            sel_state = "rotation_risk"
                        elif sc == "role_lost":
                            sel_state = "tactical_dropped"
                            if not role_lost_t1 and len(role_lost_t2_origins) >= 2:
                                reasons.add("corroborated")
                        reasons.add("direct_evidence")
                elif pos == 1 and pid in role_map:
                    rh = role_map[pid]
                    if int(rh.get("starts_during_incumbent_absence", 0)) > 0 and int(rh.get("consecutive_starts_over_available_incumbent", 0)) < 2:
                        reasons.add("injury_cover")
                    elif int(rh.get("consecutive_starts_over_available_incumbent", 0)) >= 2:
                        if rh.get("incumbent_fit") is False:
                            sel_state = "unresolved"
                            reasons.add("conflict")
                        else:
                            sel_state = "starter_plausible"
                            reasons.add("role_history")

            if any(r["dimension"] == "selection" and (not r["fixture_ids"] or fid in r["fixture_ids"]) for r in p_rej) and not sel_obs:
                sel_state = "unresolved"
                reasons.add("no_admissible_evidence")

            # Search completeness withholding starter promotion
            if search != "complete" and sel_state in {"starter_confirmed", "starter_plausible"}:
                sel_state = "unresolved"
                reasons.add("incomplete_search" if search == "incomplete" else "search_failed")

            # Binding exclusion vs positive selection conflict
            binding_excl = bool(surviving_causes) or avail_state in {"ruled_out_until", "ruled_out_unknown", "training_not_ready"}
            if binding_excl and sel_state in {"starter_confirmed", "starter_plausible", "bench_confirmed"}:
                sel_state = "unresolved"
                reasons.add("selection_conflict")

            if not reasons:
                reasons.add("no_signal")

            if avail_state == "unresolved" or sel_state == "unresolved":
                outcome = "unresolved"
            elif avail_state == "unchanged" and sel_state == "unchanged":
                outcome = "no_change"
            else:
                outcome = "resolved"

            res_row = {
                "player_id": pid,
                "gameweek_id": gw,
                "fixture_id": fid,
                "availability": avail_state,
                "selection": sel_state,
                "outcome": outcome,
                "return_window": active_window,
                "supporting_ids": all_raw_app_ids,
                "rejected_ids": app_rej_ids,
                "reason_codes": sorted(reasons),
                "hard_dnp_exception": sorted(exceptions),
                "absence_reason": sorted(surviving_causes),
            }
            res_meta[(pid, gw, fid)] = (cid, pos, lineup_meta)
            resolutions.append(res_row)

        # Provisional placeholder review entry (updated after cross-player GKP conflict check)
        reviews_out.append({
            "player_id": pid,
            "search": search,
            "outcome": "no_change",
            "reason_codes": ["no_signal"],
            "added_for": added_for,
        })

    # 5. Cross-player GKP same-club same-fixture starter_confirmed conflict check
    gkp_groups: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for res in resolutions:
        cid_r, pos_r, _ = res_meta[(int(res["player_id"]), int(res["gameweek_id"]), int(res["fixture_id"]))]
        if pos_r == 1 and res["selection"] == "starter_confirmed":
            gkp_groups.setdefault((cid_r, int(res["fixture_id"])), []).append(res)
    for (_cid, _fid), group in gkp_groups.items():
        if len(group) < 2:
            continue
        group.sort(
            key=lambda r: (
                res_meta[(int(r["player_id"]), int(r["gameweek_id"]), int(r["fixture_id"]))][2] or (9, 9, 0.0),
                int(r["player_id"]),
            )
        )
        best_meta = res_meta[(int(group[0]["player_id"]), int(group[0]["gameweek_id"]), int(group[0]["fixture_id"]))][2]
        second_meta = res_meta[(int(group[1]["player_id"]), int(group[1]["gameweek_id"]), int(group[1]["fixture_id"]))][2]
        losers = group if best_meta == second_meta else group[1:]
        for item in losers:
            item["selection"] = "unresolved"
            rc = set(item["reason_codes"])
            rc.add("conflict")
            item["reason_codes"] = sorted(rc)
            item["outcome"] = "unresolved"

    res_by_pid: dict[int, list[dict[str, Any]]] = {}
    for res in resolutions:
        res_by_pid.setdefault(int(res["player_id"]), []).append(res)

    for rev_row in reviews_out:
        pid = int(rev_row["player_id"])
        p_res = res_by_pid.get(pid, [])
        if not p_res:
            continue
        outcomes = {r["outcome"] for r in p_res}
        if "unresolved" in outcomes:
            rev_row["outcome"] = "unresolved"
        elif "resolved" in outcomes:
            rev_row["outcome"] = "resolved"
        else:
            rev_row["outcome"] = "no_change"
        agg_reasons = sorted({code for r in p_res for code in r["reason_codes"]})
        rev_row["reason_codes"] = agg_reasons or ["no_signal"]

    resolutions.sort(key=lambda r: (r["player_id"], r["gameweek_id"], r["fixture_id"]))
    reviews_out.sort(key=lambda r: r["player_id"])
    return resolutions, reviews_out


def build_receipt(
    *,
    season: str,
    target_gw: int,
    horizon: int,
    evaluated_at: str,
    deadline_at: str,
    players_df: pd.DataFrame,
    fixtures_df: pd.DataFrame,
    review_list: list[Mapping[str, Any]],
    raw_observations: list[Any],
    clubs_df: pd.DataFrame | None = None,
    registry: SourceRegistry | None = None,
    availability_snapshot: Mapping[int, Mapping[str, Any]] | None = None,
    role_history: list[Mapping[str, Any]] | None = None,
    revision: int = 0,
    parent_receipt: Mapping[str, Any] | None = None,
    parent_receipt_bytes: bytes | None = None,
) -> dict[str, Any]:
    """Assemble and validate a complete Availability Evidence Receipt with canonical digests."""
    reg = registry or load_source_registry()
    known_pids = {int(pid) for pid in players_df["id"]}
    reviewed_pids = [int(item["player_id"]) for item in review_list]
    if len(set(reviewed_pids)) != len(reviewed_pids):
        raise EvidenceValidationError("Duplicate player_id in review_list")
    for pid in reviewed_pids:
        if pid not in known_pids:
            raise EvidenceValidationError(f"Unknown player_id in review_list: {pid}")

    if revision == 1:
        if parent_receipt is None or parent_receipt_bytes is None:
            raise EvidenceValidationError("revision=1 requires parent_receipt and parent_receipt_bytes")
        parent_digest = hashlib.sha256(parent_receipt_bytes).hexdigest()
        parent_pids = {int(pid) for pid in parent_receipt["reviewed_player_ids"]}
        if not parent_pids.issubset(set(reviewed_pids)):
            raise EvidenceValidationError("revision=1 must retain all parent reviewed_player_ids")
        for item in review_list:
            pid = int(item["player_id"])
            if pid not in parent_pids and item.get("added_for") not in {"solution_player", "required_counterpart"}:
                raise EvidenceValidationError(
                    f"revision=1 new player {pid} must have added_for in {{solution_player, required_counterpart}}"
                )
    elif revision == 0:
        for item in review_list:
            if str(item.get("added_for", "initial")) != "initial":
                raise EvidenceValidationError("revision=0 requires added_for='initial' for all reviews")
        parent_digest = None
    else:
        raise EvidenceValidationError(f"Invalid revision: {revision}")

    accepted, rejections = admit_observations(
        raw_observations,
        players_df=players_df,
        fixtures_df=fixtures_df,
        clubs_df=clubs_df,
        target_gw=target_gw,
        horizon=horizon,
        evaluated_at=evaluated_at,
        deadline_at=deadline_at,
        registry=reg,
    )
    for obs in accepted:
        if int(obs["player_id"]) not in set(reviewed_pids):
            raise EvidenceValidationError(f"Observation {obs['id']} references unreviewed player {obs['player_id']}")

    resolutions, reviews_out = resolve_evidence(
        players_df=players_df,
        fixtures_df=fixtures_df,
        target_gw=target_gw,
        horizon=horizon,
        evaluated_at=evaluated_at,
        review_list=review_list,
        accepted_observations=accepted,
        rejections=rejections,
        registry=reg,
        availability_snapshot=availability_snapshot,
        role_history=role_history,
    )

    receipt: dict[str, Any] = {
        "schema_version": "1.0",
        "season": season,
        "target_gw": int(target_gw),
        "horizon": int(horizon),
        "evaluated_at": normalize_utc_timestamp(evaluated_at),
        "deadline_at": normalize_utc_timestamp(deadline_at),
        "source_policy_version": reg.source_policy_version,
        "resolver_version": RESOLVER_VERSION,
        "snapshots": {
            "fixtures": compute_fixtures_snapshot_digest(fixtures_df, target_gw, horizon),
            "availability": compute_availability_snapshot_digest(players_df, availability_snapshot),
            "review_list": compute_review_list_snapshot_digest(review_list),
            "source_policy": reg.digest,
            "role_history": compute_role_history_snapshot_digest(role_history),
        },
        "revision": revision,
        "parent_digest": parent_digest,
        "reviewed_player_ids": sorted(reviewed_pids),
        "reviews": reviews_out,
        "observations": accepted,
        "rejections": rejections,
        "resolutions": resolutions,
        "input_digest": "",
        "evidence_digest": "",
        "resolution_digest": "",
    }
    receipt["input_digest"] = compute_input_digest(receipt)
    receipt["evidence_digest"] = compute_evidence_digest(receipt, registry=reg)
    receipt["resolution_digest"] = compute_resolution_digest(receipt)
    validate_receipt_schema(receipt)
    return receipt


def verify_receipt(
    receipt: Mapping[str, Any],
    *,
    players_df: pd.DataFrame,
    fixtures_df: pd.DataFrame,
    review_list: list[Mapping[str, Any]],
    clubs_df: pd.DataFrame | None = None,
    registry: SourceRegistry | None = None,
    availability_snapshot: Mapping[int, Mapping[str, Any]] | None = None,
    role_history: list[Mapping[str, Any]] | None = None,
    parent_receipt: Mapping[str, Any] | None = None,
    parent_receipt_bytes: bytes | None = None,
) -> None:
    """Verify receipt schema, snapshots, ID integrity, replay recomputation, digests, and revision-1 rules."""
    validate_receipt_schema(receipt)
    reg = registry or load_source_registry()
    if receipt["source_policy_version"] != reg.source_policy_version:
        raise EvidenceValidationError("Incompatible source_policy_version")
    if receipt["resolver_version"] != RESOLVER_VERSION:
        raise EvidenceValidationError("Incompatible resolver_version")

    eval_dt = parse_utc_timestamp(receipt["evaluated_at"], field_name="evaluated_at")
    dead_dt = parse_utc_timestamp(receipt["deadline_at"], field_name="deadline_at")
    if eval_dt >= dead_dt:
        raise EvidenceValidationError("evaluated_at must be strictly before deadline_at")

    # Verify frozen snapshot digests
    expected_snaps = {
        "fixtures": compute_fixtures_snapshot_digest(fixtures_df, int(receipt["target_gw"]), int(receipt["horizon"])),
        "availability": compute_availability_snapshot_digest(players_df, availability_snapshot),
        "review_list": compute_review_list_snapshot_digest(review_list),
        "source_policy": reg.digest,
        "role_history": compute_role_history_snapshot_digest(role_history),
    }
    if receipt["snapshots"] != expected_snaps:
        raise EvidenceValidationError("Receipt snapshot digests do not match frozen inputs")

    # Verify review coverage & observation/rejection ID integrity
    reviewed_pids = {int(pid) for pid in receipt["reviewed_player_ids"]}
    review_pids = [int(r["player_id"]) for r in receipt["reviews"]]
    if len(set(review_pids)) != len(review_pids) or set(review_pids) != reviewed_pids:
        raise EvidenceValidationError("reviews player_ids must match reviewed_player_ids exactly")
    expected_rev_pids = {int(r["player_id"]) for r in review_list}
    if reviewed_pids != expected_rev_pids:
        raise EvidenceValidationError("reviewed_player_ids mismatch against frozen review_list")

    obs_by_id: dict[str, Mapping[str, Any]] = {}
    for o in receipt["observations"]:
        oid = str(o["id"])
        if oid in obs_by_id:
            raise EvidenceValidationError(f"Duplicate observation id: {oid}")
        if int(o["player_id"]) not in reviewed_pids:
            raise EvidenceValidationError(f"Observation {oid} references unreviewed player")
        obs_by_id[oid] = o

    rej_ids: set[str] = set()
    for r in receipt["rejections"]:
        rid = str(r["id"])
        if rid in rej_ids or rid in obs_by_id:
            raise EvidenceValidationError(f"Duplicate or colliding rejection id: {rid}")
        rej_ids.add(rid)

    seen_res_keys: set[tuple[int, int, int]] = set()
    for res in receipt["resolutions"]:
        r_pid = int(res["player_id"])
        r_key = (r_pid, int(res["gameweek_id"]), int(res["fixture_id"]))
        if r_key in seen_res_keys:
            raise EvidenceValidationError(f"Duplicate resolution key: {r_key}")
        seen_res_keys.add(r_key)
        sup_set = set(res["supporting_ids"])
        rej_set = set(res["rejected_ids"])
        if sup_set & rej_set:
            raise EvidenceValidationError("Overlapping supporting_ids and rejected_ids")
        for sid in sup_set:
            if sid not in obs_by_id or int(obs_by_id[sid]["player_id"]) != r_pid:
                raise EvidenceValidationError(f"Dangling or cross-player supporting_id: {sid}")
        for rid in rej_set:
            if rid not in rej_ids:
                raise EvidenceValidationError(f"Dangling rejected_id: {rid}")

    # Re-admit stored observations to confirm all stored observations remain admissible
    re_admitted, re_rejected = admit_observations(
        list(receipt["observations"]),
        players_df=players_df,
        fixtures_df=fixtures_df,
        clubs_df=clubs_df,
        target_gw=int(receipt["target_gw"]),
        horizon=int(receipt["horizon"]),
        evaluated_at=str(receipt["evaluated_at"]),
        deadline_at=str(receipt["deadline_at"]),
        registry=reg,
    )
    if re_rejected or len(re_admitted) != len(receipt["observations"]):
        raise EvidenceValidationError("Receipt contains inadmissible observation on replay")

    # Recompute resolutions and reviews and compare
    re_resolutions, re_reviews = resolve_evidence(
        players_df=players_df,
        fixtures_df=fixtures_df,
        target_gw=int(receipt["target_gw"]),
        horizon=int(receipt["horizon"]),
        evaluated_at=str(receipt["evaluated_at"]),
        review_list=review_list,
        accepted_observations=re_admitted,
        rejections=list(receipt["rejections"]),
        registry=reg,
        availability_snapshot=availability_snapshot,
        role_history=role_history,
    )
    if sorted(receipt["resolutions"], key=lambda r: (r["player_id"], r["gameweek_id"], r["fixture_id"])) != re_resolutions:
        raise EvidenceValidationError("Receipt resolutions inconsistent with deterministic recomputation")
    if sorted(receipt["reviews"], key=lambda r: r["player_id"]) != re_reviews:
        raise EvidenceValidationError("Receipt reviews inconsistent with deterministic recomputation")

    # Verify all 3 semantic digests
    if receipt["input_digest"] != compute_input_digest(receipt):
        raise EvidenceValidationError("input_digest mismatch")
    if receipt["evidence_digest"] != compute_evidence_digest(receipt, registry=reg):
        raise EvidenceValidationError("evidence_digest mismatch")
    if receipt["resolution_digest"] != compute_resolution_digest(receipt):
        raise EvidenceValidationError("resolution_digest mismatch")

    # Revision-0 / Revision-1 append-only verification
    if int(receipt["revision"]) == 0:
        for r in receipt["reviews"]:
            if r["added_for"] != "initial":
                raise EvidenceValidationError(f"revision=0 requires added_for='initial' for player {r['player_id']}")
    elif int(receipt["revision"]) == 1:
        if parent_receipt is None or parent_receipt_bytes is None:
            raise EvidenceValidationError("Verification of revision=1 requires parent_receipt and parent_receipt_bytes")
        if int(parent_receipt["revision"]) != 0:
            raise EvidenceValidationError("revision=1 parent must be revision=0")
        if receipt["parent_digest"] != hashlib.sha256(parent_receipt_bytes).hexdigest():
            raise EvidenceValidationError("parent_digest does not match SHA-256 of parent receipt bytes")
        for key in ("schema_version", "season", "target_gw", "horizon", "deadline_at", "source_policy_version", "resolver_version"):
            if receipt[key] != parent_receipt[key]:
                raise EvidenceValidationError(f"revision=1 altered frozen field {key}")
        for s_key in ("fixtures", "availability", "source_policy", "role_history"):
            if receipt["snapshots"][s_key] != parent_receipt["snapshots"][s_key]:
                raise EvidenceValidationError(f"revision=1 altered frozen snapshot {s_key}")
        if parse_utc_timestamp(receipt["evaluated_at"]) < parse_utc_timestamp(parent_receipt["evaluated_at"]):
            raise EvidenceValidationError("revision=1 cannot backdate evaluated_at before parent")
        parent_pids = {int(pid) for pid in parent_receipt["reviewed_player_ids"]}
        if not parent_pids.issubset(reviewed_pids):
            raise EvidenceValidationError("revision=1 dropped original reviewed players")
        parent_reviews_by_pid = {int(r["player_id"]): r for r in parent_receipt["reviews"]}
        parent_obs_by_id = {str(o["id"]): o for o in parent_receipt["observations"]}
        for oid, p_obs in parent_obs_by_id.items():
            if oid not in obs_by_id or obs_by_id[oid] != p_obs:
                raise EvidenceValidationError(f"revision=1 altered or removed original observation {oid}")
        for r in receipt["reviews"]:
            pid = int(r["player_id"])
            if pid in parent_reviews_by_pid:
                if r["added_for"] != parent_reviews_by_pid[pid]["added_for"]:
                    raise EvidenceValidationError(f"revision=1 altered added_for for original player {pid}")
            elif r["added_for"] not in {"solution_player", "required_counterpart"}:
                raise EvidenceValidationError(f"revision=1 invalid added_for for new player {pid}")

