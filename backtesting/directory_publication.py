"""Publish a staged evidence directory with a bounded Windows lock retry."""

import os
import time
from pathlib import Path


def publish_staged_directory(stage: Path, destination: Path) -> bool:
    """Return False if a concurrent publisher already created the destination."""
    delays = (0.0, 0.02, 0.05, 0.1, 0.2)
    for index, delay in enumerate(delays):
        if delay:
            time.sleep(delay)
        try:
            os.rename(stage, destination)
            return True
        except FileExistsError:
            return False
        except PermissionError as error:
            if destination.exists():
                return False
            if getattr(error, "winerror", None) not in {5, 32, 33} or index == len(delays) - 1:
                raise
    raise RuntimeError("Directory publication retry exhausted")
