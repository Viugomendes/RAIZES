"""`python manage.py restaurar <zip>`: puts a backup back in place.

The backup wins: its data folder and its `.env` (family, secret key, e-mail)
take the place of what is here, whole: a file that is not in the backup does not
stay. What was here is first saved in backups/. If something fails, nothing changes.

Invitations not used yet are cancelled: the backup does not know which ones were
used or cancelled after it. The devices stay connected, unless `--desconectar`.
"""
import datetime
import secrets
import sqlite3
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connections
from django.db.migrations.loader import MigrationLoader
from django.utils import timezone
from django.utils.translation import gettext as _

from access.management.commands.backup import (
    FOLDERS as FAMILIES,
    LEFT_OUT,
    check_database,
    listed,
    make_backup,
    missing_files,
)
from config.env import owner_only
from config.files import remove_folder, swap

# The data folders a backup can hold, and the database inside each one.
FOLDERS = dict(FAMILIES.values())
# The name Django gives to the database of the backup while it is being prepared.
ALIAS = "being_restored"


@contextmanager
def connected(database):
    """Let Django use this database file (the one in the settings is another)."""
    connections.settings[ALIAS] = {**connections.settings["default"], "NAME": database}
    try:
        yield ALIAS
    finally:
        # Closed: Windows does not move a folder with an open file.
        connections[ALIAS].close()
        del connections[ALIAS]
        del connections.settings[ALIAS]


def applied_migrations(database):
    with closing(sqlite3.connect(database)) as opened:
        return set(opened.execute("select app, name from django_migrations"))


def close_invitations(database: Path, disconnect: bool) -> None:
    """Cancel the invitations not used yet, and disconnect every device if asked."""
    # As Django stores it: in UTC, without the zone.
    now = timezone.now().astimezone(datetime.UTC).replace(tzinfo=None).isoformat(" ")
    with closing(sqlite3.connect(database)) as opened:
        opened.execute(
            "UPDATE access_invitation SET cancelled_at = ?"
            " WHERE used_at IS NULL AND cancelled_at IS NULL",
            (now,),
        )
        if disconnect:
            opened.execute("UPDATE access_viewerdevice SET revoked = 1")
        opened.commit()


class Command(BaseCommand):
    # Translated when argparse reads it (a lazy text crashes `--help`).
    @property
    def help(self):
        return _("Restores a backup made by the backup command.")

    def add_arguments(self, parser):
        parser.add_argument("archive", help=_("The backup .zip file."))
        parser.add_argument(
            "--desconectar",
            action="store_true",
            help=_("Also disconnect every device, of relatives and of visitors."),
        )
        parser.add_argument(
            "--aceitar-incompleta",
            action="store_true",
            help=_("Restore also a backup that lacks photos or recordings of the family."),
        )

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
            return Path(settings.ENV_FILE).parent.joinpath(*parts)
        raise CommandError(
            _("This backup does not belong here (unexpected entry: %(name)s).") % {"name": name}
        )

    def left_out(self, name):
        """An older backup may still hold a folder that no longer travels."""
        parts = PurePosixPath(name.replace("\\", "/")).parts
        return len(parts) > 1 and parts[1].lower() in LEFT_OUT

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
            disconnect = options["desconectar"]
            has_database = self.restore(zipped, entries, disconnect, options["aceitar_incompleta"])
        self.stdout.write(self.style.SUCCESS(_("Backup restored.")))
        self.stdout.write(_("Start the site again (servir), so it reads the restored .env."))
        if has_database:
            self.say_what_came_back(disconnect)
        elif disconnect:
            self.stdout.write(_("This backup has no database: no device was disconnected."))

    def say_what_came_back(self, disconnect):
        self.stdout.write(
            _(
                "Check the accounts in the panel: an account suspended after this backup "
                "is active again."
            )
        )
        self.stdout.write(
            _("The family password is the one that was in use when the backup was made.")
        )
        if not disconnect:
            self.stdout.write(
                _(
                    "The devices disconnected after this backup are connected again. To disconnect "
                    "every device, run the same command again with --desconectar at the end."
                )
            )

    def restore(self, zipped, entries, disconnect, accept_incomplete):
        """Prepare everything in a folder apart, and only then swap it with what is here.

        True when the backup has a database: accounts, devices and the family password.
        """
        # Beside the data folder: the same disk, so it can be moved in one step.
        work = Path(settings.ENV_FILE).parent / f"restaurar-{secrets.token_hex(4)}"
        # Not mkdtemp: on Windows only this account could then read the restored data.
        work.mkdir()
        owner_only(work, 0o700)
        new, old = work / "new", work / "old"
        new.mkdir()
        old.mkdir()
        try:
            self.extract(zipped, entries, new)
            names = [name for name in FOLDERS if (new / name).is_dir()]
            for name in names:
                database = new / name / FOLDERS[name]
                self.prepare_database(database)
                # After the update: an older database gets these tables from it.
                self.close_invitations(database, disconnect)
                self.check_files(database, accept_incomplete)
            self.save_what_is_there(names)
            self.put_in_place(new, old)
            remove_folder(old)
        finally:
            remove_folder(new)
            # Only what could not be put back is still in "old": then it stays.
            for folder in (old, work):
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
        return bool(names)

    def extract(self, zipped, entries, new):
        project = Path(settings.ENV_FILE).parent
        try:
            for info, target in entries:
                path = new / target.relative_to(project)
                # Checked in the new folder: the one in use may hold links to another disk.
                if target != settings.ENV_FILE:
                    folder = new / target.relative_to(project).parts[0]
                    if folder.resolve() not in path.resolve().parents:
                        raise self.unsafe(info.filename)
                if info.is_dir():
                    path.mkdir(parents=True, exist_ok=True)
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(zipped.read(info))
                if target == settings.ENV_FILE:
                    owner_only(path)
        except CommandError:
            raise
        except Exception as error:
            raise CommandError(
                _("The backup could not be read (%(error)s). Nothing was replaced.")
                % {"error": error}
            )

    def prepare_database(self, database):
        """Refuse the database of a newer version; bring an older one up to date."""
        if not database.is_file():
            raise CommandError(
                _("The backup has no database (%(file)s). Nothing was replaced.")
                % {"file": f"{database.parent.name}/{database.name}"}
            )
        try:
            check_database(database)
            # Without the table of migrations it is not a database of this site: an error.
            applied = applied_migrations(database)
            migrations = MigrationLoader(None).disk_migrations
            # A migration that joins old ones ("squashed") knows their names.
            known = set(migrations).union(*(m.replaces for m in migrations.values()))
            if applied - known:
                names = ", ".join(sorted(".".join(migration) for migration in applied - known))
                raise CommandError(
                    _(
                        "The backup is from a newer version of Raízes (it has %(names)s). "
                        "Update the code first and try again. Nothing was replaced."
                    )
                    % {"names": names}
                )
            if set(migrations) - applied:
                # As `instalar` does. Here on the copy: a failure touches nothing.
                with connected(database) as alias:
                    call_command("migrate", database=alias, interactive=False, verbosity=0)
                self.stdout.write(
                    _("The backup is from an older version: its database was updated.")
                )
        except (sqlite3.Error, DatabaseError) as error:
            raise CommandError(
                _("The database of the backup cannot be used (%(error)s). Nothing was replaced.")
                % {"error": error}
            )

    def check_files(self, database, accept_incomplete):
        """Refuse a backup that lacks a photo the family uses, unless that was accepted."""
        try:
            missing = missing_files(database, database.parent / "media")
        except sqlite3.Error as error:
            raise CommandError(
                _("The database of the backup cannot be used (%(error)s). Nothing was replaced.")
                % {"error": error}
            )
        if not missing:
            return
        if not accept_incomplete:
            raise CommandError(
                _(
                    "The backup lacks these files of the family:%(files)s\nNothing was replaced. Use "
                    "another backup, or add --aceitar-incompleta at the end to restore it without them."
                )
                % {"files": listed(missing)}
            )
        self.stdout.write(
            _("Restored without these files of the family:%(files)s") % {"files": listed(missing)}
        )

    def close_invitations(self, database, disconnect):
        try:
            close_invitations(database, disconnect)
        except sqlite3.Error as error:
            raise CommandError(
                _(
                    "The invitations of the backup could not be cancelled (%(error)s). Nothing was "
                    "replaced. Check that the disk is not full and try again, or use another backup."
                )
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

    def say_damaged(self):
        self.stdout.write(
            _("The database that was here is damaged. It was saved as it is, and the restore goes on.")
        )

    def save_what_is_there(self, names):
        project = Path(settings.ENV_FILE).parent
        # A backup with only .env: it is saved together with the family in use.
        for name in names or [settings.DATA_DIR.name]:
            folder = project / name
            if settings.ENV_FILE.is_file() or (folder.is_dir() and any(folder.iterdir())):
                saved, _missing = make_backup("antes-de-restaurar", folder, folder / FOLDERS[name], self.say_damaged)
                self.stdout.write(
                    _("What was there before was saved first in %(file)s.") % {"file": saved}
                )
