import json
from pathlib import Path

import pandas as pd
import pytest

from backtesting import discovery_inputs


def test_discovery_replay_rejects_tampered_bootstrap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deadline = "2025-08-15T17:30:00Z"
    pd.DataFrame({"id": [1], "deadline_time": [deadline]}).to_parquet(tmp_path / "gameweeks.parquet")
    (tmp_path / "gw01.json.xz").write_bytes(b"tampered bytes")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "schema_version": 2,
        "season": "2025-26",
        "track": "development_mirror",
        "origins": [{
            "gw": 1,
            "deadline_utc": deadline,
            "bootstrap": {
                "capture_upper_utc": "2025-08-15T12:52:48Z",
                "status": "supported",
                "is_next_ok": True,
                "local_relpath": "gw01.json.xz",
                "blob_sha256": "eee31c9ece4864963bff4d88543ac5d440ca4d574ec89512e680d6e697f9a086",
            },
        }],
    }), encoding="utf-8")
    monkeypatch.setattr(discovery_inputs, "PROCESSED", tmp_path)
    monkeypatch.setattr(discovery_inputs, "MIRRORS", tmp_path)
    monkeypatch.setattr(discovery_inputs, "MANIFEST", manifest)
    with pytest.raises(ValueError, match="Bootstrap digest mismatch for GW1"):
        discovery_inputs.inputs(1)
