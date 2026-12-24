"""CLI entrypoint for injury triage, scouting targets, and xMins override synthesis."""

from __future__ import annotations

import argparse
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
import hashlib
import json
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import pandas as pd

from features.availability_evidence import (
    EvidenceValidationError,
    build_receipt,
    load_receipt_json,
    load_source_registry,
    normalize_utc_timestamp,
    parse_utc_timestamp,
)
from features.builder import load_xmins_override, resolve_operational_processed_dir
from features.injury_triage import (
    build_broad_pool_shield,
    select_scouting_targets,
    synthesize_xmins_override,
    validate_legacy_targeted_overrides,
)
from solver.utils import DEFAULT_PLANNING_HORIZON

if TYPE_CHECKING:
    from features.minutes_compiler import CompiledMinutesResult

logger = logging.getLogger(__name__)

_OBSERVATION_PAYLOAD_REQUIRED_KEYS = frozenset({"review_list", "observations"})
_OBSERVATION_PAYLOAD_ALLOWED_KEYS = frozenset(
    {"review_list", "observations", "evaluated_at", "season", "role_history"}
)


@dataclass(frozen=True)
class _CompilerContext:
    """Frozen tables and baseline maps consumed by Deterministic Minutes Compiler."""

    players_df: pd.DataFrame
    fixtures_df: pd.DataFrame
    perfs_df: pd.DataFrame
    clubs_df: pd.DataFrame | None
    reference_date: date
    availability_history: pd.DataFrame | None
    native_fixture_mins_map: dict[tuple[int, int, int], float] | None
    base_csv_map: dict[Any, float] | None
    seed_perfs: pd.DataFrame | None
    seed_players: pd.DataFrame | None


def _parse_gw_utc_datetime(raw: Any, ctx: str) -> datetime:
    """Parse a gameweeks timestamp to an aware UTC datetime."""
    dt = pd.to_datetime(raw, utc=True, errors="coerce")
    if pd.isna(dt):
        raise ValueError(f"{ctx}: invalid deadline_time {raw!r}")
    return cast(pd.Timestamp, dt).to_pydatetime().astimezone(UTC)


def _infer_season_from_gameweeks(gw_df: pd.DataFrame) -> str:
    """Infer FPL `YYYY-YY` season label from `gameweeks.parquet` deadlines."""
    if gw_df.empty or "id" not in gw_df.columns or "deadline_time" not in gw_df.columns:
        raise ValueError("Cannot infer season: gameweeks table missing id/deadline_time")
    ordered = gw_df.sort_values("id")
    gw1 = ordered[ordered["id"] == 1]
    ref_row = gw1.iloc[0] if not gw1.empty else ordered.iloc[0]
    utc_dt = _parse_gw_utc_datetime(ref_row["deadline_time"], "Cannot infer season")
    start_year = utc_dt.year if utc_dt.month >= 7 else utc_dt.year - 1
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def _resolve_target_deadline_utc(gw_df: pd.DataFrame, target_gw: int) -> str:
    """Return canonical UTC `...Z` deadline string for `target_gw`."""
    rows = gw_df[gw_df["id"] == int(target_gw)]
    if rows.empty:
        raise ValueError(f"GW{target_gw} not found in gameweeks.parquet")
    utc_dt = _parse_gw_utc_datetime(rows.iloc[0]["deadline_time"], f"GW{target_gw}")
    return normalize_utc_timestamp(utc_dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ"))


def _load_observations_payload(path: Path, *, allow_empty_reviews: bool) -> dict[str, Any]:
    """Load and validate an `--observations-file` JSON payload."""
    data = load_receipt_json(path)
    if not isinstance(data, dict):
        raise EvidenceValidationError("Observations payload must be a JSON object")
    keys = set(data.keys())
    missing = sorted(_OBSERVATION_PAYLOAD_REQUIRED_KEYS - keys)
    extra = sorted(keys - _OBSERVATION_PAYLOAD_ALLOWED_KEYS)
    if missing:
        raise EvidenceValidationError(f"Observations payload missing required fields: {missing}")
    if extra:
        raise EvidenceValidationError(f"Observations payload has unexpected fields: {extra}")
    review_list = data["review_list"]
    observations = data["observations"]
    if not isinstance(review_list, list) or (not allow_empty_reviews and not review_list):
        msg = "Observations payload 'review_list' must be an array" if allow_empty_reviews else "Observations payload 'review_list' must be a non-empty array"
        raise EvidenceValidationError(msg)
    if not isinstance(observations, list):
        raise EvidenceValidationError("Observations payload 'observations' must be an array")
    for idx, item in enumerate(review_list):
        if not isinstance(item, dict):
            raise EvidenceValidationError(f"review_list[{idx}] must be an object")
        pid = item.get("player_id")
        search = item.get("search")
        if not isinstance(pid, int) or isinstance(pid, bool) or pid < 1:
            raise EvidenceValidationError(f"review_list[{idx}].player_id must be a positive integer")
        if not isinstance(search, str) or not search:
            raise EvidenceValidationError(f"review_list[{idx}].search must be a non-empty string")
    for idx, obs in enumerate(observations):
        if not isinstance(obs, dict):
            raise EvidenceValidationError(f"observations[{idx}] must be an object")
    return data


def _merge_revision1_inputs(
    parent_receipt: Mapping[str, Any],
    payload: Mapping[str, Any],
    *,
    target_gw: int,
    horizon: int,
) -> tuple[list[Mapping[str, Any]], list[Any]]:
    """Append newly surfaced revision-1 reviews and observations without altering revision-0 entries."""
    if int(parent_receipt.get("revision", -1)) != 0:
        raise EvidenceValidationError("revision=1 parent must be revision=0")
    if int(parent_receipt["target_gw"]) != int(target_gw) or int(parent_receipt["horizon"]) != int(horizon):
        raise EvidenceValidationError("revision=1 parent target_gw/horizon mismatch")

    merged_reviews: dict[int, dict[str, Any]] = {
        int(r["player_id"]): {
            "player_id": int(r["player_id"]),
            "search": str(r["search"]),
            "added_for": str(r["added_for"]),
        }
        for r in parent_receipt["reviews"]
    }
    for item in payload["review_list"]:
        pid = int(item["player_id"])
        if pid in merged_reviews:
            raise EvidenceValidationError(f"revision=1 cannot modify existing parent review for player {pid}")
        added_for = item.get("added_for")
        if added_for not in {"solution_player", "required_counterpart"}:
            raise EvidenceValidationError(
                f"revision=1 new player {pid} must have added_for in {{solution_player, required_counterpart}}"
            )
        merged_reviews[pid] = {
            "player_id": pid,
            "search": str(item["search"]),
            "added_for": str(added_for),
        }

    parent_obs = list(parent_receipt["observations"])
    seen_ids = {str(o["id"]) for o in parent_obs} | {str(r["id"]) for r in parent_receipt.get("rejections", [])}
    for obs in payload["observations"]:
        oid = str(obs.get("id", ""))
        if oid in seen_ids:
            raise EvidenceValidationError(f"revision=1 duplicate observation id: {oid}")
    return list(sorted(merged_reviews.values(), key=lambda r: int(r["player_id"]))), parent_obs + list(
        payload["observations"]
    )


def _load_parent_receipt(parent_path_str: str | None) -> tuple[dict[str, Any] | None, bytes | None]:
    """Load optional parent receipt JSON + raw bytes, validating file existence and object root."""
    if not parent_path_str:
        return None, None
    p_path = Path(parent_path_str)
    if not p_path.exists():
        raise FileNotFoundError(f"Parent evidence file not found: {p_path}")
    raw_bytes = p_path.read_bytes()
    loaded = load_receipt_json(p_path)
    if not isinstance(loaded, dict):
        raise EvidenceValidationError("Parent evidence file must contain a JSON object")
    return loaded, raw_bytes


def _load_compiler_context(
    proc: Path,
    target_gw: int,
    horizon: int,
    planning_gws: list[int],
    base_csv: str | None,
) -> _CompilerContext:
    """Load frozen tables, baseline maps, and seed priors required by Deterministic Minutes Compiler."""
    from features.availability_snapshots import load_availability_history_parquet
    from features.builder import _archive_processed_dir
    from features.minutes_compiler import load_compiled_context_tables

    df_players, df_fixtures, df_perfs, df_clubs, ref = load_compiled_context_tables(proc, target_gw, horizon)
    avail_hist = load_availability_history_parquet(proc, target_gw)
    native_fix_map = _compute_native_fixture_mins_map(proc, target_gw=target_gw, horizon=horizon)
    base_csv_map = load_xmins_override(base_csv, planning_gws) if base_csv else None

    seed_dir = _archive_processed_dir(proc, None)
    seed_perfs = (
        pd.read_parquet(seed_dir / "player_performances.parquet")
        if seed_dir is not None and (seed_dir / "player_performances.parquet").exists()
        else None
    )
    seed_players = (
        pd.read_parquet(seed_dir / "players.parquet")
        if seed_dir is not None and (seed_dir / "players.parquet").exists()
        else None
    )
    return _CompilerContext(
        players_df=df_players,
        fixtures_df=df_fixtures,
        perfs_df=df_perfs,
        clubs_df=df_clubs,
        reference_date=ref,
        availability_history=avail_hist,
        native_fixture_mins_map=native_fix_map,
        base_csv_map=base_csv_map,
        seed_perfs=seed_perfs,
        seed_players=seed_players,
    )


def _emit_compiler_output(
    *,
    receipt: Mapping[str, Any],
    compiled: CompiledMinutesResult,
    evidence_path: Path,
    out_path: Path,
    previous_compiled_digest: str | None,
    target_gw: int,
    horizon: int,
    planning_gws: list[int],
    targets: Mapping[str, Any],
    as_json: bool,
    receipt_verb: str,
) -> None:
    """Write compiled fixture CSV and print structured JSON or CLI summary."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(compiled.csv_text.encode("utf-8"))
    csv_changed = previous_compiled_digest != compiled.compiled_digest
    hard_dnp_count = sum(len(res["hard_dnp_exception"]) for res in receipt["resolutions"])

    if as_json:
        payload = {
            "mode": "deterministic_compiler",
            "evidence_file": str(evidence_path),
            "revision": int(receipt["revision"]),
            "target_gw": target_gw,
            "horizon": horizon,
            "planning_gws": planning_gws,
            "compiled_rows": len(compiled.fixture_minutes),
            "compiled_digest": compiled.compiled_digest,
            "previous_compiled_digest": previous_compiled_digest,
            "csv_changed": csv_changed,
            "input_digest": receipt["input_digest"],
            "evidence_digest": receipt["evidence_digest"],
            "resolution_digest": receipt["resolution_digest"],
            "rejected_observations_count": len(receipt["rejections"]),
            "hard_dnp_exceptions_count": hard_dnp_count,
            "squad_flagged": targets["squad_flagged"],
            "squad_rotation_risk": targets["squad_rotation_risk"],
            "market_flagged_by_tier": targets["market_flagged_by_tier"],
            "output_csv": str(out_path),
        }
        print(json.dumps(payload, indent=2, default=str))
        return

    print("\n" + "=" * 65)
    print(f"DETERMINISTIC MINUTES COMPILER (GW{target_gw}–GW{target_gw + horizon - 1}, rev={receipt['revision']})")
    print("=" * 65)
    print(f"  ✓ {receipt_verb} receipt: {evidence_path}")
    print(f"  ✓ Compiled {len(compiled.fixture_minutes)} fixture-grained rows (SHA-256: {compiled.compiled_digest[:16]}..., changed={csv_changed})")
    print(f"  ✓ Synthesized fixture-grained override saved to: {out_path}")
    print("=" * 65 + "\n")


def _compute_native_fixture_mins_map(
    proc: Path,
    target_gw: int,
    horizon: int,
) -> dict[tuple[int, int, int], float] | None:
    """Project Model Champion native per-fixture xMins for Deterministic Compiler & Shield scaling."""
    required = ("clubs.parquet", "gameweeks.parquet", "player_performances.parquet")
    if not all((proc / fname).exists() for fname in required):
        return None
    try:
        from features.builder import build_features, load_fit_history
        from models import get_model, resolve_model_or_champion

        feat = build_features(proc, target_gw, horizon=horizon)
        model = get_model(resolve_model_or_champion("champion"))
        hist = load_fit_history(proc, target_gw)
        fit_fn = getattr(model, "fit", None)
        if hist is not None and callable(fit_fn):
            fit_fn(hist)
        preds = model.predict(feat, horizon)
        out: dict[tuple[int, int, int], float] = {}
        for row in preds.to_dict("records"):
            fid = int(cast(Any, row["fixture_id"]))
            if fid > 0:
                out[(int(cast(Any, row["player_id"])), int(cast(Any, row["gameweek_id"])), fid)] = float(
                    cast(Any, row["projected_minutes"])
                )
        return out
    except Exception as exc:  # pragma: no cover - defensive fallback for incomplete dirs
        logger.warning("Native Champion projection failed during triage (%s); using healthy baseline fallback.", exc)
        return None


def _compute_native_mins_map(proc: Path, target_gw: int, horizon: int) -> dict[tuple[int, int], float] | None:
    """Project Model Champion native GW xMins for Soft Shield & Internal Baseline scaling."""
    fix_map = _compute_native_fixture_mins_map(proc, target_gw, horizon)
    if fix_map is None:
        return None
    gw_map: dict[tuple[int, int], float] = {}
    for (pid, gw, _fid), mins in fix_map.items():
        gw_map[(pid, gw)] = gw_map.get((pid, gw), 0.0) + float(mins)
    return gw_map


def main() -> None:
    parser = argparse.ArgumentParser(description="FPL Injury & Availability Triage")
    parser.add_argument("--target_gw", type=int, default=None, help="Target gameweek")
    parser.add_argument("--processed-dir", type=Path, help="Run-scoped planner input directory")
    parser.add_argument(
        "--horizon",
        type=int,
        default=DEFAULT_PLANNING_HORIZON,
        help=f"Planning horizon length (default {DEFAULT_PLANNING_HORIZON})",
    )
    parser.add_argument("--base-csv", type=str, default=None, help="Path to base external xMins CSV")
    parser.add_argument(
        "--set",
        action="append",
        dest="overrides",
        help="Player curve in format 'pid:gw_val,gw_val...' e.g. '12:0,30,65,85'",
    )
    parser.add_argument(
        "--set-gw", action="append", default=[], metavar="PID:GW:MINUTES",
        help="Override one player Gameweek without changing the other weeks (deprecated manual fallback)",
    )
    parser.add_argument(
        "--evidence-file",
        type=str,
        default=None,
        help="Path to Availability Evidence Receipt JSON for Deterministic Minutes Compiler",
    )
    parser.add_argument(
        "--observations-file",
        type=str,
        default=None,
        help="Path to closed-enum observations payload JSON to assemble Availability Evidence Receipt and compile minutes",
    )
    parser.add_argument(
        "--emit-evidence",
        type=str,
        default=None,
        help="Output path for assembled Availability Evidence Receipt JSON (default: data/planner/evidence_gw{gw}.json)",
    )
    parser.add_argument(
        "--source-registry",
        type=str,
        default=None,
        help="Optional path to versioned planner source registry JSON",
    )
    parser.add_argument(
        "--parent-evidence-file",
        type=str,
        default=None,
        help="Optional parent revision-0 receipt JSON when verifying a revision-1 receipt",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="data/planner/xmins_override.csv",
        help="Output CSV path for synthesized overrides",
    )
    parser.add_argument(
        "--audit-solution",
        type=str,
        default=None,
        help="Path to solution.json to audit solution-involved players",
    )
    parser.add_argument("--json", action="store_true", help="Output summary in JSON format")
    args = parser.parse_args()

    proc = args.processed_dir or resolve_operational_processed_dir(Path("."))

    if args.audit_solution:
        from features.injury_triage import audit_solution_players
        audit_res = audit_solution_players(
            proc,
            args.audit_solution,
            override_csv_path=args.output,
        )
        if args.json:
            print(json.dumps(audit_res, indent=2))
        else:
            print("\n" + "=" * 65)
            print("SOLUTION PLAYERS AUDIT (TRANSFERS & HELD FLAGGED ASSETS)")
            print("=" * 65)
            print("\n[TRANSFERS IN]")
            for p in audit_res["transfers_in"]:
                flag_str = f" [FLAGGED: {p['status']} - {p['news']}]" if p["is_flagged"] else " [CLEAN]"
                gws_str = ", ".join(f"GW{g}" for g in p["gameweeks"])
                print(f"  • {p['web_name']:14s} ({p['position']}, £{p['price']:.1f}m) in {gws_str}{flag_str}")
            print("\n[TRANSFERS OUT]")
            for p in audit_res["transfers_out"]:
                flag_str = f" [FLAGGED: {p['status']} - {p['news']}]" if p["is_flagged"] else " [CLEAN]"
                gws_str = ", ".join(f"GW{g}" for g in p["gameweeks"])
                print(f"  • {p['web_name']:14s} ({p['position']}, £{p['price']:.1f}m) out {gws_str}{flag_str}")
            print("\n[FREE HIT PICKS]")
            for p in audit_res["free_hit_picks"]:
                flag_str = f" [FLAGGED: {p['status']} - {p['news']}]" if p["is_flagged"] else " [CLEAN]"
                gws_str = ", ".join(f"GW{g}" for g in p["gameweeks"])
                print(f"  • {p['web_name']:14s} ({p['position']}, £{p['price']:.1f}m, {p['fh_role']}) in {gws_str}{flag_str}")
            print("\n[FLAGGED SQUAD MEMBERS HELD]")
            for p in audit_res["held_flagged"]:
                traj_str = ", ".join(f"GW{k}: {v}m" for k, v in p["override_xmins"].items()) if p["override_xmins"] else "Native Champion"
                print(f"  • {p['web_name']:14s} ({p['position']}, £{p['price']:.1f}m, status: {p['status']}) - {p['news']}")
                print(f"    Assigned Curve: {traj_str}")
            print("\n[UNFLAGGED HELD PLAYERS - ROTATION / MINUTES RISK]")
            for p in audit_res["held_rotation_risk"]:
                traj_str = ", ".join(f"GW{k}: {v}m" for k, v in p["override_xmins"].items()) if p["override_xmins"] else "Native Champion"
                print(f"  • {p['web_name']:14s} ({p['position']}, £{p['price']:.1f}m) - {p['trigger_details']}")
                print(f"    Assigned Curve: {traj_str}")
            print("=" * 65 + "\n")
        return
    gw_parquet = proc / "gameweeks.parquet"
    if not gw_parquet.exists():
        logger.error("Missing %s. Run refresh_data first.", gw_parquet)
        sys.exit(1)

    from solver.planning import resolve_default_target_gw
    target_gw = args.target_gw if args.target_gw is not None else resolve_default_target_gw(proc)

    horizon = args.horizon
    planning_gws = list(range(target_gw, target_gw + horizon))

    if args.observations_file and args.evidence_file:
        parser.error("--observations-file cannot be used alongside --evidence-file")
    if args.emit_evidence and not args.observations_file:
        parser.error("--emit-evidence requires --observations-file")
    if (args.evidence_file or args.observations_file) and (args.overrides or args.set_gw):
        parser.error("--set and --set-gw cannot be used alongside --evidence-file or --observations-file")

    # Parse targeted overrides from CLI e.g. "12:0,30,65,85"
    targeted_map: dict[tuple[int, int], float] = {}
    if args.overrides:
        for item in args.overrides:
            if ":" not in item:
                continue
            pid_str, vals_str = item.split(":", 1)
            try:
                pid = int(pid_str.strip())
                val_list = [float(v.strip()) for v in vals_str.split(",") if v.strip()]
                for gw, val in zip(planning_gws, val_list):
                    targeted_map[(pid, gw)] = val
            except ValueError as e:
                logger.warning("Failed to parse override '%s': %s", item, e)

    for item in args.set_gw:
        try:
            pid_text, gw_text, minutes_text = item.split(":")
            pid, gw, minutes = int(pid_text), int(gw_text), float(minutes_text)
        except ValueError:
            parser.error(f"Invalid --set-gw value: {item!r}")
        if pid <= 0 or gw not in planning_gws or not 0 <= minutes <= 270:
            parser.error(f"--set-gw requires a positive player ID, a planning Gameweek and 0–270 minutes: {item!r}")
        targeted_map[(pid, gw)] = minutes

    # Scouting Targets
    picks_path = proc / "user_picks.parquet"
    user_squad_ids: set[int] = set()
    if picks_path.exists():
        df_picks = pd.read_parquet(picks_path)
        user_squad_ids = set(df_picks["player_id"].astype(int))

    targets = select_scouting_targets(
        proc,
        user_squad_ids=user_squad_ids,
        top_per_tier=2,
        target_gw=target_gw,
        horizon=horizon,
        base_csv_path=args.base_csv,
    )

    out_path = Path(args.output)
    if args.observations_file or args.evidence_file:
        from features.minutes_compiler import CompilerInvariantError, compile_deterministic_minutes

        role_history: list[Mapping[str, Any]] | None = None
        if args.observations_file:
            obs_path = Path(args.observations_file)
            if not obs_path.exists():
                parser.error(f"Observations file not found: {obs_path}")
            ev_path = Path(args.emit_evidence) if args.emit_evidence else Path(f"data/planner/evidence_gw{target_gw}.json")
            receipt_verb = "Assembled"
        else:
            ev_path = Path(args.evidence_file)
            if not ev_path.exists():
                parser.error(f"Evidence file not found: {ev_path}")
            receipt_verb = "Verified"

        try:
            registry = load_source_registry(Path(args.source_registry) if args.source_registry else None)
            parent_receipt, parent_bytes = _load_parent_receipt(args.parent_evidence_file)
            ctx = _load_compiler_context(proc, target_gw, horizon, planning_gws, args.base_csv)

            if args.observations_file:
                payload_in = _load_observations_payload(
                    Path(args.observations_file),
                    allow_empty_reviews=parent_receipt is not None,
                )
                gw_df = pd.read_parquet(gw_parquet)
                deadline_at = _resolve_target_deadline_utc(gw_df, target_gw)
                raw_eval = payload_in.get("evaluated_at")
                evaluated_at = normalize_utc_timestamp(
                    str(raw_eval) if raw_eval is not None else datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
                )
                review_list: list[Mapping[str, Any]]
                if parent_receipt is not None:
                    season = str(payload_in.get("season") or parent_receipt["season"])
                    if season != parent_receipt["season"]:
                        raise EvidenceValidationError("revision=1 cannot alter frozen season")
                    if parse_utc_timestamp(evaluated_at) < parse_utc_timestamp(str(parent_receipt["evaluated_at"])):
                        raise EvidenceValidationError("revision=1 cannot backdate evaluated_at before parent")
                    review_list, raw_obs = _merge_revision1_inputs(
                        parent_receipt,
                        payload_in,
                        target_gw=target_gw,
                        horizon=horizon,
                    )
                    revision = 1
                else:
                    season = str(payload_in.get("season") or _infer_season_from_gameweeks(gw_df))
                    review_list = [
                        {
                            "player_id": int(item["player_id"]),
                            "search": str(item["search"]),
                            "added_for": str(item.get("added_for", "initial")),
                        }
                        for item in payload_in["review_list"]
                    ]
                    raw_obs = list(payload_in["observations"])
                    revision = 0

                role_history = payload_in.get("role_history")
                receipt = build_receipt(
                    season=season,
                    target_gw=target_gw,
                    horizon=horizon,
                    evaluated_at=evaluated_at,
                    deadline_at=deadline_at,
                    players_df=ctx.players_df,
                    fixtures_df=ctx.fixtures_df,
                    clubs_df=ctx.clubs_df,
                    review_list=review_list,
                    raw_observations=raw_obs,
                    registry=registry,
                    role_history=role_history,
                    revision=revision,
                    parent_receipt=parent_receipt,
                    parent_receipt_bytes=parent_bytes,
                )
            else:
                receipt = load_receipt_json(ev_path)

            previous_compiled_digest = hashlib.sha256(out_path.read_bytes()).hexdigest() if out_path.is_file() else None
            compiled = compile_deterministic_minutes(
                receipt=receipt,
                players_df=ctx.players_df,
                fixtures_df=ctx.fixtures_df,
                perfs_df=ctx.perfs_df,
                clubs_df=ctx.clubs_df,
                target_gw=target_gw,
                horizon=horizon,
                base_csv_map=ctx.base_csv_map,
                native_fixture_mins_map=ctx.native_fixture_mins_map,
                reference_date=ctx.reference_date,
                availability_history=ctx.availability_history,
                seed_perfs=ctx.seed_perfs,
                seed_players=ctx.seed_players,
                role_history=role_history,
                parent_receipt=parent_receipt,
                parent_receipt_bytes=parent_bytes,
                registry=registry,
                verify=True,
            )
        except (EvidenceValidationError, CompilerInvariantError, FileNotFoundError, ValueError) as exc:
            parser.error(str(exc))

        if args.observations_file:
            ev_path.parent.mkdir(parents=True, exist_ok=True)
            ev_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        _emit_compiler_output(
            receipt=receipt,
            compiled=compiled,
            evidence_path=ev_path,
            out_path=out_path,
            previous_compiled_digest=previous_compiled_digest,
            target_gw=target_gw,
            horizon=horizon,
            planning_gws=planning_gws,
            targets=targets,
            as_json=args.json,
            receipt_verb=receipt_verb,
        )
        return

    if targeted_map:
        logger.warning("--set and --set-gw are deprecated manual fallbacks; prefer --evidence-file.")
        try:
            validate_legacy_targeted_overrides(proc, target_gw=target_gw, horizon=horizon, targeted_map=targeted_map)
        except ValueError as exc:
            parser.error(str(exc))

    native_mins_map = _compute_native_mins_map(proc, target_gw=target_gw, horizon=horizon)

    # 1. Soft Empirical Broad Pool Shield
    shield = build_broad_pool_shield(
        proc,
        target_gw=target_gw,
        horizon=horizon,
        native_mins_map=native_mins_map,
        filter_depressed_only=args.base_csv is None,
    )
    unique_shield_pids = {pid for (pid, _gw) in shield.keys()}

    # 3. Synthesize override CSV
    from features.builder import _archive_processed_dir

    seed_dir = _archive_processed_dir(proc, None)
    saved_path = synthesize_xmins_override(
        processed_dir=proc,
        target_gw=target_gw,
        horizon=horizon,
        targeted_overrides=targeted_map,
        base_csv_path=args.base_csv,
        output_path=out_path,
        include_broad_pool_shield=True,
        native_mins_map=native_mins_map,
        seed_processed_dir=seed_dir,
    )

    if args.json:
        payload = {
            "mode": "broad_pool_shield_fallback",
            "target_gw": target_gw,
            "horizon": horizon,
            "planning_gws": planning_gws,
            "shielded_players_count": len(unique_shield_pids),
            "squad_flagged": targets["squad_flagged"],
            "squad_rotation_risk": targets["squad_rotation_risk"],
            "market_flagged_by_tier": targets["market_flagged_by_tier"],
            "targeted_overrides_applied": len(targeted_map),
            "output_csv": str(saved_path),
        }
        print(json.dumps(payload, indent=2, default=str))
        return

    # User-facing summary table
    print("\n" + "=" * 65)
    print(f"INJURY & AVAILABILITY TRIAGE (GW{target_gw}–GW{target_gw + horizon - 1})")
    print("  [FALLBACK] No valid --evidence-file supplied; using existing baseline and Broad Pool Shield.")
    print("=" * 65)

    print("\n[YOUR SQUAD - FLAGGED PLAYERS]")
    if targets["squad_flagged"]:
        for p in targets["squad_flagged"]:
            ret_str = f"Expected back: {p['parsed_return_date']}" if p['parsed_return_date'] else "Unknown return"
            print(f"  • {p['web_name']:14s} (ID: {p['id']:3d}, £{p['price']:.1f}m, status: {p['status']}) - {p['news']}")
            print(f"    -> Triage: {ret_str}")
    else:
        print("  None. All squad players are currently unflagged.")

    print("\n[YOUR SQUAD - UNFLAGGED ROTATION / MINUTES RISK]")
    if targets["squad_rotation_risk"]:
        for p in targets["squad_rotation_risk"]:
            trig_str = ", ".join(p["triggers"])
            print(
                f"  • {p['web_name']:14s} (ID: {p['id']:3d}, £{p['price']:.1f}m) "
                f"- triggers: [{trig_str}] | last_gw={p['last_gw_minutes']}m, "
                f"ext_gw{target_gw}={p['target_gw_external_xmins']}"
            )
    else:
        print("  None. All unflagged squad players look nailed.")

    print("\n[KEY MARKET TARGETS - FLAGGED BY PRICE TIER]")
    for tier, p_list in targets["market_flagged_by_tier"].items():
        if p_list:
            items_str = ", ".join([f"{p['web_name']} (£{p['price']:.1f}m, {p['status']})" for p in p_list])
            print(f"  • {tier:12s}: {items_str}")

    print("\n[SOFT EMPIRICAL BROAD POOL SHIELD & INTERNAL MINUTES BASELINE]")
    print(f"  ✓ {len(unique_shield_pids)} flagged players shielded (Soft Empirical Shield curves + 0m pre-return).")
    if args.base_csv is None:
        print("  ✓ Internal M1 GKP baseline enabled (outfielders retain Native Champion state probabilities).")
    print(f"  ✓ Synthesized override file saved to: {saved_path}")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
