import json
import logging
import pandas as pd
from pathlib import Path
from typing import Optional

from clients.fpl_api import is_purchase_eligible
from features.contracts import assert_operational_processed_dir
from solver.planning import CHIP_SET_1_END, chip_set_from_row, chip_status_from_row, normalize_chip_key

logger = logging.getLogger(__name__)

CHALLENGE_PERF_COLS: list[str] = [
    "total_shots",
    "shots_on_target",
    "attempts_obox",
    "total_headed_attempts",
    "outside_box_goals",
    "big_chances_scored",
    "big_chances_created",
    "key_passes",
    "dribbles",
    "open_play_crosses",
    "winning_goals",
    "penalties_won",
    "fouls_won",
    "attempted_passes",
    "completed_passes",
    "pass_percentage_90",
    "clearances_blocks_interceptions",
    "tackles",
    "successful_tackles",
    "interceptions",
    "recoveries",
    "fouls",
    "substitutions_off",
    "team_win",
    "team_draw",
    "team_loss",
]


def load_json(path: Path) -> Optional[dict]:
    if not path.exists():
        return None
    try:
        with open(path, "r") as f:
            return json.load(f)
    except Exception as e:
        logger.warning(f"Error loading {path}: {e}")
        return None


def _load_challenge_performances(input_dir: Path, main_elements: list[dict]) -> pd.DataFrame:
    """Load Official FPL Challenge element summaries mapped to Main FPL player_id via immutable code."""
    ch_bootstrap = load_json(input_dir / "challenge_bootstrap_static.json")
    ch_elements = ch_bootstrap.get("elements", []) if isinstance(ch_bootstrap, dict) else []
    if not ch_elements:
        return pd.DataFrame()

    code_to_main_id = {
        int(el["code"]): int(el["id"])
        for el in main_elements
        if el.get("code") is not None and el.get("id") is not None
    }
    challenge_to_main_id = {
        int(el["id"]): code_to_main_id[int(el["code"])]
        for el in ch_elements
        if el.get("code") is not None and el.get("id") is not None and int(el["code"]) in code_to_main_id
    }
    if not challenge_to_main_id:
        return pd.DataFrame()

    summary_files = sorted(
        [
            sf
            for sf in input_dir.glob("challenge_element_summary_*.json")
            if sf.stem.removeprefix("challenge_element_summary_").isdigit()
            and int(sf.stem.removeprefix("challenge_element_summary_")) in challenge_to_main_id
        ],
        key=lambda sf: int(sf.stem.removeprefix("challenge_element_summary_")),
    )
    rows: list[dict] = []
    for sf in summary_files:
        cid = int(sf.stem.removeprefix("challenge_element_summary_"))
        main_pid = challenge_to_main_id[cid]
        summary_data = load_json(sf)
        if not isinstance(summary_data, dict):
            continue
        for perf in summary_data.get("history", []):
            fixture_id = perf.get("fixture")
            if fixture_id is None:
                continue
            row: dict = {"player_id": main_pid, "fixture_id": int(fixture_id)}
            for col in CHALLENGE_PERF_COLS:
                if col in perf:
                    row[col] = perf[col]
            rows.append(row)

    if not rows:
        return pd.DataFrame()
    df_ch = pd.DataFrame(rows)
    present_cols = [c for c in CHALLENGE_PERF_COLS if c in df_ch.columns]
    df_ch = df_ch[["player_id", "fixture_id", *present_cols]]
    return df_ch.drop_duplicates(subset=["player_id", "fixture_id"], keep="last").reset_index(drop=True)

def reconstruct_free_transfers(
    current_events: list[dict],
    chip_events: dict[int, str],
) -> int:
    """Replay settled gameweek transfers and WC/FH chips to compute pre-deadline FT bank."""
    ft_acc = 1
    for ev in current_events:
        ev_id = int(ev.get("event") or 0)
        if chip_events.get(ev_id) in ("wildcard", "freehit"):
            ft_acc = max(1, min(5, ft_acc))
            continue
        tr_made = int(ev.get("event_transfers", 0) or 0)
        tr_cost = int(ev.get("event_transfers_cost", 0) or 0)
        free_used = max(0, tr_made - tr_cost // 4)
        ft_acc = min(5, max(0, ft_acc - free_used) + 1)
    return ft_acc


def _reconstruct_carried_ft_from_history(history: dict | None) -> int | None:
    """Recover pre-deadline FT bank from raw entry_history JSON when active chip hides limit."""
    if not isinstance(history, dict):
        return None
    chip_events: dict[int, str] = {}
    for raw_chip in history.get("chips", []):
        name = str(raw_chip.get("name") or "")
        ev = raw_chip.get("event")
        if ev is not None and name in ("wildcard", "freehit"):
            chip_events[int(ev)] = name
    return reconstruct_free_transfers(history.get("current", []), chip_events)


def process_directory(input_dir: Path, output_dir: Path):
    """Processes raw FPL JSON cache in input_dir and saves Parquet tables to output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # 1. Load Bootstrap Static
    bs_path = input_dir / "bootstrap_static.json"
    bootstrap = load_json(bs_path)
    if not bootstrap:
        logger.error(f"bootstrap_static.json not found in {input_dir}. Cannot process.")
        return
        
    # --- Clubs ---
    teams = bootstrap.get("teams", [])
    if teams:
        df_clubs = pd.DataFrame(teams)
        keep_club_cols = [
            "id", "name", "short_name", "strength", 
            "strength_overall_home", "strength_overall_away", 
            "strength_attack_home", "strength_attack_away", 
            "strength_defence_home", "strength_defence_away"
        ]
        df_clubs = df_clubs[[c for c in keep_club_cols if c in df_clubs.columns]]
        df_clubs.to_parquet(output_dir / "clubs.parquet", index=False)
        logger.info(f"Processed {len(df_clubs)} clubs -> clubs.parquet")

    # --- Gameweeks ---
    events = bootstrap.get("events", [])
    if events:
        df_gw = pd.DataFrame(events)
        keep_gw_cols = [
            "id", "name", "deadline_time", "finished", "data_checked", "is_current", "is_next",
            "average_entry_score", "highest_score", "chip_plays", "ranked_count"
        ]
        df_gw = df_gw[[c for c in keep_gw_cols if c in df_gw.columns]].copy()
        if "chip_plays" in df_gw.columns:
            df_gw["chip_plays"] = df_gw["chip_plays"].apply(
                lambda x: json.dumps(x) if isinstance(x, list | dict) else x
            )
        df_gw.to_parquet(output_dir / "gameweeks.parquet", index=False)
        logger.info(f"Processed {len(df_gw)} gameweeks -> gameweeks.parquet")

        
    # Determine current gameweek
    current_gw = next((e["id"] for e in events if e.get("is_current")), None)

    # --- Players ---
    elements = bootstrap.get("elements", [])
    if elements:
        df_players = pd.DataFrame(elements)
        df_players["purchase_eligible"] = [is_purchase_eligible(element) for element in elements]
        # Rename FPL element fields to data dictionary fields
        df_players = df_players.rename(columns={
            "team": "club_id",
            "element_type": "position_id"
        })
        keep_player_cols = [
            "id", "code", "first_name", "second_name", "web_name", "club_id", "position_id",
            "now_cost", "cost_change_start", "purchase_eligible", "status", "chance_of_playing_next_round", "chance_of_playing_this_round",
            "news", "news_added", "selected_by_percent",
            "corners_and_indirect_freekicks_order", "direct_freekicks_order", "penalties_order",
            # Season Totals
            "total_points", "minutes", "goals_scored", "assists", "clean_sheets",
            "goals_conceded", "own_goals", "penalties_saved", "penalties_missed",
            "yellow_cards", "red_cards", "saves", "bonus", "bps", "influence",
            "creativity", "threat", "ict_index", "starts", "expected_goals",
            "expected_assists", "expected_goal_involvements", "expected_goals_conceded"
        ]
        df_players = df_players[[c for c in keep_player_cols if c in df_players.columns]]
        df_players.to_parquet(output_dir / "players.parquet", index=False)
        logger.info(f"Processed {len(df_players)} players -> players.parquet")

    # --- Fixtures ---
    # Try multiple fixture file patterns
    fixtures = None
    for fix_file in ["fixtures_all.json", "fixtures_gw_None.json", "fixtures.json"]:
        fixtures = load_json(input_dir / fix_file)
        if fixtures:
            break
            
    if fixtures:
        df_fix = pd.DataFrame(fixtures)
        df_fix = df_fix.rename(columns={"event": "gameweek_id", "team_h": "home_club_id", "team_a": "away_club_id"})
        keep_fix_cols = [
            "id", "gameweek_id", "kickoff_time", "home_club_id", "away_club_id",
            "finished", "finished_provisional", "started", "team_h_score", "team_a_score",
            "team_h_difficulty", "team_a_difficulty"
        ]
        df_fix_sub = df_fix[[c for c in keep_fix_cols if c in df_fix.columns]].copy()
        
        # Add serialized raw stats
        if "stats" in df_fix.columns:
            df_fix_sub["raw_stats"] = df_fix["stats"].apply(lambda x: json.dumps(x) if isinstance(x, list | dict) else x)
            
        df_fix_sub.to_parquet(output_dir / "fixtures.parquet", index=False)
        logger.info(f"Processed {len(df_fix_sub)} fixtures -> fixtures.parquet")

    # --- Player Performances ---
    performances = []
    # Raw cache keeps prior-season summaries for ids absent from this bootstrap; fixture ids restart each season.
    bootstrap_ids = {str(element["id"]) for element in elements}
    summary_files = sorted(
        [sf for sf in input_dir.glob("element_summary_*.json") if sf.stem.removeprefix("element_summary_") in bootstrap_ids],
        key=lambda sf: int(sf.stem.removeprefix("element_summary_")),
    )
    for sf in summary_files:
        summary_data = load_json(sf)
        if not summary_data:
            continue
        history = summary_data.get("history", [])
        for perf in history:
            performances.append(perf)
            
    if performances:
        df_perf = pd.DataFrame(performances)
        df_perf = df_perf.rename(columns={
            "element": "player_id",
            "fixture": "fixture_id",
            "round": "gameweek_id",
            "opponent_team": "opponent_club_id",
            "value": "price"
        })
        keep_perf_cols = [
            "player_id", "fixture_id", "gameweek_id", "opponent_club_id", "was_home",
            "kickoff_time", "team_h_score", "team_a_score", "price", "selected",
            "transfers_balance", "transfers_in", "transfers_out",
            "minutes", "total_points", "goals_scored", "assists", "clean_sheets",
            "goals_conceded", "own_goals", "penalties_saved", "penalties_missed",
            "yellow_cards", "red_cards", "saves", "bonus", "bps", "influence",
            "creativity", "threat", "ict_index", "starts", "expected_goals",
            "expected_assists", "expected_goal_involvements", "expected_goals_conceded",
            "defensive_contribution"
        ]
        df_perf = df_perf[[c for c in keep_perf_cols if c in df_perf.columns]]
        df_challenge = _load_challenge_performances(input_dir, elements)
        if not df_challenge.empty:
            df_perf = df_perf.merge(df_challenge, on=["player_id", "fixture_id"], how="left")
            logger.info(
                f"Merged FPL Challenge enrichment ({len(df_challenge.columns) - 2} columns, {len(df_challenge)} rows)"
            )
        df_perf.to_parquet(output_dir / "player_performances.parquet", index=False)
        logger.info(f"Processed {len(df_perf)} individual player performances -> player_performances.parquet")

    # --- User Picks & State ---
    # Find active my_team_*.json file (match me.json entry or latest modified)
    me_data = load_json(input_dir / "me.json")
    me_entry = me_data.get("player", {}).get("entry") if isinstance(me_data, dict) else None
    team_files = sorted(
        input_dir.glob("my_team_*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if me_entry and (input_dir / f"my_team_{me_entry}.json").exists():
        selected_team_file = input_dir / f"my_team_{me_entry}.json"
    elif team_files:
        selected_team_file = team_files[0]
    else:
        selected_team_file = None

    if selected_team_file:
        team_data = load_json(selected_team_file)
        if not isinstance(team_data, dict):
            team_data = None
    else:
        team_data = None

    if selected_team_file and team_data is not None:
        entry_id = int(selected_team_file.stem.split("_")[-1])
        
        # User Picks
        picks = team_data.get("picks", [])
        if picks:
            df_picks = pd.DataFrame(picks)
            df_picks = df_picks.rename(columns={
                "element": "player_id",
                "position": "lineup_index"
            })
            df_picks["entry_id"] = entry_id
            df_picks["gameweek_id"] = current_gw or 0
            
            # Derived fields
            df_picks["is_captain"] = df_picks["multiplier"].apply(lambda m: m in [2, 3])
            df_picks["is_vice_captain"] = df_picks.get("is_vice_captain", False)
            
            keep_picks_cols = [
                "entry_id", "gameweek_id", "player_id", "lineup_index",
                "multiplier", "is_captain", "is_vice_captain", "purchase_price", "selling_price"
            ]
            df_picks = df_picks[[c for c in keep_picks_cols if c in df_picks.columns]]
            df_picks.to_parquet(output_dir / "user_picks.parquet", index=False)
            logger.info(f"Processed {len(df_picks)} user picks -> user_picks.parquet")
            
        # User State
        transfers = team_data.get("transfers", {})
        chips = team_data.get("chips", [])
        
        # Find active chip if any
        active_chip = None
        for c in chips:
            if c.get("status") == "active" or c.get("status_for_entry") == "active":
                active_chip = c.get("name")
                break
                
        raw_limit = transfers.get("limit")
        raw_made = int(transfers.get("made", 0) or 0)
        if raw_limit is not None:
            ft_limit = max(0, int(raw_limit))
            transfers_made = raw_made
            remaining_ft = max(0, ft_limit - transfers_made)
        else:
            history = load_json(input_dir / f"entry_history_{entry_id}.json")
            reconstructed = _reconstruct_carried_ft_from_history(history)
            ft_limit = reconstructed if reconstructed is not None else 1
            transfers_made = 0
            remaining_ft = ft_limit
        user_state_data = {
            "entry_id": entry_id,
            "bank": transfers.get("bank", 0),
            "value": transfers.get("value", 0),
            "free_transfers": remaining_ft,
            "free_transfers_limit": ft_limit,
            "transfers_made": transfers_made,
            "active_chip": active_chip
        }
        df_state = pd.DataFrame([user_state_data])
        df_state.to_parquet(output_dir / "user_state.parquet", index=False)
        logger.info("Processed user state -> user_state.parquet")

        chip_rows: list[dict] = []
        seen_chip_sets: set[tuple[str, int]] = set()
        for raw_chip in chips:
            key = normalize_chip_key(str(raw_chip.get("name") or raw_chip.get("chip") or ""))
            if key is None:
                continue
            status = chip_status_from_row(raw_chip)
            row = {
                "chip": key,
                "name": str(raw_chip.get("name") or key),
                "status": status,
                "start_event": raw_chip.get("start_event"),
                "stop_event": raw_chip.get("stop_event"),
                "number": raw_chip.get("number"),
            }
            row["chip_set"] = chip_set_from_row(row)
            seen_chip_sets.add((key, int(row["chip_set"])))
            chip_rows.append(row)
        has_finished_set_2 = any(
            int(ev.get("id") or 0) > CHIP_SET_1_END and bool(ev.get("finished"))
            for ev in events
        )
        in_chip_set_1 = (
            int(current_gw) <= CHIP_SET_1_END
            if current_gw is not None
            else not has_finished_set_2
        )
        if in_chip_set_1:
            for bs_chip in bootstrap.get("chips", []):
                key = normalize_chip_key(str(bs_chip.get("name") or bs_chip.get("chip") or ""))
                if key is None or chip_set_from_row(bs_chip) != 2 or (key, 2) in seen_chip_sets:
                    continue
                seen_chip_sets.add((key, 2))
                chip_rows.append({
                    "chip": key,
                    "name": str(bs_chip.get("name") or key),
                    "status": "available",
                    "start_event": bs_chip.get("start_event"),
                    "stop_event": bs_chip.get("stop_event"),
                    "number": bs_chip.get("number"),
                    "chip_set": 2,
                })
        chip_cols = ["chip", "name", "status", "start_event", "stop_event", "number", "chip_set"]
        pd.DataFrame(chip_rows, columns=chip_cols).to_parquet(output_dir / "user_chips.parquet", index=False)
        logger.info(f"Processed {len(chip_rows)} user chips -> user_chips.parquet")

    assert_operational_processed_dir(output_dir)
