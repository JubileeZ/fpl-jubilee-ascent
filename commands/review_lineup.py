"""Build and replay evidence for a fixed-squad FPL deadline review."""

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from clients.env_loader import configure_utf8_stdio
from commands.run_model import generate_model_projections
from features.expected_role_prior import LIVE_SEASON
from models import resolve_model_or_champion
from projections.exporter import export_projections
from projections.lineup_review_form import build_form_evidence
from projections.lineup_review_scoring import score_review

ROOT = Path(__file__).resolve().parents[1]


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def authenticated_squad(raw: Path, processed: Path, started: datetime) -> tuple[list[int], dict, str | None, str, int]:
    profile = raw / "me.json"
    entry = read_json(profile)["player"]["entry"]
    team_path = raw / f"my_team_{int(entry)}.json"
    picks_path = processed / "user_picks.parquet"
    for path in (profile, team_path, picks_path):
        if path.stat().st_mtime < started.timestamp():
            raise ValueError("Refresh did not produce fresh authenticated squad data")
    team = read_json(team_path)
    picks = sorted(team["picks"], key=lambda pick: pick["position"])
    if [pick["position"] for pick in picks] != list(range(1, 16)):
        raise ValueError("Authenticated picks do not have 15 distinct lineup positions")
    ids = [int(pick["element"]) for pick in picks]
    cached = pd.read_parquet(picks_path).sort_values("lineup_index")
    if cached["player_id"].tolist() != ids or set(cached["entry_id"]) != {entry}:
        raise ValueError("Authenticated and processed squad picks differ")
    baseline = {"lineup_ids": ids[:11], "bench_ids": ids[11:]}
    for key in ("captain", "vice_captain"):
        selected = [pick["element"] for pick in picks if pick.get(f"is_{key}")]
        if key == "captain" and not selected:
            selected = [pick["element"] for pick in picks if pick.get("multiplier") in (2, 3)]
        if len(selected) != 1:
            raise ValueError("Authenticated lineup has invalid captaincy assignments")
        baseline["captain_id" if key == "captain" else "vice_id"] = selected[0]
    chip = next(
        (chip["name"] for chip in team.get("chips", [])
         if "active" in (chip.get("status"), chip.get("status_for_entry"))),
        None,
    )
    pulled = datetime.fromtimestamp(team_path.stat().st_mtime, UTC).isoformat()
    return ids, baseline, chip, pulled, int(cached["gameweek_id"].iloc[0])


def planner_squad(solution: dict, gw: int) -> list[int]:
    opening = solution["weeks"][0]
    if opening["gw"] != gw or opening.get("chip") in ("FH", "freehit"):
        raise ValueError("Supply verified squad IDs for a later planner week or a modeled Free Hit")
    return sorted(
        (set(opening["squad_ids"]) - {move["id"] for move in opening["buy"]})
        | {move["id"] for move in opening["sell"]}
    )


def verify_planner_run(
    run: Path, solution: dict, players: pd.DataFrame, gameweeks: pd.DataFrame, gw: int, squad: list[int],
) -> None:
    if gw not in {week["gw"] for week in solution["weeks"]}:
        raise ValueError("The target Gameweek is outside the saved planner horizon")
    dates = pd.read_parquet(run / "gameweeks.parquet").set_index("id")
    for check_gw in {1, gw}:
        if pd.Timestamp(dates.at[check_gw, "deadline_time"]) != gameweeks.at[check_gw, "deadline_time"]:
            raise ValueError("Planner and processed season or Gameweek deadlines differ")
    lookup = pd.read_parquet(run / "players.parquet").set_index("id")
    if not lookup.index.is_unique or not set(squad) <= set(lookup.index):
        raise ValueError("Planner lookup is missing squad players or has duplicate IDs")
    identity_columns = ["position_id"]
    if "code" in lookup and "code" in players:
        identity_columns.append("code")
    if not lookup.loc[squad, identity_columns].eq(players.loc[squad, identity_columns]).all().all():
        raise ValueError("Planner lookup does not match the processed season's players")


def replay_evidence(record: dict, recommendation: dict | None) -> dict:
    if record.get("schema_version") != 1:
        raise ValueError("Unsupported lineup evidence schema")
    gw = record["target_gw"]
    previous = record["scoring"]
    if previous is None:
        raise ValueError("Incomplete forecast evidence has no scores to replay")
    frame = pd.DataFrame(previous["player_inputs"]).set_index("player_id").rename(columns={
        "position_id": "element_type", "xp": f"{gw}_Pts", "xmins": f"{gw}_xMins", "p_dnp": f"{gw}_p_dnp",
    })
    if "forecast_p_dnp" in frame:
        frame[f"{gw}_p_dnp"] = frame["forecast_p_dnp"]
    elif "dnp_source" in frame:
        frame.loc[frame["dnp_source"] == "xmins", f"{gw}_p_dnp"] = float("nan")
    if "web_name" not in frame:
        frame["web_name"] = frame.index.astype(str)
    selected = recommendation if recommendation is not None else previous.get("combined")
    record["scoring"] = score_review(frame, frame.index.tolist(), gw, previous["baseline"], previous["chip"], selected)
    return record


def add_blank_players(projections: pd.DataFrame, players: pd.DataFrame, fixtures: pd.DataFrame, ids: list[int], gw: int) -> pd.DataFrame:
    """Synthesize zero forecasts only for players with no scheduled club fixture."""
    scheduled = fixtures.loc[fixtures["gameweek_id"] == gw]
    if scheduled.empty:
        return projections
    playing_clubs = set(scheduled["home_club_id"]) | set(scheduled["away_club_id"])
    blank = [pid for pid in ids if players.at[pid, "club_id"] not in playing_clubs]
    projections = projections.reindex(projections.index.union(blank))
    for column, value in ((f"{gw}_Pts", 0.0), (f"{gw}_xMins", 0.0), (f"{gw}_p_dnp", 1.0)):
        if column not in projections:
            projections[column] = None
        projections.loc[blank, column] = projections.loc[blank, column].fillna(value)
    return projections


def build_evidence(args: argparse.Namespace, recommendation: dict | None) -> dict:
    processed = args.processed_dir
    now = datetime.now(UTC)
    if args.squad is None and args.planner_run is None:
        if processed.resolve() != (ROOT / "data" / "processed").resolve():
            raise ValueError("Authenticated refresh requires the default processed directory")
        if args.baseline or args.chip:
            raise ValueError("Authenticated mode uses the saved lineup and active chip")
        preflight = pd.read_parquet(processed / "gameweeks.parquet") if (processed / "gameweeks.parquet").exists() else None
        if args.target_gw and preflight is not None:
            requested = preflight.loc[preflight["id"] == args.target_gw, "deadline_time"]
            open_weeks = preflight.loc[pd.to_datetime(preflight["deadline_time"], utc=True) > now, "id"]
            if len(requested) != 1 or open_weeks.empty or args.target_gw != int(open_weeks.min()):
                raise ValueError("Authenticated reviews require the first open Gameweek")
        subprocess.run([sys.executable, "-m", "commands.refresh_data"], cwd=ROOT, check=True, stdout=sys.stderr)
        ids, baseline, chip, pulled, processed_gw = authenticated_squad(ROOT / "data" / "raw", processed, now)
        squad_source = "authenticated"
    else:
        baseline = read_json(args.baseline) if args.baseline else None
        chip, pulled, processed_gw = args.chip, None, None
        ids = args.squad
        squad_source = "supplied" if ids is not None else "planner_pre_transfer"

    gameweeks = pd.read_parquet(processed / "gameweeks.parquet")
    gameweeks["deadline_time"] = pd.to_datetime(gameweeks["deadline_time"], utc=True)
    opening_year = gameweeks.set_index("id").at[1, "deadline_time"].year
    if args.season != f"{opening_year}-{(opening_year + 1) % 100:02}":
        raise ValueError("Requested season does not match the processed Gameweek table")
    checked_at = datetime.now(UTC)
    open_weeks = gameweeks.loc[gameweeks["deadline_time"] > checked_at]
    next_gw = int(open_weeks["id"].min()) if not open_weeks.empty else None
    gw = args.target_gw if args.target_gw is not None else next_gw
    if gw is None:
        raise ValueError("No open deadline. Supply a Gameweek and pre-deadline evidence.")
    deadline = gameweeks.set_index("id").at[gw, "deadline_time"]
    if pd.isna(deadline):
        raise ValueError("Target Gameweek has no verified deadline")
    retrospective = deadline <= checked_at
    if squad_source == "authenticated" and gw != next_gw:
        raise ValueError("The authenticated lineup establishes only the first open Gameweek")
    if retrospective and not args.forecast_file and not args.planner_run:
        raise ValueError("Locked deadlines require a saved pre-deadline forecast")

    solution = read_json(args.planner_run / "solution.json") if args.planner_run else {}
    if ids is None:
        ids = planner_squad(solution, gw)
    players = pd.read_parquet(processed / "players.parquet").set_index("id")
    if len(ids) != 15 or len(set(ids)) != 15 or not set(ids) <= set(players.index):
        raise ValueError("Provide 15 distinct player IDs from this season")
    if players.loc[ids, "position_id"].value_counts().to_dict() != {1: 2, 2: 5, 3: 5, 4: 3}:
        raise ValueError("Squad must contain 2 goalkeepers, 5 defenders, 5 midfielders and 3 forwards")
    if args.planner_run:
        verify_planner_run(args.planner_run, solution, players, gameweeks.set_index("id"), gw, ids)
    with TemporaryDirectory() as directory:
        if args.forecast_file:
            forecast_path = args.forecast_file
            model = args.forecast_model
            forecast_at = args.forecast_at
        elif args.planner_run:
            fixtures = pd.read_parquet(args.planner_run / "fixture_projections.parquet")
            forecast_path = Path(directory) / "planner.csv"
            export_projections(fixtures, players.reset_index(), pd.read_parquet(processed / "clubs.parquet"), forecast_path)
            evidence_path = args.planner_run / f"evidence_gw{solution['weeks'][0]['gw']}.json"
            model = solution["meta"].get("champion")
            forecast_at = args.forecast_at or (read_json(evidence_path).get("evaluated_at") if evidence_path.exists() else None)
        else:
            model = resolve_model_or_champion("champion")
            forecast_path = generate_model_projections(model, gw, 1, output_dir=Path(directory), processed_dir=processed)
            forecast_at = datetime.now(UTC).isoformat()
        if not forecast_at:
            raise ValueError("A saved forecast needs a verified pre-deadline timestamp")
        stamp = pd.Timestamp(forecast_at)
        if pd.isna(stamp) or stamp.tzinfo is None or stamp >= deadline or stamp > datetime.now(UTC):
            raise ValueError("Forecast timestamp must include a time zone and precede the target deadline and review")
        projections = pd.read_csv(forecast_path).set_index("ID")
    if not retrospective:
        fixtures = pd.read_parquet(processed / "fixtures.parquet")
        projections = add_blank_players(projections, players, fixtures, ids, gw)
    roster_columns = players.loc[:, ["position_id", "web_name"]]
    projections = projections.join(roster_columns.rename(columns={"position_id": "element_type"}))
    if not projections.index.is_unique:
        raise ValueError("Forecast contains duplicate player IDs")
    score_columns = [f"{gw}_Pts", f"{gw}_xMins"]
    coverage = projections.reindex(index=sorted(ids), columns=score_columns)
    missing_forecasts = coverage.index[coverage.isna().any(axis=1)].tolist()
    scoring = None if missing_forecasts else score_review(projections, ids, gw, baseline, chip, recommendation)
    player_fields = ("web_name", "position_id") if retrospective else (
        "web_name", "club_id", "position_id", "status", "chance_of_playing_next_round",
        "news", "news_added", "corners_and_indirect_freekicks_order", "direct_freekicks_order", "penalties_order",
    )
    roster = players.loc[sorted(ids), list(player_fields)].reset_index()
    return {
        "schema_version": 1,
        "season": args.season,
        "target_gw": gw,
        "deadline": deadline.isoformat(),
        "retrospective": retrospective,
        "squad_source": squad_source,
        "baseline_source": squad_source if squad_source == "authenticated" else ("supplied" if baseline else None),
        "saved_setup": baseline,
        "active_chip": chip,
        "squad_pulled_at": pulled,
        "processed_squad_gw": processed_gw,
        "sources": {
            "official_players": "https://fantasy.premierleague.com/api/bootstrap-static/",
            "official_fixtures": "https://fantasy.premierleague.com/api/fixtures/",
        },
        "forecast": {
            "model": model, "timestamp": forecast_at, "input_revision": args.forecast_revision,
            "generator_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "minutes_source": "supplied" if args.forecast_file else ("planner" if args.planner_run else "native_champion"),
        },
        "roster": json.loads(roster.to_json(orient="records")),
        "form": build_form_evidence(
            processed, ids, gw, deadline.isoformat(),
            current_clubs=None if retrospective else players.loc[ids, "club_id"].to_dict(),
        ),
        "scoring": scoring,
        "missing_forecast_ids": missing_forecasts,
        "partial_forecast": (
            coverage.astype(object).where(coverage.notna(), None).reset_index().to_dict(orient="records")
            if missing_forecasts else None
        ),
    }


def main(argv: list[str] | None = None) -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-gw", type=int, choices=range(1, 39))
    parser.add_argument("--season", default=LIVE_SEASON)
    parser.add_argument("--processed-dir", type=Path, default=ROOT / "data" / "processed")
    parser.add_argument("--squad", type=int, nargs=15, metavar="ID")
    parser.add_argument("--planner-run", type=Path)
    parser.add_argument("--baseline", type=Path, help="Saved assignment JSON for supplied squad")
    parser.add_argument("--chip", help="Active chip for supplied squad")
    parser.add_argument("--forecast-file", type=Path, help="Saved solver projection CSV")
    parser.add_argument("--forecast-at", help="Forecast UTC timestamp with offset")
    parser.add_argument("--forecast-model")
    parser.add_argument("--forecast-revision")
    parser.add_argument("--recommendation", type=Path, help="Optional updated assignment JSON to score")
    parser.add_argument("--replay", type=Path, help="Recompute scores using frozen evidence JSON")
    parser.add_argument("--output", type=Path, help="Also save a new local evidence JSON")
    args = parser.parse_args(argv)
    try:
        if args.forecast_file and args.planner_run:
            raise ValueError("Use one forecast source per review")
        recommendation = read_json(args.recommendation) if args.recommendation else None
        evidence = (
            replay_evidence(read_json(args.replay), recommendation)
            if args.replay else build_evidence(args, recommendation)
        )
        rendered = json.dumps(evidence, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as output:
                output.write(rendered)
        print(rendered, end="")
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
