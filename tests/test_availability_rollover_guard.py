import json
from functools import partial
from pathlib import Path
import sys

import httpx
import pytest

from commands.capture_availability_snapshot import main


def test_capture_cli_rejects_live_season_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    lifecycle_path = tmp_path / "season_lifecycle.json"
    lifecycle_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "active_season": "2026-27",
                "seasons": {
                    "2026-27": {
                        "role": "active_validation",
                        "cycle_slot": "S",
                        "prior_seed": "2025-26",
                        "rules_id": "native-2026-27-v1",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "capture_availability_snapshot",
            "--lifecycle-config",
            str(lifecycle_path),
            "--snapshot-root",
            str(tmp_path / "snapshots"),
        ],
    )

    def fpl_response(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/bootstrap-static/"
        return httpx.Response(200, json={"events": [{"id": 1, "deadline_time": "2027-08-14T10:00:00Z"}]})

    monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(fpl_response)))

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == 1
    assert "active_season is 2026-27, but FPL bootstrap-static reports 2027-28" in capsys.readouterr().err
    assert not (tmp_path / "snapshots").exists()
