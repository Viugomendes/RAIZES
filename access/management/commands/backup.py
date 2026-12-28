"""`python manage.py backup`: one zip with the data folder and the `.env`."""
import datetime
import os
import sqlite3
import tempfile
import zipfile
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


def snapshot(source: Path, destination: Path) -> None:
    """A consistent copy of a SQLite file, even while the server writes to it."""
    origin = sqlite3.connect(source)
    copy = sqlite3.connect(destination)
    try:
        origin.backup(copy)
    finally:
        copy.close()
        origin.close()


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
        if path.relative_to(data).parts[0] not in LEFT_OUT
        and not path.name.endswith(JOURNAL_SUFFIXES)
    }


def write_backup(partial: Path, data: Path, database: Path) -> None:
    env = settings.ENV_FILE
    database = database.resolve()
    # Mode "x": two backups in the same second never write the same file.
    with (
        zipfile.ZipFile(partial, "x", zipfile.ZIP_DEFLATED) as zipped,
        tempfile.TemporaryDirectory() as temp,
    ):
        # Before anything is written: the zip holds the secrets of .env.
        owner_only(partial)
        # The database first. A photo added after that is harmless in the copy, and one
        # deleted after that is in this first list: the copy stops instead of lacking it.
        files = files_to_save(data)
        database_copy = Path(temp) / "snapshot.db"
        if database.is_file():
            snapshot(database, database_copy)
        for path in sorted(files | files_to_save(data)):
            source = database_copy if path.resolve() == database else path
            zipped.write(source, f"{data.name}/{path.relative_to(data).as_posix()}")
        if env.is_file():
            zipped.write(env, ".env")


def make_backup(name: str, data: Path, database: Path) -> Path:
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
        write_backup(partial, data, database)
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
        archive = make_backup("raizes", settings.DATA_DIR, Path(settings.DATABASE_FILE))
        self.stdout.write(self.style.SUCCESS(_("Backup saved: %(file)s") % {"file": archive}))
        self.stdout.write(_("It holds private data and passwords: keep it in a safe place."))
