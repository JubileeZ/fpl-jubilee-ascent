import json
import subprocess
import sys
from pathlib import Path


def test_replay_emits_identical_scores_from_frozen_inputs(tmp_path: Path) -> None:
    positions = [1, 1, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 4, 4, 4]
    snapshot = tmp_path / "review.json"
    snapshot.write_text(json.dumps({
        "schema_version": 1,
        "target_gw": 16,
        "scoring": {
            "chip": None,
            "baseline": None,
            "player_inputs": [
                dict(player_id=player, position_id=position, xp=float(player), xmins=90, p_dnp=0.0)
                for player, position in enumerate(positions, 1)
            ],
        },
    }))

    command = [sys.executable, "-m", "commands.review_lineup", "--replay"]
    first = subprocess.check_output([*command, str(snapshot)], text=True)
    snapshot.write_text(first)
    second = subprocess.check_output([*command, str(snapshot)], text=True)

    assert first == second
    optimum = json.loads(first)["scoring"]["optimum"]
    assert optimum["captain_id"] == 15
    assert optimum["expected_gw_score"] == 119.0
