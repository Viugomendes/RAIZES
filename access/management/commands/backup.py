"""`python manage.py backup`: one zip with the data folder and the `.env`."""
import datetime
import os
import shutil
import sqlite3
import tempfile
import time
import zipfile
from contextlib import closing
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils.translation import gettext as _

from config.env import owner_only
from config.files import rename

# Folders of the data folder that never travel: the photo copies (made again on
# demand) and the e-mails written as files (links to change a panel password).
LEFT_OUT = {"cache", "emails"}
JOURNAL_SUFFIXES = ("-wal", "-shm", "-journal")
PATIENCE = 10  # seconds waiting for a program that keeps the database for itself


def snapshot(source: Path, destination: Path) -> None:
    """A consistent copy of a SQLite file, even while the server writes to it."""
    limit = time.monotonic() + PATIENCE

    def give_up(status, _remaining, _total):
        # On its own, SQLite would try again for ever.
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and time.monotonic() > limit:
            raise TimeoutError

    origin = sqlite3.connect(source)
    copy = sqlite3.connect(destination)
    try:
        origin.backup(copy, progress=give_up)
    finally:
        copy.close()
        origin.close()


def check_database(database: Path) -> None:
    """Raise sqlite3.DatabaseError if the file is damaged."""
    with closing(sqlite3.connect(database)) as opened:
        (result,) = opened.execute("pragma quick_check(1)").fetchone()
    if result != "ok":
        raise sqlite3.DatabaseError(result)


def copy_database(database: Path, temp: Path, on_damage=None) -> dict[str, Path]:
    """The files that go to the zip: {"": snapshot}, or the damaged ones as they are.

    A damaged database stops the backup, unless `on_damage` is given: then that is
    called, and the file goes to the zip with its journals ("-wal", "-journal").
    """
    raw = {}
    if on_damage:
        # Before opening it: SQLite may change the journals.
        for suffix in ("", "-wal", "-journal"):
            file = Path(f"{database}{suffix}")
            if file.is_file():
                raw[suffix] = Path(shutil.copyfile(file, temp / f"raw{suffix}"))
    copy = temp / "snapshot.db"
    try:
        snapshot(database, copy)
        check_database(copy)
    except sqlite3.DatabaseError as error:
        # OperationalError is another kind of problem (a full disk...), not damage.
        if not on_damage or isinstance(error, sqlite3.OperationalError):
            raise
        on_damage()
        return raw
    return {"": copy}


def files_to_save(data: Path) -> set[Path]:
    """Every file of the data folder that travels in a backup."""

    if not data.is_dir():
        return set()

    def fail(error):
        raise error  # os.walk skips in silence a folder it cannot read

    files = set()
    # The photos may be on another disk, with a link to them here.
    for place, folders, names in os.walk(data, onerror=fail, followlinks=True):
        folder = Path(place)
        above = [parent for parent in folder.parents if parent.is_relative_to(data)]
        if folder.resolve() in [parent.resolve() for parent in above]:
            folders.clear()  # a link to a folder that holds it: it would never end
            continue
        files.update(folder / name for name in names)
    return {
        path
        for path in files
        if path.relative_to(data).parts[0].lower() not in LEFT_OUT
        and not path.name.endswith(JOURNAL_SUFFIXES)
    }


def write_backup(partial: Path, data: Path, database: Path, on_damage=None) -> None:
    env = settings.ENV_FILE
    database = database.resolve()
    # Mode "x": two backups in the same second never write the same file.
    with (
        # strict_timestamps: a scanned photo may be dated before 1980.
        zipfile.ZipFile(
            partial, "x", zipfile.ZIP_DEFLATED, strict_timestamps=False
        ) as zipped,
        tempfile.TemporaryDirectory() as temp,
    ):
        # Before anything is written: the zip holds the secrets of .env.
        owner_only(partial)
        # The database first. A photo added after that is harmless in the copy, and one
        # deleted after that is in this first list: the copy stops instead of lacking it.
        files = files_to_save(data)
        copies = {}
        if database.is_file():
            copies = copy_database(database, Path(temp), on_damage)
        for path in sorted(files | files_to_save(data)):
            sources = copies if copies and path.resolve() == database else {"": path}
            for suffix, source in sources.items():
                zipped.write(source, f"{data.name}/{path.relative_to(data).as_posix()}{suffix}")
        if env.is_file():
            zipped.write(env, ".env")


def make_backup(name: str, data: Path, database: Path, on_damage=None) -> Path:
    """Zip the data folder and .env into backups/<name>-YYYY-MM-DD-HHMMSS.zip."""
    folder = settings.RAIZES_BACKUP_DIR
    folder.mkdir(parents=True, exist_ok=True)
    owner_only(folder, 0o700)
    archive = folder / f"{name}-{datetime.datetime.now():%Y-%m-%d-%H%M%S}.zip"
    # It gets its real name only when complete: half a backup never looks like a good one.
    partial = folder / f"{archive.name}.part"
    try:
        if archive.exists():
            raise FileExistsError
        write_backup(partial, data, database, on_damage)
        rename(partial, archive)
    except FileExistsError:
        # An existing backup is never overwritten.
        raise CommandError(
            _("A backup with this name already exists. Wait a second and try again.")
        )
    except BaseException as error:  # also Ctrl+C
        partial.unlink(missing_ok=True)
        if isinstance(error, FileNotFoundError):
            raise CommandError(
                _("A file disappeared during the copy (%(file)s). Nothing was saved. Try again.")
                % {"file": error.filename}
            )
        if isinstance(error, TimeoutError):
            raise CommandError(
                _(
                    "Another program is using the database. Nothing was saved. "
                    "Close it, or wait a moment, and try again."
                )
            )
        if not isinstance(error, Exception):
            raise
        raise CommandError(
            _("The backup failed (%(error)s). Nothing was saved.") % {"error": error}
        )
    return archive


class Command(BaseCommand):
    # Translated when argparse reads it (a lazy text crashes `--help`).
    @property
    def help(self):
        return _("Saves the data folder and .env into backups/raizes-YYYY-MM-DD-HHMMSS.zip.")

    def handle(self, *args, **options):
        database = Path(settings.DATABASE_FILE)
        if not database.is_file() or not database.stat().st_size:
            raise CommandError(
                _("There is no family to save yet: the database %(file)s does not exist or is empty.")
                % {"file": database}
            )
        archive = make_backup("raizes", settings.DATA_DIR, database)
        self.stdout.write(self.style.SUCCESS(_("Backup saved: %(file)s") % {"file": archive}))
        self.stdout.write(_("It holds private data and passwords: keep it in a safe place."))
