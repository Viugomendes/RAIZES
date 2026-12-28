"""Moving files and folders into place, also while Windows is slow to let go of them."""
import os
import shutil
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


def swap(moves: list[tuple[Path, Path, Path]]) -> None:
    """Put each `new` in the place of `current`, which goes to `old` (still free).

    All or nothing: if one cannot be moved, everything goes back and the error is
    raised. What could not even be put back stays in its `old`.
    """
    try:
        for new, current, old in moves:
            if os.path.lexists(current):
                rename(current, old)
            rename(new, current)
    except BaseException:  # also Ctrl+C
        for new, current, old in reversed(moves):
            try:
                if not os.path.lexists(new):
                    rename(current, new)
                if os.path.lexists(old):
                    rename(old, current)
            except OSError:
                pass
        raise


def remove_folder(folder: Path) -> None:
    """Delete a folder and all it holds. What cannot be deleted stays, without an error."""

    def insist(function, path, _error):
        # Windows refuses to delete a file marked as read-only.
        if function in (os.unlink, os.rmdir):
            try:
                os.chmod(path, 0o700)
                function(path)
            except OSError:
                pass

    shutil.rmtree(folder, onexc=insist)
