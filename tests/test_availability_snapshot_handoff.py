import datetime as clock
import json
import runpy
import sys
from datetime import datetime
from pathlib import Path

import httpx
import pytest

from clients import env_loader
from features.availability_snapshots import resolve_latest_snapshot


CAPTURE_COMMAND = Path(__file__).resolve().parents[1] / "commands" / "capture_availability_snapshot.py"
PREVIOUS_GW1 = {"id": 1, "deadline_time": "2026-08-21T17:30:00Z", "is_next": False}
GW38 = {"id": 38, "deadline_time": "2027-05-23T13:30:00Z", "is_next": True}
NEXT_GW1 = {"id": 1, "deadline_time": "2027-08-14T10:00:00Z", "is_next": True}
NEXT_GW2 = {"id": 2, "deadline_time": "2027-08-21T10:00:00Z", "is_next": False}


def test_availability_capture_hands_off_to_next_season(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot_root = tmp_path / "availability-snapshots"
    lifecycle_config = tmp_path / "season_lifecycle.json"
    real_client = httpx.AsyncClient
    # The capture endpoints are public. Keep local environment files outside the test.
    monkeypatch.setattr(env_loader, "load_env", lambda: None)

    def run_capture(
        at: str,
        season: str,
        events: list[dict[str, object]],
        fixtures: list[dict[str, int]],
    ) -> None:
        class FrozenDatetime(datetime):
            @classmethod
            def now(cls, tz: clock.tzinfo | None = None) -> datetime:
                return cls.fromisoformat(at).astimezone(tz)

        def respond(request: httpx.Request) -> httpx.Response:
            responses = {
                "/api/bootstrap-static/": {
                    "events": events,
                    "elements": [{"id": 1, "team": 10, "element_type": 2}],
                    "teams": [{"id": 10, "strength": 4}, {"id": 11, "strength": 3}],
                },
                "/api/fixtures/": fixtures,
            }
            assert request.method == "GET"
            assert request.url.host == "fantasy.premierleague.com"
            return httpx.Response(200, json=responses[request.url.path])

        def mock_client(**kwargs: object) -> httpx.AsyncClient:
            return real_client(transport=httpx.MockTransport(respond), **kwargs)

        lifecycle_config.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "active_season": season,
                    "seasons": {
                        season: {
                            "role": "active_validation",
                            "cycle_slot": "S",
                            "rules_id": f"native-{season}-v1",
                        },
                    },
                }
            ),
            encoding="utf-8",
        )
        with monkeypatch.context() as capture:
            capture.setattr(clock, "datetime", FrozenDatetime)
            capture.setattr(httpx, "AsyncClient", mock_client)
            capture.setattr(
                sys,
                "argv",
                [
                    str(CAPTURE_COMMAND),
                    "--snapshot-root",
                    str(snapshot_root),
                    "--lifecycle-config",
                    str(lifecycle_config),
                ],
            )
            try:
                runpy.run_path(str(CAPTURE_COMMAND), run_name="__main__")
            except SystemExit as exc:
                assert exc.code in (None, 0)

    def assert_packages(expected: set[tuple[str, int]]) -> None:
        published: set[tuple[str, int]] = set()
        for metadata_file in snapshot_root.glob("*/*/*/metadata.json"):
            metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
            season, gameweek = metadata["season"], metadata["target_gameweek"]
            assert metadata_file.relative_to(snapshot_root).parts[:2] == (season, f"GW{gameweek}")
            assert (season, gameweek) not in published
            published.add((season, gameweek))
        assert published == expected

    gw38_fixtures = [{"id": 380, "event": 38, "team_h": 10, "team_a": 11}]
    run_capture("2027-05-22T13:30:00Z", "2026-27", [PREVIOUS_GW1, GW38], gw38_fixtures)
    assert_packages({("2026-27", 38)})

    finished_gw38 = {**GW38, "is_next": False, "is_current": True, "finished": True}
    run_capture("2027-05-24T13:30:00Z", "2026-27", [PREVIOUS_GW1, finished_gw38], gw38_fixtures)
    assert_packages({("2026-27", 38)})

    run_capture("2027-06-20T10:00:00Z", "2026-27", [], [])
    assert_packages({("2026-27", 38)})

    next_fixtures = [{"id": 10, "event": 1, "team_h": 10, "team_a": 11}]
    announced_gw1 = {**NEXT_GW1, "is_next": False}
    run_capture("2027-07-14T10:00:00Z", "2027-28", [announced_gw1, NEXT_GW2], next_fixtures)
    assert_packages({("2026-27", 38)})

    run_capture("2027-08-13T10:00:00Z", "2027-28", [NEXT_GW1, NEXT_GW2], next_fixtures)
    assert_packages({("2026-27", 38), ("2027-28", 1)})
    opening = resolve_latest_snapshot(snapshot_root, "2027-28", 1, str(NEXT_GW1["deadline_time"]))
    assert opening is not None
    assert opening["metadata"]["captured_at"] == "2027-08-13T10:00:00Z"
