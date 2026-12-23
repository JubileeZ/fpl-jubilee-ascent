"""Select and explain the bounded shadow review queue."""

from __future__ import annotations

from collections.abc import Mapping
from math import isfinite
from typing import Any

import pandas as pd

from features.shadow_discovery import discover

DEFAULT_SHADOW_BUDGET = 30
DEFAULT_LIVE_BUDGET = 20
PRIORITIES = ("protected", "role", "minutes_sensitivity", "value")
PRIORITY_ROLE = 1
PRIORITY_VALUE = 3
NO_EVIDENCE_DATE = pd.Timestamp.max.tz_localize("UTC")


def prepare_discovery(
    history: pd.DataFrame, players: pd.DataFrame, gw: int, fixtures: pd.DataFrame, sudden: dict[int, str],
) -> list[dict[str, Any]]:
    """Attach current review eligibility to discovery across every club."""
    rows = discover(history, players, gw, fixtures, sudden)
    eligible = set(players.loc[~players["status"].isin(("u", "n")), "id"]) if not players.empty else set()
    for row in rows:
        row["role_review_eligible"] = row["player_id"] in eligible
    return rows


def _number(row: dict[str, Any], column: str) -> float:
    value = row.get(column)
    if value is None or pd.isna(value):
        return 0.0
    numeric = float(value)
    return numeric if isfinite(numeric) else 0.0


def audit_sample(
    market: pd.DataFrame, union: set[int], gw: int, limit: int = 12,
) -> dict[str, Any]:
    """Sample one player per randomly drawn club/position/minutes stratum.

    Sample independently of outcomes. Keep the scoring key out of the blind list.
    """
    from random import Random

    if limit < 0:
        raise ValueError("Negative audit sample size")
    groups: dict[tuple[int, int, str], list[int]] = {}
    for pid, row in sorted(market.to_dict(orient="index").items()):
        if pid in union:
            continue
        minutes = _number(row, "next_minutes")
        band = "low" if minutes < 35 else "high" if minutes > 65 else "uncertain"
        key = (int(row["club_id"]), int(row["position_id"]), band)
        groups.setdefault(key, []).append(int(pid))
    rng = Random(41300 + gw)
    outside = []
    blind = sorted(union)
    size = min(limit, len(groups))
    for stratum in rng.sample(sorted(groups), size):
        members = groups[stratum]
        pid = rng.choice(members)
        blind.append(pid)
        outside.append({"player_id": pid, "stratum": list(stratum),
                        "probability": size / len(groups) / len(members)})
    rng.shuffle(blind)
    return {"blind_ids": blind, "outside": outside}


def build_queue(
    discovery: list[dict[str, Any]], market: pd.DataFrame, role: pd.DataFrame,
    protected: set[int], budget: int = DEFAULT_SHADOW_BUDGET, *,
    protected_reasons: dict[int, list[str]] | None = None,
    discretionary_after_protected: bool = False,
    pad_value: bool = True,
    allow_p1_pair_overflow: bool = False,
    public_observations: Mapping[int, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Rank eligible players and admit each connected group of rivals together."""
    if budget < 0:
        raise ValueError("Shadow review budget must be nonnegative")
    discovered = {int(row["player_id"]): row for row in discovery}
    market_rows = market.to_dict(orient="index")
    role_rows = role.to_dict(orient="index")
    categories = protected_reasons or {}
    rows: dict[int, dict[str, Any]] = {}
    ordering: dict[int, tuple[int, float, pd.Timestamp, int]] = {}
    links: dict[int, set[int]] = {}
    source_ids: set[int] = set()
    for pid in sorted(discovered.keys() | market_rows.keys() | protected):
        source = discovered.get(pid, {})
        projected = market_rows.get(pid, {})
        sensitivity = role_rows.get(pid, {})
        eligible = bool(source.get("role_review_eligible", pid in market_rows))
        protected_known = pid in protected and (pid in discovered or pid in market_rows)
        points = _number(projected, "projected_points")
        impact = abs(_number(sensitivity, "impact"))
        next_minutes = _number(projected, "next_minutes")
        next_points = max(0.0, _number(projected, "next_gw"))
        # Triage proxy only. Use a 15-minute change at the current points rate near 60 minutes.
        proxy = 15 * next_points / next_minutes if 35 <= next_minutes <= 65 else 0.0
        # For supplied events with no positive projected rate, use two appearance points per 90 minutes.
        event_minutes = _number(source, "supplied_event_minutes_impact")
        event_rate = next_points / next_minutes if next_minutes > 0 and next_points > 0 else 2 / 90
        event_impact = event_minutes * event_rate
        decision_impact = abs(_number(source, "decision_impact")) or max(impact, event_impact)
        evidence_at = pd.to_datetime(str(source.get("evidence_at", "")), utc=True, errors="coerce")
        freshness = NO_EVIDENCE_DATE if pd.isna(evidence_at) else evidence_at
        reasons = list(source.get("reasons", []))
        priority = None
        if protected_known:
            priority = 0
            reasons.append("protected_check")
        elif eligible and (source.get("signal") or source.get("supplied_event")):
            priority = 1
        elif eligible and (impact > 0 or proxy > 0):
            priority = 2
            decision_impact = decision_impact or proxy
            reasons.append("minutes_scenario" if impact > 0 else "next_gw_minutes_sensitivity_proxy")
        elif eligible and pid in market_rows and points > 0:
            priority = 3
            reasons.append("positive_projected_points")
            decision_impact = decision_impact or _number(projected, "value") or points
        if priority is not None:
            ordering[pid] = (priority, -decision_impact, freshness, pid)
        if eligible or protected_known:
            links[pid] = set()
            if source.get("signal"):
                source_ids.add(pid)
        rows[pid] = {
            **source, "player_id": pid, "club_id": source.get("club_id", projected.get("club_id")),
            "eligible": eligible or protected_known, "priority": None, "rank": None, "selected": False,
            "reasons": reasons, "exclusion_reason": "no_review_trigger" if eligible else "ineligible",
            "search_status": "not_reviewed",
            "minutes_sensitivity_proxy_xpts": round(proxy, 4),
            "supplied_event_impact_proxy_xpts": round(event_impact, 4),
            "protected_reasons": sorted(set(categories.get(pid, []))) if pid in protected else [],
        }
        if pid in protected and not protected_known:
            rows[pid]["exclusion_reason"] = "missing_protected_player"

    for pid in source_ids:
        for rival in discovered.get(pid, {}).get("counterpart_ids", []):
            if rival != pid and rival in links and rows[pid]["club_id"] == rows[rival]["club_id"]:
                links[pid].add(rival)
                links[rival].add(pid)
                if "direct_rival" not in rows[rival]["reasons"]:
                    rows[rival]["reasons"].append("direct_rival")

    selected_ids: list[int] = []
    overflow: list[int] = []
    visited: set[int] = set()
    # A deferred rival group must not release its mandatory places to other picks.
    reserved = protected.intersection(ordering)
    extra_places = max(0, budget) if discretionary_after_protected else max(0, budget - len(reserved))
    hard_cap = len(reserved) + max(0, budget) if discretionary_after_protected else budget
    p1_overflow_used = False
    obs_map = public_observations or {}
    rank = 0
    for pid in sorted(ordering, key=ordering.__getitem__):
        if pid in visited:
            continue
        rank += 1
        group = {pid}
        pending = [pid]
        while pending:
            for rival in links[pending.pop()] - group:
                group.add(rival)
                pending.append(rival)
        visited.update(group)
        members = [pid, *sorted(group - {pid})]
        group_priority = ordering[pid][0]
        if not pad_value and group_priority == PRIORITY_VALUE and all(rows[m].get("evidence_at") for m in members):
            overflow.extend(members)
            for member in members:
                rows[member].update(
                    priority=PRIORITIES[group_priority], rank=rank, group_player_ids=members,
                    selected=False, exclusion_reason="fresh_value_not_padded",
                )
            continue
        extra_needed = len(group - reserved)
        fits_budget = extra_needed <= extra_places and len(selected_ids) + len(members) <= hard_cap
        soft_overflow = (
            not fits_budget
            and allow_p1_pair_overflow
            and not p1_overflow_used
            and group_priority == PRIORITY_ROLE
            and extra_places == 1
            and extra_needed == 2
        )
        selected = fits_budget or soft_overflow
        if soft_overflow:
            extra_places = 0
            p1_overflow_used = True
        elif selected:
            extra_places -= extra_needed
        (selected_ids if selected else overflow).extend(members)
        for member in members:
            pub_obs = obs_map.get(member)
            reused = bool(
                selected
                and pub_obs is not None
                and pub_obs.get("status", "active") == "active"
                and not pub_obs.get("conflict", False)
            )
            rows[member].update(
                priority=PRIORITIES[group_priority], rank=rank, group_player_ids=members,
                selected=selected, exclusion_reason=None if selected else "capacity",
                search_status="reused_public_fact" if reused else ("pending_review" if selected else "not_reviewed"),
            )

    clubs: dict[int, list[int]] = {}
    for pid, row in rows.items():
        if pd.notna(row["club_id"]):
            clubs.setdefault(int(row["club_id"]), []).append(pid)
    unresolved = sorted(protected - set(selected_ids))
    deferred: dict[str, list[int]] = {}
    for pid in unresolved:
        for category in rows[pid]["protected_reasons"]:
            deferred.setdefault(category, []).append(pid)
    reused_count = sum(1 for pid in selected_ids if rows[pid]["search_status"] == "reused_public_fact")
    search_clubs = {
        int(rows[pid]["club_id"])
        for pid in selected_ids
        if rows[pid]["search_status"] != "reused_public_fact" and pd.notna(rows[pid]["club_id"])
    }
    search_accounting = {
        "queue_places": len(selected_ids),
        "reused_public_facts": reused_count,
        "estimated_club_searches": len(search_clubs),
    }
    return {
        "budget": budget, "selected_ids": selected_ids, "rows": list(rows.values()), "clubs": clubs,
        "overflow": overflow, "unresolved_protected_ids": unresolved, "deferred_protected_by_category": deferred,
        "search_accounting": search_accounting,
    }
