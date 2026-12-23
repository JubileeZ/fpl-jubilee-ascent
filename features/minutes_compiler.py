"""Deterministic Minutes Compiler for Layer 3a Availability Evidence Receipts (ADR 0083)."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, cast

import pandas as pd

from features.availability_evidence import LONDON_TZ, SourceRegistry, verify_receipt
from features.injury_triage import parse_fpl_return_date, resolve_gw_reference_date
from features.internal_xmins import (
    _clean_players,
    _compute_healthy_start_rates,
    _extract_club_schedule,
    _fit_baseline_and_tenure,
    _normalize_status,
    _prior_history,
    build_soft_shield_layers,
    build_sparse_gkp_baseline,
    filter_depressed_post_return,
    soft_doubtful_multiplier,
)

_MODIFIER_DROPS_FLOOR = frozenset({"bench_confirmed", "rotation_risk", "tactical_dropped", "unresolved"})
_DOUBT_CHANCE_MAP: dict[str, float] = {
    "minor_doubt_25": 25.0,
    "minor_doubt_50": 50.0,
    "minor_doubt_75": 75.0,
    "doubt_unspecified": 50.0,
}


class CompilerInvariantError(ValueError):
    """Raised when a compiled minutes trajectory violates an ADR 0083 post-compile invariant."""


@dataclass(frozen=True)
class CompiledMinutesResult:
    """Deterministic fixture-grained override bundle and provenance digest."""

    fixture_minutes: dict[tuple[int, int, int], float]
    baseline_b: dict[tuple[int, int, int], float]
    csv_text: str
    compiled_digest: str
    provenance: dict[tuple[int, int, int], str]
    fixture_diagnostics: dict[tuple[int, int, int], dict[str, str]] = field(default_factory=dict)


def convert_fixture_minutes_to_gw_totals(
    fixture_minutes: Mapping[tuple[int, int, int], float],
) -> dict[tuple[int, int], float]:
    """Sum fixture-grained minutes to GW totals ONLY when DGW fixtures are equal; block asymmetric DGWs."""
    grouped: dict[tuple[int, int], list[float]] = {}
    for (pid, gw, _fid), mins in fixture_minutes.items():
        grouped.setdefault((int(pid), int(gw)), []).append(float(mins))

    totals: dict[tuple[int, int], float] = {}
    for key, vals in grouped.items():
        if len(vals) > 1 and max(vals) - min(vals) > 1e-6:
            raise ValueError(
                f"Asymmetric Double Gameweek for player_id={key[0]}, gw={key[1]} ({vals}) "
                "cannot be converted to a shared Gameweek total."
            )
        totals[key] = float(sum(vals))
    return totals


def assert_compiled_minutes_invariants(
    *,
    fixture_minutes: Mapping[tuple[int, int, int], float],
    baseline_b: Mapping[tuple[int, int, int], float],
    protected_exclusion_keys: set[tuple[int, int, int]],
    non_tenured_recovery_keys: set[tuple[int, int, int]],
    tenured_recovery_sequences: Mapping[int, list[tuple[int, int, float]]],
    disputed_selection_keys: set[tuple[int, int, int]],
    blank_gw_keys: set[tuple[int, int]] | None = None,
) -> None:
    """Enforce all ADR 0083 post-compile invariants fail-loudly."""
    blanks = blank_gw_keys or set()
    for (pid, gw, fid), val in fixture_minutes.items():
        if not math.isfinite(val) or val < 0.0 or val > 90.0:
            raise CompilerInvariantError(f"Bounds invariant violated for {(pid, gw, fid)}: {val!r}")
        if (pid, gw) in blanks:
            raise CompilerInvariantError(f"Blank GW invariant violated: emitted row for {(pid, gw, fid)}")
        if fid <= 0:
            raise CompilerInvariantError(f"Invalid fixture_id <= 0 in compiled output: {(pid, gw, fid)}")

    for key in protected_exclusion_keys:
        if key in fixture_minutes and abs(fixture_minutes[key]) > 1e-9:
            raise CompilerInvariantError(f"Surviving exclusion invariant violated for {key}: {fixture_minutes[key]}")

    for key in non_tenured_recovery_keys:
        if key in fixture_minutes and key in baseline_b and fixture_minutes[key] > baseline_b[key] + 1e-6:
            raise CompilerInvariantError(
                f"Zero non-tenured spikes invariant violated for {key}: {fixture_minutes[key]} > {baseline_b[key]}"
            )

    for pid, seq in tenured_recovery_sequences.items():
        ordered = sorted(seq, key=lambda item: (item[0], item[1]))
        for prev, curr in zip(ordered, ordered[1:]):
            if curr[2] < prev[2] - 1e-6:
                raise CompilerInvariantError(
                    f"Post-return monotonicity invariant violated for player {pid}: {prev} -> {curr}"
                )

    for key in disputed_selection_keys:
        if key in fixture_minutes and key in baseline_b and fixture_minutes[key] > baseline_b[key] + 1e-6:
            raise CompilerInvariantError(
                f"Disputed-selection guard violated for {key}: {fixture_minutes[key]} > {baseline_b[key]}"
            )


def _clean_float_str(val: float) -> str:
    rounded = round(float(val), 4)
    if abs(rounded - round(rounded)) < 1e-9:
        return f"{round(rounded):.1f}"
    return f"{rounded:.4f}".rstrip("0").rstrip(".")


def _build_canonical_csv(fixture_minutes: Mapping[tuple[int, int, int], float]) -> str:
    lines = ["player_id,gameweek_id,fixture_id,xmins"]
    for (pid, gw, fid) in sorted(fixture_minutes):
        lines.append(f"{pid},{gw},{fid},{_clean_float_str(fixture_minutes[(pid, gw, fid)])}")
    return "\n".join(lines) + "\n"


def _extract_fixture_london_dates(
    fixtures_df: pd.DataFrame,
    planning_gws: list[int],
) -> dict[int, date]:
    out: dict[int, date] = {}
    if fixtures_df.empty or "kickoff_time" not in fixtures_df.columns:
        return out
    sub = cast(pd.DataFrame, fixtures_df[fixtures_df["gameweek_id"].isin(planning_gws)])
    for row in sub.to_dict(orient="records"):
        fid = int(cast(Any, row["id"]))
        raw = row.get("kickoff_time")
        if raw is None or pd.isna(raw):
            continue
        parsed = pd.to_datetime(raw, utc=True, errors="coerce")
        if pd.notna(parsed):
            out[fid] = parsed.to_pydatetime().astimezone(LONDON_TZ).date()
    return out


def _recovery_ramp_minutes(
    ramp_step: int,
    *,
    steady_s: float,
    baseline_b: float,
    has_tenure: bool,
    selection: str = "unchanged",
    managed_cap: bool = False,
) -> float:
    """Compute per-playable-fixture injury recovery minutes under ADR 0083 tenured/fringe bounds."""
    allow_lift = has_tenure and selection != "unresolved"
    cap_target = steady_s if allow_lift else baseline_b
    if ramp_step <= 1:
        return min(20.0, cap_target)
    if ramp_step == 2 or managed_cap:
        return min(65.0, cap_target)
    return min(89.0, max(steady_s, baseline_b)) if allow_lift else baseline_b


def _build_gw_baseline_minutes(
    *,
    players: pd.DataFrame,
    fixtures_df: pd.DataFrame,
    perfs_df: pd.DataFrame,
    target_gw: int,
    horizon: int,
    native_gw_mins_map: Mapping[tuple[int, int], float] | None,
    reference_date: date,
    availability_history: pd.DataFrame | None,
) -> tuple[dict[tuple[int, int], float], set[tuple[int, int]]]:
    """Build read-only Layer 2 SP_Soft_Shield_M1 fallback map and hard-zero keys without modifying internal_xmins.py."""
    hard_guard, soft_curve, post_return_fallback = build_soft_shield_layers(
        players,
        fixtures_df,
        perfs_df,
        target_gw,
        horizon,
        native_mins_map=native_gw_mins_map,
        reference_date=reference_date,
        availability_history=availability_history,
    )
    planning_gws = list(range(int(target_gw), int(target_gw) + max(1, int(horizon))))
    if native_gw_mins_map is not None and post_return_fallback:
        post_return_fallback = filter_depressed_post_return(
            players, fixtures_df, planning_gws, post_return_fallback, native_gw_mins_map
        )
    soft_all = {**post_return_fallback, **soft_curve, **hard_guard}
    gkp_baseline = build_sparse_gkp_baseline(
        players, fixtures_df, perfs_df, target_gw, horizon, soft_overrides=soft_all
    )
    hard_zero_keys = {k for k, v in hard_guard.items() if abs(float(v)) <= 1e-9}
    return {**soft_all, **gkp_baseline}, hard_zero_keys


def _apply_selection_modifier(
    avail_mins: float,
    *,
    avail_state: str,
    selection: str,
    pos: int,
    fit_mins: float,
    steady_s: float,
    baseline_b: float,
    has_tenure: bool,
) -> float:
    if avail_mins <= 0.0:
        return 0.0
    if selection == "starter_confirmed":
        base = 89.0 if pos == 1 else min(89.0, max(fit_mins, baseline_b))
        return min(65.0, base) if avail_state == "comeback_managed" else base
    if selection == "starter_plausible":
        if pos == 1:
            return 70.0
        return min(89.0, max(steady_s, baseline_b)) if has_tenure else baseline_b
    if selection == "rotation_risk":
        return 0.65 * avail_mins
    if selection == "bench_confirmed":
        return 1.0 if pos == 1 else 15.0
    if selection == "tactical_dropped":
        return 1.0 if pos == 1 else min(15.0, baseline_b)
    if selection == "unresolved":
        return min(avail_mins, baseline_b)
    return avail_mins


def compile_deterministic_minutes(
    *,
    receipt: Mapping[str, Any],
    players_df: pd.DataFrame,
    fixtures_df: pd.DataFrame,
    perfs_df: pd.DataFrame | None = None,
    clubs_df: pd.DataFrame | None = None,
    target_gw: int | None = None,
    horizon: int | None = None,
    base_csv_map: Mapping[Any, float] | None = None,
    native_fixture_mins_map: Mapping[tuple[int, int, int], float] | None = None,
    reference_date: date | None = None,
    availability_history: pd.DataFrame | None = None,
    seed_perfs: pd.DataFrame | None = None,
    seed_players: pd.DataFrame | None = None,
    role_history: list[Mapping[str, Any]] | None = None,
    availability_snapshot: Mapping[int, Mapping[str, Any]] | None = None,
    parent_receipt: Mapping[str, Any] | None = None,
    parent_receipt_bytes: bytes | None = None,
    registry: SourceRegistry | None = None,
    verify: bool = True,
) -> CompiledMinutesResult:
    """Compile a verified Availability Evidence Receipt into deterministic fixture-grained minutes."""
    gw_start = int(target_gw if target_gw is not None else receipt["target_gw"])
    hz = int(horizon if horizon is not None else receipt["horizon"])
    planning_gws = list(range(gw_start, gw_start + max(1, hz)))

    if verify:
        verify_receipt(
            receipt,
            players_df=players_df,
            fixtures_df=fixtures_df,
            clubs_df=clubs_df,
            registry=registry,
            review_list=[
                {"player_id": r["player_id"], "added_for": r["added_for"], "search": r["search"]}
                for r in receipt["reviews"]
            ],
            availability_snapshot=availability_snapshot,
            role_history=role_history,
            parent_receipt=parent_receipt,
            parent_receipt_bytes=parent_receipt_bytes,
        )

    players = _clean_players(players_df)
    perfs = perfs_df if perfs_df is not None else pd.DataFrame()
    hist = _prior_history(perfs, gw_start)
    fit_mins_map, tenure_map, _, _, seed_priors = _fit_baseline_and_tenure(
        players, hist, seed_perfs, seed_players
    )
    start_rate_map = _compute_healthy_start_rates(
        players, fixtures_df, hist, seed_priors, availability_history, gw_start
    )
    club_gw_fixtures, _ = _extract_club_schedule(fixtures_df, planning_gws)
    fixture_london_dates = _extract_fixture_london_dates(fixtures_df, planning_gws)
    ref = reference_date or datetime.fromisoformat(str(receipt["deadline_at"]).replace("Z", "+00:00")).astimezone(LONDON_TZ).date()

    # Build native GW mins map if fixture map is provided (for Layer 2 fallback)
    native_gw_mins_map: dict[tuple[int, int], float] | None = None
    if native_fixture_mins_map is not None:
        native_gw_mins_map = {}
        for (pid, gw, _fid), mins in native_fixture_mins_map.items():
            native_gw_mins_map[(pid, gw)] = native_gw_mins_map.get((pid, gw), 0.0) + float(mins)

    l2_gw_map, l2_hard_zero_keys = _build_gw_baseline_minutes(
        players=players,
        fixtures_df=fixtures_df,
        perfs_df=perfs,
        target_gw=gw_start,
        horizon=hz,
        native_gw_mins_map=native_gw_mins_map,
        reference_date=ref,
        availability_history=availability_history,
    )

    res_by_key: dict[tuple[int, int, int], Mapping[str, Any]] = {
        (int(r["player_id"]), int(r["gameweek_id"]), int(r["fixture_id"])): r
        for r in receipt["resolutions"]
    }
    review_outcome_by_pid: dict[int, str] = {
        int(r["player_id"]): str(r["outcome"])
        for r in receipt["reviews"]
    }

    compiled: dict[tuple[int, int, int], float] = {}
    baseline_b_map: dict[tuple[int, int, int], float] = {}
    provenance: dict[tuple[int, int, int], str] = {}
    fixture_diagnostics: dict[tuple[int, int, int], dict[str, str]] = {}

    protected_exclusion_keys: set[tuple[int, int, int]] = set()
    non_tenured_recovery_keys: set[tuple[int, int, int]] = set()
    tenured_recovery_sequences: dict[int, list[tuple[int, int, float]]] = {}
    disputed_selection_keys: set[tuple[int, int, int]] = set()
    blank_gw_keys: set[tuple[int, int]] = set()

    for p_row in players.to_dict("records"):
        pid = int(cast(Any, p_row["id"]))
        cid = int(cast(Any, p_row["club_id"]))
        pos = int(cast(Any, p_row["position_id"]))
        status = _normalize_status(p_row.get("status"))
        raw_ch = p_row.get("chance_of_playing_next_round")
        chance = 100.0 if raw_ch is None or pd.isna(raw_ch) else float(raw_ch)
        news = str(p_row.get("news") or "")
        parsed_ret = parse_fpl_return_date(news, ref)

        fit_mins = float(fit_mins_map[pid])
        has_tenure = bool(tenure_map[pid])
        healthy_sr = float(start_rate_map[pid])
        steady_s = min(89.0, fit_mins * healthy_sr)

        # Ordered playable fixtures across horizon for this player
        playable_fixtures: list[tuple[int, int]] = []
        for gw in planning_gws:
            gw_fixes = club_gw_fixtures.get((cid, gw), [])
            if not gw_fixes:
                blank_gw_keys.add((pid, gw))
                continue
            for fid, _kdate in gw_fixes:
                playable_fixtures.append((gw, int(fid)))

        prior_injury_excl = False
        ramp_step = 0
        direct_comeback_managed_active = False
        prev_tenured_recovery: float | None = None

        for gw, fid in playable_fixtures:
            n_fix = max(1, len(club_gw_fixtures.get((cid, gw), [])))
            key = (pid, gw, fid)
            fix_date = fixture_london_dates.get(fid)

            # Determine Baseline B: external --base-csv > 0 else Layer 1 native Champion per-fixture minutes
            ext_val: float | None = None
            ext_cell_state = "not_supplied"
            if base_csv_map:
                raw_entry = base_csv_map[key] if key in base_csv_map else (base_csv_map[(pid, gw)] / n_fix if (pid, gw) in base_csv_map else None)
                if raw_entry is None:
                    ext_cell_state = "missing_cell"
                elif float(raw_entry) > 0.0:
                    ext_val = min(90.0, float(raw_entry))
                    ext_cell_state = "positive"
                else:
                    ext_cell_state = "explicit_zero"
            if ext_val is not None:
                b_val = ext_val
            elif native_fixture_mins_map is not None and key in native_fixture_mins_map:
                b_val = min(90.0, max(0.0, float(native_fixture_mins_map[key])))
            else:
                b_val = steady_s if has_tenure else min(25.0, fit_mins)
            baseline_b_map[key] = b_val
            fixture_diagnostics[key] = {
                "external_cell_state": ext_cell_state,
                "fallback_reason": (
                    "external_zero_fallback" if ext_cell_state == "explicit_zero"
                    else ("missing_external_cell" if ext_cell_state == "missing_cell" else "none")
                ),
            }

            res = res_by_key.get(key)
            has_tier1_receipt = res is not None and not (
                res["outcome"] == "no_change" and res["availability"] == "unchanged" and res["selection"] == "unchanged"
            )

            if has_tier1_receipt and res is not None:
                avail = str(res["availability"])
                sel = str(res["selection"])
                abs_reasons = set(res["absence_reason"])
                ret_win = res["return_window"]

                # Check if ruled_out_until has arrived/passed its calendar boundary
                past_ruled_out_boundary = False
                if avail == "ruled_out_until" and ret_win is not None and ret_win["kind"] in {"exact", "estimate", "interval"}:
                    latest_d = date.fromisoformat(str(ret_win["latest"]))
                    if fix_date is not None and fix_date >= latest_d and not abs_reasons:
                        past_ruled_out_boundary = True

                # Tier 0: Protected exclusions
                is_excluded = (
                    bool(abs_reasons)
                    or avail in {"ruled_out_unknown", "training_not_ready"}
                    or (avail == "ruled_out_until" and not past_ruled_out_boundary)
                )
                if is_excluded:
                    compiled[key] = 0.0
                    provenance[key] = "tier0_protected_exclusion"
                    protected_exclusion_keys.add(key)
                    if abs_reasons != {"tactical_rest"}:
                        prior_injury_excl = True
                    continue

                if sel == "unresolved":
                    disputed_selection_keys.add(key)

                if avail == "unresolved":
                    # Preserve restriction / withhold upward lift above B
                    fallback_v = b_val
                    if (pid, gw) in l2_gw_map and ext_val is None:
                        fallback_v = min(b_val, float(l2_gw_map[(pid, gw)]) / n_fix)
                    compiled[key] = min(90.0, max(0.0, min(fallback_v, b_val)))
                    provenance[key] = "tier3_unresolved_fallback"
                    disputed_selection_keys.add(key)
                    continue

                # Tier 1: Receipt-compiled availability trajectory
                in_recovery = False
                if avail == "ruled_out_until" and past_ruled_out_boundary:
                    in_recovery = True
                    ramp_step += 1
                    avail_mins = _recovery_ramp_minutes(
                        ramp_step, steady_s=steady_s, baseline_b=b_val, has_tenure=has_tenure, selection=sel
                    )
                elif avail == "comeback_managed":
                    in_recovery = True
                    if prior_injury_excl:
                        ramp_step += 1
                        avail_mins = _recovery_ramp_minutes(
                            ramp_step, steady_s=steady_s, baseline_b=b_val, has_tenure=has_tenure, selection=sel, managed_cap=True
                        )
                    else:
                        avail_mins = _recovery_ramp_minutes(
                            2, steady_s=steady_s, baseline_b=b_val, has_tenure=has_tenure, selection=sel, managed_cap=True
                        )
                        direct_comeback_managed_active = True
                    prior_injury_excl = True
                elif avail == "comeback_ready":
                    in_recovery = True
                    avail_mins = _recovery_ramp_minutes(
                        3, steady_s=steady_s, baseline_b=b_val, has_tenure=has_tenure, selection=sel
                    )
                    direct_comeback_managed_active = False
                elif avail == "available":
                    if prior_injury_excl:
                        in_recovery = True
                        ramp_step += 1
                        step_to_eval = ramp_step
                    else:
                        step_to_eval = 3
                    avail_mins = _recovery_ramp_minutes(
                        step_to_eval, steady_s=steady_s, baseline_b=b_val, has_tenure=has_tenure, selection=sel
                    )
                    direct_comeback_managed_active = False
                elif avail in _DOUBT_CHANCE_MAP:
                    step = gw - gw_start
                    if step <= 5:
                        avail_mins = soft_doubtful_multiplier(_DOUBT_CHANCE_MAP[avail], step, position_id=pos) * b_val
                    else:
                        avail_mins = b_val
                elif avail == "absence_expected":
                    avail_mins = soft_doubtful_multiplier(25.0, 0, position_id=pos) * b_val
                else:
                    # avail == "unchanged"
                    if direct_comeback_managed_active:
                        in_recovery = True
                        avail_mins = _recovery_ramp_minutes(
                            3, steady_s=steady_s, baseline_b=b_val, has_tenure=has_tenure, selection=sel
                        )
                        direct_comeback_managed_active = False
                    elif prior_injury_excl:
                        in_recovery = True
                        ramp_step += 1
                        avail_mins = _recovery_ramp_minutes(
                            ramp_step, steady_s=steady_s, baseline_b=b_val, has_tenure=has_tenure, selection=sel
                        )
                    else:
                        avail_mins = b_val

                mins = _apply_selection_modifier(
                    avail_mins,
                    avail_state=avail,
                    selection=sel,
                    pos=pos,
                    fit_mins=fit_mins,
                    steady_s=steady_s,
                    baseline_b=b_val,
                    has_tenure=has_tenure,
                )
                mins = min(90.0, max(0.0, float(mins)))

                if in_recovery:
                    if not has_tenure:
                        non_tenured_recovery_keys.add(key)
                    elif sel not in _MODIFIER_DROPS_FLOOR:
                        if prev_tenured_recovery is not None:
                            mins = max(mins, prev_tenured_recovery)
                        prev_tenured_recovery = mins
                        tenured_recovery_sequences.setdefault(pid, []).append((gw, fid, mins))

                compiled[key] = mins
                provenance[key] = "tier1_receipt_compiled"
                continue

            # Tier 0 (unreviewed / no_change): preserve surviving FPL / Layer 2 hard-0 exclusions after --base-csv
            is_unreviewed_hard_zero = (pid, gw) in l2_hard_zero_keys or (
                gw == gw_start and (status in {"i", "s", "u", "n"} or chance <= 0.0)
            )
            if is_unreviewed_hard_zero:
                compiled[key] = 0.0
                provenance[key] = "tier0_unreviewed_protected_exclusion"
                protected_exclusion_keys.add(key)
                if status == "i" and parsed_ret is not None:
                    prior_injury_excl = True
                continue

            # Tier 2 / post-exclusion recovery: dated-injury continuity normalization or prior in-horizon injury ramp
            is_unresolved_review = review_outcome_by_pid.get(pid) == "unresolved"
            if not is_unresolved_review and ((status == "i" and parsed_ret is not None) or prior_injury_excl):
                is_pre_return = (
                    status == "i"
                    and parsed_ret is not None
                    and fix_date is not None
                    and fix_date < parsed_ret
                )
                if is_pre_return:
                    compiled[key] = 0.0
                    provenance[key] = "tier2_dated_injury_exclusion"
                    prior_injury_excl = True
                else:
                    ramp_step += 1
                    mins = _recovery_ramp_minutes(
                        ramp_step, steady_s=steady_s, baseline_b=b_val, has_tenure=has_tenure
                    )
                    if has_tenure:
                        mins = min(90.0, max(0.0, max(mins, prev_tenured_recovery or 0.0)))
                        prev_tenured_recovery = mins
                        tenured_recovery_sequences.setdefault(pid, []).append((gw, fid, mins))
                    else:
                        mins = min(90.0, max(0.0, mins))
                        non_tenured_recovery_keys.add(key)
                    compiled[key] = mins
                    provenance[key] = "tier2_dated_injury_continuity"
                continue

            # Tier 3: Layer 2 / 1 fallback (--base-csv > 0 else SP_Soft_Shield_M1, else omitted for native Champion)
            if ext_val is not None:
                compiled[key] = min(90.0, max(0.0, ext_val))
                provenance[key] = "tier3_base_csv"
            elif (pid, gw) in l2_gw_map:
                l2_val = min(90.0, max(0.0, float(l2_gw_map[(pid, gw)]) / n_fix))
                if is_unresolved_review:
                    l2_val = min(l2_val, b_val)
                compiled[key] = l2_val
                provenance[key] = "tier3_layer2_shield"

    assert_compiled_minutes_invariants(
        fixture_minutes=compiled,
        baseline_b=baseline_b_map,
        protected_exclusion_keys=protected_exclusion_keys,
        non_tenured_recovery_keys=non_tenured_recovery_keys,
        tenured_recovery_sequences=tenured_recovery_sequences,
        disputed_selection_keys=disputed_selection_keys,
        blank_gw_keys=blank_gw_keys,
    )

    for diag_key, diag in fixture_diagnostics.items():
        prov = provenance.get(diag_key, "tier3_internal_fallback")
        diag["source_tier"] = prov
        if prov in {"tier0_protected_exclusion", "tier0_unreviewed_protected_exclusion"}:
            diag["fallback_reason"] = "protected_exclusion_wins"
        elif prov == "tier3_unresolved_fallback":
            diag["fallback_reason"] = "unresolved_capped_at_baseline"
        diag["conflict_flag"] = "true" if prov == "tier3_unresolved_fallback" else "false"

    csv_text = _build_canonical_csv(compiled)
    compiled_digest = hashlib.sha256(csv_text.encode("utf-8")).hexdigest()
    return CompiledMinutesResult(
        fixture_minutes=compiled,
        baseline_b=baseline_b_map,
        csv_text=csv_text,
        compiled_digest=compiled_digest,
        provenance=provenance,
        fixture_diagnostics=fixture_diagnostics,
    )


def load_compiled_context_tables(
    processed_dir: Path,
    target_gw: int,
    horizon: int,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame | None, date]:
    """Load frozen processed tables and GW reference date needed for deterministic compilation."""
    df_players = pd.read_parquet(processed_dir / "players.parquet")
    df_fixtures = pd.read_parquet(processed_dir / "fixtures.parquet")
    perfs_path = processed_dir / "player_performances.parquet"
    df_perfs = pd.read_parquet(perfs_path) if perfs_path.exists() else pd.DataFrame()
    clubs_path = processed_dir / "clubs.parquet"
    df_clubs = pd.read_parquet(clubs_path) if clubs_path.exists() else None
    ref = resolve_gw_reference_date(processed_dir, target_gw)
    return df_players, df_fixtures, df_perfs, df_clubs, ref
