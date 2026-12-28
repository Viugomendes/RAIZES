"""Moving files and folders into place, also while Windows is slow to let go of them."""
import os
import time
from pathlib import Path

ATTEMPTS = 15
PAUSE = 0.2  # seconds


def rename(source: Path, target: Path) -> None:
    """Rename, insisting for a few seconds.

    On Windows an antivirus or an indexer may be holding a file just written.
    """
    for attempt in range(1, ATTEMPTS + 1):
        try:
            source.rename(target)
            return
        except PermissionError:
            if os.name != "nt" or attempt == ATTEMPTS:
                raise
            time.sleep(PAUSE)
