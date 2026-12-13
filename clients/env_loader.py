import os
import sys
from pathlib import Path

def configure_utf8_stdio() -> None:
    # ponytail: reconfigure stdio to UTF-8 so non-ASCII player names (é, ć, ø, ñ)
    # don't crash on Windows cp1252 consoles. No-op where stdout is already UTF-8 (mac/linux).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

def load_env(env_path: Path | None = None) -> None:
    """Load environment variables from .env without overriding non-empty process env vars."""
    if env_path is None:
        env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            if key.startswith("export "):
                key = key[7:].strip()
            val = val.strip()
            if len(val) >= 2 and ((val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'"))):
                val = val[1:-1]
            if key and not os.environ.get(key):
                os.environ[key] = val
