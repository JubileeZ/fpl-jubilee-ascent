"""Shared-observation admission, blinded audit scoring, and session audit/rollback (2C.1, 2C.3–2C.5)."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from features.availability_evidence import SourceRegistry
from features.live_snapshot import atomic_write_json, ensure_utc

_FRESH_72H = timedelta(hours=72)
_VALID_AUDIT_LABELS = frozenset({"discoverable_gain", "discoverable_loss", "no_material_change", "unresolved"})


@dataclass(frozen=True)
class SharedAdmissionResult:
    admitted: list[dict[str, Any]]
    quarantined_ids: list[str]
    excluded_ids: list[str]
    deduplicated_ids: list[str]


@dataclass(frozen=True)
class BlindedAuditSummary:
    v2_gain_hits: float
    legacy_gain_hits: float
    v2_loss_hits: float
    legacy_loss_hits: float
    shared_misses_weight: float
    unresolved_weight: float
    incomplete_share: float
    unique_players_audited: int
    deadlines_audited: int
    protected_coverage_complete: bool
    verdict: Literal["go", "hold", "revert"]
    reasons: list[str]


def allows_paired_rival_change(*, source_kind: str, is_single_slot_gkp: bool) -> bool:
    """Enforce 2C.3 one-sided boundary: only official_lineup or mutually exclusive single-slot GKP."""
    return source_kind == "official_lineup" or is_single_slot_gkp


def admit_shared_observations_for_receipt(
    observations: Iterable[Mapping[str, Any]],
    *,
    registry: SourceRegistry,
    evaluated_at: datetime,
    deadline_at: datetime,
) -> SharedAdmissionResult:
    """Run reused live-football-data observations through ADR 0082 admission gates."""
    eval_dt = ensure_utc(evaluated_at)
    dl_dt = ensure_utc(deadline_at)
    if eval_dt >= dl_dt:
        raise ValueError("evaluated_at must be strictly before deadline_at")

    admitted: list[dict[str, Any]] = []
    quarantined_ids: list[str] = []
    excluded_ids: list[str] = []
    deduplicated_ids: list[str] = []
    seen_origins: set[tuple[Any, str]] = set()

    for raw in observations:
        obs_id = str(raw.get("observation_id", "unknown"))
        status = str(raw.get("effective_status", raw.get("status", "active")))
        if status in {"withdrawn", "superseded", "expired"}:
            excluded_ids.append(obs_id)
            continue
        expires_raw = raw.get("expires_at")
        if expires_raw and ensure_utc(str(expires_raw)) <= eval_dt:
            excluded_ids.append(obs_id)
            continue
        if raw.get("conflict", False):
            quarantined_ids.append(obs_id)
            continue
        source_id = str(raw.get("source_name", ""))
        entry = registry.sources.get(source_id)
        if entry is None:
            quarantined_ids.append(obs_id)
            continue
        eval_date = eval_dt.date()
        if eval_date < entry.valid_from or (entry.valid_to is not None and eval_date > entry.valid_to):
            quarantined_ids.append(obs_id)
            continue
        source_url = str(raw.get("source_url", ""))
        parsed = urlsplit(source_url)
        host = (parsed.hostname or "").lower()
        allowed_hosts = {h.lower() for h in entry.allowed_hosts}
        if parsed.scheme != "https" or not allowed_hosts or host not in allowed_hosts:
            quarantined_ids.append(obs_id)
            continue
        pub_raw = raw.get("published_at")
        if not pub_raw:
            quarantined_ids.append(obs_id)
            continue
        pub_dt = ensure_utc(str(pub_raw))
        stated_dt = ensure_utc(str(raw["stated_at"])) if raw.get("stated_at") else pub_dt
        if pub_dt > eval_dt or stated_dt > pub_dt or (eval_dt - stated_dt) > _FRESH_72H:
            quarantined_ids.append(obs_id)
            continue
        origin_id = str(raw.get("origin_id") or "")
        if origin_id:
            origin_key = (raw.get("player_id", raw.get("player_code")), origin_id)
            if origin_key in seen_origins:
                deduplicated_ids.append(obs_id)
                continue
            seen_origins.add(origin_key)
        admitted.append(dict(raw))

    return SharedAdmissionResult(
        admitted=admitted,
        quarantined_ids=quarantined_ids,
        excluded_ids=excluded_ids,
        deduplicated_ids=deduplicated_ids,
    )


def score_blinded_audit(
    adjudications: Sequence[Mapping[str, Any]],
    scoring_key: Sequence[Mapping[str, Any]],
    *,
    protected_expected_ids: set[int],
    protected_reviewed_ids: set[int],
) -> BlindedAuditSummary:
    """Score blinded pre-deadline adjudications with IPW shared misses and Go/Hold/Revert verdict."""
    labels: dict[tuple[int, int], str] = {}
    for adj in adjudications:
        label = str(adj["label"])
        if label not in _VALID_AUDIT_LABELS:
            raise ValueError(f"Invalid adjudication label: {label!r}")
        labels[(int(adj["player_id"]), int(adj["gw"]))] = label

    v2_gain = legacy_gain = v2_loss = legacy_loss = 0.0
    shared_misses = unresolved_w = total_w = 0.0
    players_seen: set[int] = set()
    deadlines_seen: set[int] = set()

    for key in scoring_key:
        pid, gw = int(key["player_id"]), int(key["gw"])
        weight = float(key.get("weight", 1.0))
        if not math.isfinite(weight) or weight <= 0.0:
            raise ValueError(f"Invalid IPW weight for {(pid, gw)}: {weight!r}")
        in_v2 = bool(key["in_v2"])
        in_legacy = bool(key["in_legacy"])
        label = labels.get((pid, gw), "unresolved")
        players_seen.add(pid)
        deadlines_seen.add(gw)
        total_w += weight

        if label == "unresolved":
            unresolved_w += weight
        elif label == "discoverable_gain":
            if in_v2:
                v2_gain += weight
            if in_legacy:
                legacy_gain += weight
            if not in_v2 and not in_legacy:
                shared_misses += weight
        elif label == "discoverable_loss":
            if in_v2:
                v2_loss += weight
            if in_legacy:
                legacy_loss += weight
            if not in_v2 and not in_legacy:
                shared_misses += weight

    incomplete_share = (unresolved_w / total_w) if total_w > 0.0 else 0.0
    protected_complete = protected_expected_ids.issubset(protected_reviewed_ids)
    reasons: list[str] = []

    if not protected_complete:
        reasons.append("protected_coverage_drop")
    if v2_loss < legacy_loss - 1e-9:
        reasons.append("role_loss_regression")

    if reasons:
        verdict: Literal["go", "hold", "revert"] = "revert"
    else:
        v2_total = v2_gain + v2_loss
        legacy_total = legacy_gain + legacy_loss
        total_advantage = v2_total - legacy_total
        # Pessimistic sensitivity: if unresolved weight >= V2's lead (or tied with unresolved), hold and extend audit.
        if v2_total == 0.0 and legacy_total == 0.0:
            verdict = "hold"
            reasons.append("no_verified_changes")
        elif total_advantage < 0.0:
            verdict = "revert"
            reasons.append("net_verified_miss_increase")
        elif unresolved_w > 0.0 and unresolved_w >= total_advantage:
            verdict = "hold"
            reasons.append("unresolved_sensitivity_ambiguous")
        else:
            verdict = "go"

    return BlindedAuditSummary(
        v2_gain_hits=v2_gain,
        legacy_gain_hits=legacy_gain,
        v2_loss_hits=v2_loss,
        legacy_loss_hits=legacy_loss,
        shared_misses_weight=shared_misses,
        unresolved_weight=unresolved_w,
        incomplete_share=round(incomplete_share, 6),
        unique_players_audited=len(players_seen),
        deadlines_audited=len(deadlines_seen),
        protected_coverage_complete=protected_complete,
        verdict=verdict,
        reasons=reasons,
    )


class SessionAuditStore:
    """Append-only local Gameweek session audit with max-1 changed-CSV rerun and rev0 rollback."""

    def __init__(self, audit_root: Path, gw: int) -> None:
        self.gw_dir = audit_root / f"gw{gw}"
        self.rev0_dir = self.gw_dir / "rev0"
        self.rev1_dir = self.gw_dir / "rev1"
        self.audit_path = self.gw_dir / "session_audit.json"

    def _read(self) -> dict[str, Any]:
        return json.loads(self.audit_path.read_text(encoding="utf-8"))

    def _write(self, payload: Mapping[str, Any]) -> None:
        atomic_write_json(self.audit_path, payload)

    def record_rev0(
        self,
        *,
        queue_policy: str,
        hydration_digest: Mapping[str, Any],
        unresolved_protected_ids: list[int],
        receipt_bytes: bytes,
        override_csv_text: str,
        solve_payload: Mapping[str, Any],
        fallback_reason: str | None = None,
    ) -> dict[str, Any]:
        if self.rev0_dir.exists():
            raise FileExistsError(f"Revision-0 audit directory is append-only and already exists: {self.rev0_dir}")
        self.rev0_dir.mkdir(parents=True, exist_ok=True)
        (self.rev0_dir / "receipt.json").write_bytes(receipt_bytes)
        (self.rev0_dir / "xmins_override.csv").write_text(override_csv_text, encoding="utf-8")
        atomic_write_json(self.rev0_dir / "solve.json", solve_payload)
        record: dict[str, Any] = {
            "queue_policy": queue_policy,
            "hydration_digest": dict(hydration_digest),
            "unresolved_protected_ids": sorted(unresolved_protected_ids),
            "fallback_reason": fallback_reason,
            "evidence_expired_post_solve": False,
            "reruns_executed": 0,
            "rev0": {
                "receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(),
                "override_csv_sha256": hashlib.sha256(override_csv_text.encode("utf-8")).hexdigest(),
            },
            "rev1": None,
        }
        self._write(record)
        return record

    def record_rev1(
        self,
        *,
        receipt_bytes: bytes,
        override_csv_text: str,
        solve_payload: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        state = self._read()
        if state["rev1"] is not None or self.rev1_dir.exists():
            raise FileExistsError("Revision-1 is append-only and already recorded (max 1 rerun permitted)")
        csv_sha = hashlib.sha256(override_csv_text.encode("utf-8")).hexdigest()
        changed = csv_sha != state["rev0"]["override_csv_sha256"]
        self.rev1_dir.mkdir(parents=True, exist_ok=True)
        (self.rev1_dir / "receipt.json").write_bytes(receipt_bytes)
        (self.rev1_dir / "xmins_override.csv").write_text(override_csv_text, encoding="utf-8")
        if changed and solve_payload is not None:
            atomic_write_json(self.rev1_dir / "solve.json", solve_payload)
            state["reruns_executed"] = 1
        rev1_info = {
            "parent_sha": state["rev0"]["receipt_sha256"],
            "receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(),
            "override_csv_sha256": csv_sha,
            "rerun_allowed": changed,
        }
        state["rev1"] = rev1_info
        self._write(state)
        return rev1_info

    def mark_evidence_expired_post_solve(self) -> bool:
        """Flag post-solve evidence expiry without overwriting solved plan artifacts."""
        state = self._read()
        state["evidence_expired_post_solve"] = True
        self._write(state)
        return True

    def rollback_to_rev0(self) -> dict[str, Any]:
        """Restore preserved revision-0 artifacts without touching the Site or shared branches."""
        return {
            "receipt_bytes": (self.rev0_dir / "receipt.json").read_bytes(),
            "override_csv": (self.rev0_dir / "xmins_override.csv").read_text(encoding="utf-8"),
            "solve": json.loads((self.rev0_dir / "solve.json").read_text(encoding="utf-8")),
        }
