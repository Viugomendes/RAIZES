"""`python manage.py restaurar <zip>`: puts a backup back in place.

The backup wins: its data folder and its `.env` (family, secret key, e-mail)
take the place of what is here, whole: a file that is not in the backup does not
stay. What was here is first saved in backups/. If something fails, nothing changes.
"""
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils.translation import gettext as _

from access.management.commands.backup import LEFT_OUT, make_backup
from config.env import owner_only
from config.files import remove_folder, swap

# The data folders a backup can hold, and the database inside each one.
FOLDERS = {"data": "raizes.sqlite3", "demo": "demo.sqlite3"}


class Command(BaseCommand):
    # Translated when argparse reads it (a lazy text crashes `--help`).
    @property
    def help(self):
        return _("Restores a backup made by the backup command.")

    def add_arguments(self, parser):
        parser.add_argument("archive", help=_("The backup .zip file."))

    def unsafe(self, name):
        return CommandError(_("Unsafe path inside the backup: %(name)s") % {"name": name})

    def target(self, name):
        """Where an entry goes. Nothing may land outside the data folders and .env."""
        normalized = name.replace("\\", "/")
        parts = PurePosixPath(normalized).parts
        if not parts or normalized.startswith("/") or any(":" in part for part in parts) or ".." in parts:
            raise self.unsafe(name)
        if normalized == ".env":
            return settings.ENV_FILE
        if parts[0] in FOLDERS:
            # The data folders sit next to .env, in the project folder.
            folder = Path(settings.ENV_FILE).parent / parts[0]
            target = folder.joinpath(*parts[1:])
            if folder.resolve() not in target.resolve().parents:
                raise self.unsafe(name)
            return target
        raise CommandError(
            _("This backup does not belong here (unexpected entry: %(name)s).") % {"name": name}
        )

    def left_out(self, name):
        """An older backup may still hold a folder that no longer travels."""
        parts = PurePosixPath(name.replace("\\", "/")).parts
        return len(parts) > 1 and parts[1] in LEFT_OUT

    def handle(self, *args, **options):
        archive = Path(options["archive"])
        if not archive.is_file():
            raise CommandError(_("File not found: %(file)s") % {"file": archive})
        try:
            zipped = zipfile.ZipFile(archive)
        except zipfile.BadZipFile:
            raise CommandError(_("This is not a valid backup file."))
        with zipped:
            # Everything is checked before anything is written.
            entries = [(info, self.target(info.filename)) for info in zipped.infolist()]
            entries = [entry for entry in entries if not self.left_out(entry[0].filename)]
            if not entries:
                raise CommandError(_("The backup is empty."))
            self.restore(zipped, entries)
        self.stdout.write(self.style.SUCCESS(_("Backup restored.")))
        self.stdout.write(_("Start the site again (servir), so it reads the restored .env."))

    def restore(self, zipped, entries):
        """Prepare everything in a folder apart, and only then swap it with what is here."""
        # In backups/, as private as the backups and on the same disk as the data.
        backups = settings.RAIZES_BACKUP_DIR
        backups.mkdir(parents=True, exist_ok=True)
        owner_only(backups, 0o700)
        work = Path(tempfile.mkdtemp(prefix="restaurar-", dir=backups))
        new, old = work / "new", work / "old"
        new.mkdir()
        old.mkdir()
        try:
            self.extract(zipped, entries, new)
            names = [name for name in FOLDERS if (new / name).is_dir()]
            for name in names:
                if not (new / name / FOLDERS[name]).is_file():
                    raise CommandError(
                        _("The backup has no database (%(file)s). Nothing was replaced.")
                        % {"file": f"{name}/{FOLDERS[name]}"}
                    )
            self.save_what_is_there(names)
            self.put_in_place(new, old)
            remove_folder(old)
        finally:
            remove_folder(new)
            # Only what could not be put back is still in "old": then it stays.
            for folder in (old, work):
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()

    def extract(self, zipped, entries, new):
        project = Path(settings.ENV_FILE).parent
        try:
            for info, target in entries:
                path = new / target.relative_to(project)
                if info.is_dir():
                    path.mkdir(parents=True, exist_ok=True)
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(zipped.read(info))
                if target == settings.ENV_FILE:
                    owner_only(path)
        except Exception as error:
            raise CommandError(
                _("The backup could not be read (%(error)s). Nothing was replaced.")
                % {"error": error}
            )

    def put_in_place(self, new, old):
        project = Path(settings.ENV_FILE).parent
        try:
            swap([(item, project / item.name, old / item.name) for item in sorted(new.iterdir())])
        except OSError as error:
            if any(old.iterdir()):
                raise CommandError(
                    _(
                        "The backup could not be put in place (%(error)s). What was there "
                        "before is in %(folder)s: move it back by hand."
                    )
                    % {"error": error, "folder": old}
                )
            raise CommandError(
                _(
                    "The backup could not be put in place (%(error)s). Nothing was replaced. "
                    "Stop the site, close what is using the data folder and try again."
                )
                % {"error": error}
            )

    def save_what_is_there(self, names):
        project = Path(settings.ENV_FILE).parent
        # A backup with only .env: it is saved together with the family in use.
        for name in names or [settings.DATA_DIR.name]:
            folder = project / name
            if settings.ENV_FILE.is_file() or (folder.is_dir() and any(folder.iterdir())):
                saved = make_backup("antes-de-restaurar", folder, folder / FOLDERS[name])
                self.stdout.write(
                    _("What was there before was saved first in %(file)s.") % {"file": saved}
                )
