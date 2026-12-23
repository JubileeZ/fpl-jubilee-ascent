"""CLI entrypoint for shared Official snapshot freshness, hydration, allowlist, and audit summary (2A–2C)."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import UTC, datetime
import json
from pathlib import Path

from backtesting.season_rules import load_season_lifecycle
from features.live_snapshot import ConsumerKind, ensure_utc, evaluate_freshness
from features.live_sync import PendingObservationOutbox, hydrate_device_inputs, validate_live_branch_paths

ROOT = Path(__file__).resolve().parents[1]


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

    p_allow = sub.add_parser("check-allowlist", help="Verify paths belong to live-football-data allowlist")
    p_allow.add_argument("paths", nargs="+")

    args = parser.parse_args(argv)
    now = datetime.now(UTC)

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
        result = hydrate_device_inputs(
            args.remote_root,
            args.cache_root,
            active_season=season,
            now_utc=now,
            online=not args.offline,
            pending_outbox=outbox,
        )
        print(json.dumps({"digest": asdict(result.digest), "warnings": result.warnings}, indent=2))
        return 0

    violations = validate_live_branch_paths(args.paths)
    print(json.dumps({"ok": not violations, "violations": violations}, indent=2))
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
