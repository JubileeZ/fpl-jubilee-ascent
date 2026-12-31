from datetime import date
from pathlib import Path

import pandas as pd

ROOT: Path = Path(__file__).resolve().parents[1]
LEDGER: Path = ROOT / "docs/research/candidate-ledger/candidate_ledger.csv"


VALID_LEDGER_STATUSES: frozenset[str] = frozenset(
    {"shipped", "dead", "inconclusive", "invalid", "open", "historically_qualified"}
)


def _ledger() -> pd.DataFrame:
    return pd.read_csv(LEDGER, dtype=str, keep_default_na=False)


def test_ledger_statuses_and_evidence_exist() -> None:
    df = _ledger()
    assert set(df["status"]) <= VALID_LEDGER_STATUSES
    assert not df["lever"].duplicated().any()
    missing = [p for p in df["evidence_path"] if not (ROOT / p).exists()]
    assert missing == []


def test_dead_levers_locked_one_year_from_evidence() -> None:
    dead = _ledger().query("status == 'dead'")
    assert len(dead) > 0
    for _, row in dead.iterrows():
        revisit_raw = str(row["revisit_after"]).strip()
        assert revisit_raw != "", row["lever"]
        if revisit_raw == "never":
            continue
        evidence = date.fromisoformat(row["evidence_date"])
        assert date.fromisoformat(revisit_raw) >= evidence.replace(year=evidence.year + 1), row["lever"]


def test_only_dead_levers_carry_revisit_date() -> None:
    df = _ledger()
    assert (df.loc[df["status"] != "dead", "revisit_after"] == "").all()


def test_g2_lock_reclassifications_and_permanent_leakage() -> None:
    df = _ledger()
    by_lever = df.set_index("lever")
    assert df.loc[df["tried_as"] == "m1_gkp_solo", "status"].item() == "inconclusive"
    assert df.loc[df["tried_as"] == "m1_gkp_solo", "revisit_after"].item() == ""

    for prefix in ("EXT-01_1", "EXT-02_1", "EXT-03_1", "EXT-04_1", "EXT-05_1"):
        matched = df[df["tried_as"].str.startswith(prefix)]
        assert len(matched) == 1, prefix
        assert matched["status"].item() == "inconclusive"
        assert matched["revisit_after"].item() == ""

    assert by_lever.loc["Penalty-taker signal from per90 only", "status"] == "invalid"
    assert by_lever.loc["Penalty-taker signal from per90 only", "revisit_after"] == ""

    for dead_tried_as, expected_revisit in (
        ("static_goals_a", "2027-11-24"),
        ("component_score_head", "2027-11-23"),
    ):
        matched = df[df["tried_as"] == dead_tried_as]
        assert matched["status"].item() == "dead"
        assert matched["revisit_after"].item() == expected_revisit

    assert by_lever.loc["Terminal archive columns as model inputs", "status"] == "dead"
    assert by_lever.loc["Terminal archive columns as model inputs", "revisit_after"] == "never"


def test_map476_legacy_proxy_reclassifications_and_milp_locks_preserved() -> None:
    df = _ledger()
    for tried_as_exact in (
        "A2 atk_* def_* sharp_* tilt_*",
        "smoke def_05_06_k900 def_05_06_k1800 def_05_06_k3420 def_05_06_kinf (4)",
        "smoke def_03_mix_r15_12 def_03_mix_r8p5_7 def_03_r20_16 def_03_r15_12 def_03_r25_20 def_03_mix_r20_16 (6)",
        "calibrated_rate_challenger (smoke att2_nosharp_notrim_notilt)",
    ):
        matched = df[df["tried_as"] == tried_as_exact]
        assert len(matched) == 1, tried_as_exact
        assert matched["status"].item() == "inconclusive", tried_as_exact
        assert matched["revisit_after"].item() == "", tried_as_exact

    goal_glm = df[df["tried_as"] == "goal_rate_blend_l10"]
    assert goal_glm["status"].item() == "dead"
    assert goal_glm["revisit_after"].item() == "2027-12-12"
