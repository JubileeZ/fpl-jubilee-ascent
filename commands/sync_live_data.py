"""CLI entrypoint for shared Official snapshot freshness, hydration, allowlist, and audit summary (2A–2C)."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from backtesting.season_rules import load_season_lifecycle
from features.live_review_audit import SessionAuditStore
from features.live_snapshot import ConsumerKind, atomic_write_json, ensure_utc, evaluate_freshness
from features.live_sync import HydrationResult, PendingObservationOutbox, hydrate_device_inputs, validate_live_branch_paths
from features.season_archive import OFFICIAL_PROCESSED_FILES

ROOT = Path(__file__).resolve().parents[1]


def hydrate_planner_inputs(
    *, now: datetime, cache_root: Path, outbox: PendingObservationOutbox,
    season: str, remote_root: Path | None = None, offline: bool = False,
) -> HydrationResult:
    """Shallow-fetch the data branch without writing to the checkout or remote."""
    if remote_root is not None or offline:
        return hydrate_device_inputs(remote_root, cache_root, active_season=season, now_utc=now,
                                     online=not offline, pending_outbox=outbox)
    cache_root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="live-data-", dir=cache_root) as staging:
        checkout = Path(staging) / "checkout"
        try:
            origin = subprocess.run(["git", "remote", "get-url", "origin"], cwd=ROOT, check=True,
                                    capture_output=True, text=True, timeout=5).stdout.strip()
            subprocess.run(["git", "-c", "credential.interactive=never", "clone", "--quiet", "--depth=1",
                            "--single-branch", "--branch", "live-football-data", "--", origin, str(checkout)],
                           cwd=ROOT, check=True, capture_output=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            checkout = None
        return hydrate_device_inputs(checkout, cache_root, active_season=season, now_utc=now,
                                     online=True, pending_outbox=outbox)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_fresh = sub.add_parser("check-freshness", help="Check consumer freshness TTL and overdue flags")
    p_fresh.add_argument("--pointer", type=Path, required=True)
    p_fresh.add_argument(
        "--consumer",
        choices=("site_scheduled", "site_push", "site_replay", "site_force_fetch", "planner"),
        default="planner",
    )
    p_fresh.add_argument("--next-deadline-utc", default=None)
    p_fresh.add_argument("--last-site-published-at", default=None)

    p_hydrate = sub.add_parser("hydrate", help="Hydrate validated public inputs and emit Hydration Digest")
    p_hydrate.add_argument("--remote-root", type=Path, default=None)
    p_hydrate.add_argument("--cache-root", type=Path, default=ROOT / ".tmp" / "live_cache")
    p_hydrate.add_argument("--outbox-dir", type=Path, default=ROOT / "data" / "planner" / "pending_observations")
    p_hydrate.add_argument("--season", default=None)
    p_hydrate.add_argument("--offline", action="store_true")
    p_hydrate.add_argument("--planner-dir", type=Path, help="Stage fresh Official tables with local squad in a new run directory")

    p_allow = sub.add_parser("check-allowlist", help="Verify paths belong to live-football-data allowlist")
    p_allow.add_argument("paths", nargs="+")

    p_audit = sub.add_parser("record-audit", help="Preserve completed planner receipt, CSV and solve locally")
    p_audit.add_argument("--scouting-report", type=Path, required=True)
    p_audit.add_argument("--receipt", type=Path, required=True)
    p_audit.add_argument("--override-csv", type=Path, required=True)
    p_audit.add_argument("--solution", type=Path)
    p_audit.add_argument("--solve-proof", type=Path)
    p_audit.add_argument("--audit-root", type=Path, default=ROOT / "data" / "planner" / "audit")

    p_rollback = sub.add_parser("restore-rev0", help="Export preserved revision-zero artifacts")
    p_rollback.add_argument("--gw", type=int, required=True, choices=range(1, 39), metavar="GW")
    p_rollback.add_argument("--output-dir", type=Path, required=True)
    p_rollback.add_argument("--scouting-report", type=Path, help="Select a particular planner session")
    p_rollback.add_argument("--session-id", help="Session ID printed by record-audit")
    p_rollback.add_argument("--audit-root", type=Path, default=ROOT / "data" / "planner" / "audit")

    args = parser.parse_args(argv)
    now = datetime.now(UTC)

    if args.command == "record-audit":
        report_bytes = args.scouting_report.read_bytes()
        report = json.loads(report_bytes)
        receipt_bytes = args.receipt.read_bytes()
        receipt = json.loads(receipt_bytes)
        gw = int(report["target_gw"])
        if not 1 <= gw <= 38 or receipt.get("target_gw") != gw:
            parser.error("Scouting report and receipt must refer to the same valid Gameweek")
        session_id = hashlib.sha256(report_bytes).hexdigest()
        store = SessionAuditStore(args.audit_root, gw, session_id=session_id)
        solution_bytes = args.solution.read_bytes() if args.solution else None
        solution = json.loads(solution_bytes) if solution_bytes is not None else None
        csv_bytes = args.override_csv.read_bytes()
        if (args.solve_proof is None) != (solution_bytes is None):
            parser.error("Supply --solution and --solve-proof together")
        if args.solve_proof is not None:
            if solution_bytes is None:
                parser.error("--solve-proof requires --solution")
            proof = json.loads(args.solve_proof.read_bytes())
            expected = {"target_gw": gw, "override_csv_sha256": hashlib.sha256(csv_bytes).hexdigest(),
                        "solution_sha256": hashlib.sha256(solution_bytes).hexdigest()}
            if proof != expected:
                parser.error("Audit inputs do not match the completed solve")
        artifacts = {"receipt_bytes": receipt_bytes, "override_csv_text": csv_bytes.decode("utf-8")}
        revision = receipt.get("revision")
        if revision == 0 and solution is not None:
            queue = report.get("v2", {})
            protected = {row["player_id"] for row in queue.get("rows", []) if row.get("protected_reasons")}
            unresolved = set(queue.get("unresolved_protected_ids", []))
            unresolved.update(row["player_id"] for row in queue.get("rows", [])
                              if row["player_id"] in protected and row.get("paired_review_deferred"))
            reviewed = {row["player_id"] for row in receipt.get("reviews", [])
                        if row.get("search") == "complete" and row.get("outcome") != "unresolved"}
            unresolved.update(protected - reviewed)
            result = store.record_rev0(
                **artifacts, queue_policy=report["queue_policy"], hydration_digest=report.get("hydration_digest", {}),
                unresolved_protected_ids=sorted(unresolved),
                solve_payload=solution,
                blinded_audit=report.get("blinded_audit"),
            )
        elif revision == 1:
            preserved = store.rollback_to_rev0()
            if receipt.get("parent_digest") != hashlib.sha256(preserved["receipt_bytes"]).hexdigest():
                parser.error("Revision one does not match the preserved revision-zero receipt")
            changed = csv_bytes != preserved["override_csv"].encode("utf-8")
            if changed != (solution is not None):
                parser.error("Supply a new solution exactly when revision one changes the CSV")
            result = store.record_rev1(**artifacts, solve_payload=solution)
        else:
            parser.error("Revision zero requires a solution, or provide a revision-one receipt")
        print(json.dumps({"audit_path": str(store.audit_path), "session_id": session_id, **result}, indent=2))
        return 0

    if args.command == "restore-rev0":
        session_id = hashlib.sha256(args.scouting_report.read_bytes()).hexdigest() if args.scouting_report else args.session_id
        restored = SessionAuditStore(args.audit_root, args.gw, session_id=session_id).rollback_to_rev0()
        args.output_dir.mkdir(parents=True, exist_ok=False)
        (args.output_dir / "receipt.json").write_bytes(restored["receipt_bytes"])
        (args.output_dir / "xmins_override.csv").write_bytes(restored["override_csv"].encode("utf-8"))
        atomic_write_json(args.output_dir / "solve.json", restored["solve"])
        return 0

    if args.command == "check-freshness":
        pointer = json.loads(args.pointer.read_text(encoding="utf-8")) if args.pointer.is_file() else None
        consumer: ConsumerKind = args.consumer
        decision = evaluate_freshness(
            pointer,
            consumer=consumer,
            now_utc=now,
            next_deadline_utc=ensure_utc(args.next_deadline_utc) if args.next_deadline_utc else None,
            last_site_published_at=ensure_utc(args.last_site_published_at) if args.last_site_published_at else None,
        )
        print(json.dumps(asdict(decision), indent=2))
        return 0

    if args.command == "hydrate":
        season = args.season or load_season_lifecycle().season_for_role("active_validation")
        outbox = PendingObservationOutbox(args.outbox_dir)
        result = hydrate_planner_inputs(
            now=now, cache_root=args.cache_root, outbox=outbox, season=season,
            remote_root=args.remote_root, offline=args.offline,
        )
        processed_dir = None
        snapshot_id = result.digest.official_snapshot_id
        if args.planner_dir is not None and snapshot_id is not None and result.digest.hydration_status == "fresh":
            snapshot = args.cache_root / season / "official" / "snapshots" / snapshot_id
            args.planner_dir.mkdir(parents=True)
            for name in sorted(OFFICIAL_PROCESSED_FILES):
                shutil.copyfile(snapshot / name, args.planner_dir / name)
            for name in ("user_picks.parquet", "user_state.parquet", "user_chips.parquet", "availability_history.parquet"):
                source = ROOT / "data" / "processed" / name
                if source.is_file():
                    shutil.copyfile(source, args.planner_dir / name)
            atomic_write_json(args.planner_dir / "planner_hydration.json", asdict(result))
            processed_dir = str(args.planner_dir)
        print(json.dumps({"digest": asdict(result.digest), "warnings": result.warnings,
                          "processed_dir": processed_dir}, indent=2))
        return 0

    violations = validate_live_branch_paths(args.paths)
    print(json.dumps({"ok": not violations, "violations": violations}, indent=2))
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
