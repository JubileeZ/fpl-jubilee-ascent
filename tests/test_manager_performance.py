"""Tests for FPL league standings and Gameweek benchmarks."""

import json
from pathlib import Path
import pandas as pd
import pytest

from clients.fpl_api import fetch_classic_league_standings
from features.processor import process_directory


@pytest.mark.asyncio
async def test_fetch_classic_league_standings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import httpx

    expected = {"league": {"id": 123}, "standings": {"results": []}}

    class MockTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            assert "leagues-classic/123/standings" in str(request.url)
            assert request.url.params.get("page_standings") == "1"
            return httpx.Response(200, json=expected)

    client = httpx.AsyncClient(transport=MockTransport())
    monkeypatch.setattr("clients.fpl_api.RAW_CACHE_DIR", tmp_path)
    res = await fetch_classic_league_standings(client, 123, page_standings=1, write_cache=True)
    assert res == expected
    assert (tmp_path / "league_classic_123_standings_p1.json").exists()


def test_processor_retains_gameweek_benchmarks(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    processed_dir = tmp_path / "processed"
    raw_dir.mkdir(parents=True)

    bs = {
        "teams": [{"id": 1, "name": "Arsenal", "short_name": "ARS"}],
        "events": [
            {
                "id": 1,
                "name": "Gameweek 1",
                "deadline_time": "2026-08-15T10:00:00Z",
                "finished": True,
                "is_current": False,
                "is_next": False,
                "average_entry_score": 58,
                "highest_score": 134,
                "chip_plays": [{"chip_name": "bboost", "num_played": 10000}],
                "ranked_count": 8900000,
            }
        ],
        "elements": [],
    }
    (raw_dir / "bootstrap_static.json").write_text(json.dumps(bs), encoding="utf-8")

    process_directory(raw_dir, processed_dir)
    df_gw = pd.read_parquet(processed_dir / "gameweeks.parquet")
    assert "average_entry_score" in df_gw.columns
    assert "highest_score" in df_gw.columns
    assert "chip_plays" in df_gw.columns
    assert "ranked_count" in df_gw.columns
    assert int(df_gw.iloc[0]["average_entry_score"]) == 58

