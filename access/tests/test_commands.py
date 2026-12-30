"""Commands to install, serve, back up and restore (never touching data/ or demo/)."""
import datetime
import errno
import io
import logging
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import zipfile
import zlib
from contextlib import closing
from pathlib import Path
from unittest import mock, skipUnless

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.db import DatabaseError, connections
from django.db.migrations.loader import MigrationLoader
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import translation
from django.utils.translation import gettext
from PIL import Image

from access.management.commands import restaurar
from access.management.commands.backup import snapshot
from access.models import SiteSettings
from access.passwords import generate_admin_password
from access.tests.test_settings import BASE_DIR, ENV_NAMES
from config.env import get_or_create_secret_key, set_env_values
from config.files import ATTEMPTS, rename
from family.demo import make_tone
from family.images import make_clean_copy, make_variant
from family.models import Clip, Person, Photo, Recipe

EMAIL = "dona@example.com"
# What restaurar says of a backup made before the newest migrations.
DAMAGED = (
    "The database that was here is damaged. It was saved as it is, and the restore goes on."
)
BUSY = (
    "Another program is using the database. Nothing was saved. "
    "Close it, or wait a moment, and try again."
)
OLDER = "The backup is from an older version: its database was updated."


def run(name, *args, **options):
    out = io.StringIO()
    call_command(name, *args, stdout=out, stderr=io.StringIO(), **options)
    return out.getvalue()


def password_in(text, user):
    """The word of the text that is the user's password."""
    for word in text.split():
        word = word.strip(".,:;")
        if user.check_password(word):
            return word
    return None


class TempProject:
    """A temporary data folder, .env and backups folder, in place of the real ones."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.env = self.root / ".env"
        self.backups = self.root / "backups"
        override = override_settings(
            DATA_DIR=self.data,
            DATABASE_FILE=self.data / "raizes.sqlite3",
            ENV_FILE=self.env, RAIZES_BACKUP_DIR=self.backups
        )
        override.enable()
        self.addCleanup(override.disable)


class PasswordTests(SimpleTestCase):
    def test_generated_password_is_strong(self):
        first, second = generate_admin_password(), generate_admin_password()

        self.assertEqual(len(first), 16)
        self.assertTrue(first.isalnum())
        self.assertFalse(set(first + second) & set("0O1lI"))
        self.assertNotEqual(first, second)


@override_settings(RAIZES_EMAIL_CONFIGURED=True, RAIZES_DATASET="real")
class InstallTests(TempProject, TestCase):
    def install(self, **extra):
        options = dict(
            family_name="Família Teste",
            language="es",
            email=EMAIL,
            view_password="senha-da-familia",
            no_input=True,
        )
        options.update(extra)
        return run("instalar", **options)

    def test_install_creates_the_admin_and_e_mails_the_password(self):
        self.install()

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [EMAIL])
        user = get_user_model().objects.get(email=EMAIL)
        self.assertTrue(user.is_superuser and user.is_staff)
        self.assertEqual(user.username, EMAIL)
        password = password_in(message.body, user)
        self.assertTrue(password)
        # In the chosen language (es), speaking to the reader as "tú".
        self.assertEqual(message.subject, "La contraseña de tu panel de Raízes")
        self.assertIn("El panel está en /painel/. Entra con este correo", message.body)
        self.assertTrue(self.client.login(username=EMAIL, password=password))
        self.assertEqual(self.client.get("/painel/").status_code, 200)

    def test_install_ends_in_the_chosen_language(self):
        output = self.install()

        self.assertIn("El sitio se abre en el idioma elegido.", output)
        self.assertIn("La contraseña del panel fue enviada a", output)

    def test_install_sets_the_view_password_and_the_family_name(self):
        self.install()

        site = SiteSettings.get()
        self.assertTrue(site.check_view_password("senha-da-familia"))
        self.assertEqual(site.family_name, "Família Teste")
        env = self.env.read_text(encoding="utf-8")
        self.assertIn("RAIZES_LANGUAGE=es", env)
        self.assertIn("Família Teste", env)
        self.assertNotIn("senha-da-familia", env)

    def test_install_turns_debug_off_in_env(self):
        self.install()

        self.assertIn("RAIZES_DEBUG=false", self.env.read_text(encoding="utf-8"))

    def test_failed_env_write_creates_nothing(self):
        with mock.patch(
            "access.management.commands.instalar.set_env_values", side_effect=OSError("read-only")
        ):
            with self.assertRaises(CommandError):
                self.install()

        self.assertFalse(get_user_model().objects.exists())
        self.assertFalse(SiteSettings.get().has_view_password)
        self.assertEqual(mail.outbox, [])

    def test_install_writes_the_real_family_and_never_loads_the_invented_one(self):
        with mock.patch(
            "access.management.commands.instalar.call_command", wraps=call_command
        ) as called, mock.patch("access.management.commands.instalar.subprocess.run") as rerun:
            self.install()

        self.assertIn("RAIZES_DATASET=real", self.env.read_text(encoding="utf-8"))
        self.assertEqual([c.args[0] for c in called.call_args_list], ["migrate"])
        rerun.assert_not_called()

    @override_settings(RAIZES_DATASET="demo")
    def test_demo_flag_keeps_the_invented_family(self):
        with mock.patch(
            "access.management.commands.instalar.call_command", wraps=call_command
        ) as called, mock.patch("access.management.commands.instalar.subprocess.run") as rerun:
            self.install(demo=True)

        self.assertIn("RAIZES_DATASET=demo", self.env.read_text(encoding="utf-8"))
        self.assertTrue(get_user_model().objects.filter(email=EMAIL).exists())
        self.assertEqual([c.args[0] for c in called.call_args_list], ["migrate"])
        rerun.assert_not_called()

    @override_settings(RAIZES_DATASET="demo")
    def test_without_the_demo_flag_it_starts_again_on_the_real_family(self):
        with mock.patch(
            "access.management.commands.instalar.subprocess.run",
            return_value=subprocess.CompletedProcess([], 0),
        ) as rerun:
            self.install()

        (command,), options = rerun.call_args
        self.assertEqual(command[:4], [sys.executable, "-m", "django", "instalar"])
        self.assertIn("--no-input", command)
        self.assertEqual(command[command.index("--email") + 1], EMAIL)
        self.assertNotIn("--demo", command)
        self.assertEqual(options["env"]["RAIZES_DATASET"], "real")
        # Nothing was written in the invented family's database or in .env.
        self.assertFalse(get_user_model().objects.exists())
        self.assertFalse(self.env.exists())

    @override_settings(RAIZES_DATASET="demo")
    def test_a_failed_new_start_is_an_error(self):
        with mock.patch(
            "access.management.commands.instalar.subprocess.run",
            return_value=subprocess.CompletedProcess([], 1),
        ), self.assertRaises(CommandError):
            self.install()

    def test_install_keeps_the_other_lines_of_env(self):
        self.env.write_text("# mine\nRAIZES_SECRET_KEY='x#y'\nRAIZES_LANGUAGE=pt-br\n", "utf-8")

        self.install()

        env = self.env.read_text(encoding="utf-8")
        self.assertIn("# mine\nRAIZES_SECRET_KEY='x#y'\n", env)
        self.assertEqual(env.count("RAIZES_LANGUAGE"), 1)

    def test_install_refuses_a_second_admin_with_the_same_e_mail(self):
        self.install()

        with self.assertRaises(CommandError):
            self.install(email="DONA@example.com")
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_install_refuses_a_short_view_password_and_a_wrong_language(self):
        for extra in ({"view_password": "curta"}, {"view_password": "   "}, {"language": "fr"}):
            with self.subTest(extra=extra), self.assertRaises(CommandError):
                self.install(**extra)
        self.assertFalse(get_user_model().objects.exists())
        self.assertFalse(self.env.exists())

    def test_install_without_input_needs_every_option(self):
        with self.assertRaises(CommandError):
            run("instalar", no_input=True, email=EMAIL)

    def test_failed_e_mail_prints_the_password_once_and_explains(self):
        with mock.patch(
            "access.management.commands.instalar.send_mail", side_effect=OSError("down")
        ), self.assertLogs(level="DEBUG") as logs:
            logging.getLogger("probe").debug("probe")
            output = self.install()

        user = get_user_model().objects.get(email=EMAIL)
        password = password_in(output, user)
        self.assertTrue(password)
        self.assertEqual(output.count(password), 1)
        self.assertIn("manual/email.md", output)
        self.assertNotIn(password, "\n".join(logs.output))

    @override_settings(RAIZES_EMAIL_CONFIGURED=False)
    def test_without_e_mail_settings_the_password_is_shown_and_never_written_to_a_file(self):
        output = self.install()

        user = get_user_model().objects.get(email=EMAIL)
        password = password_in(output, user)
        self.assertTrue(password)
        self.assertEqual(output.count(password), 1)
        # Not even to the folder of e-mail files.
        self.assertEqual(mail.outbox, [])

    def test_interactive_install_asks_twice_with_getpass(self):
        answers = iter(["Família Teste", "pt-br", EMAIL])
        with mock.patch("builtins.input", lambda prompt="": next(answers)), mock.patch(
            "getpass.getpass", side_effect=["senha-da-familia", "senha-da-familia"]
        ) as asked:
            run("instalar")

        self.assertEqual(asked.call_count, 2)
        self.assertTrue(SiteSettings.get().check_view_password("senha-da-familia"))

    def test_interactive_install_refuses_passwords_that_differ(self):
        answers = iter(["Família Teste", "pt-br", EMAIL])
        with mock.patch("builtins.input", lambda prompt="": next(answers)), mock.patch(
            "getpass.getpass", side_effect=["senha-da-familia", "outra-senha-aqui"]
        ):
            with self.assertRaises(CommandError):
                run("instalar")
        self.assertFalse(get_user_model().objects.exists())


FRESH_SETTINGS = """
from config.settings import *  # noqa: F401,F403

ENV_FILE = ROOT / ".env"
DATA_DIR = ROOT / "demo"
DATA_DIR.mkdir(exist_ok=True)
DATABASE_FILE = DATA_DIR / "demo.sqlite3"
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": DATABASE_FILE}}
MEDIA_ROOT = DATA_DIR / "media"
RAIZES_CACHE_DIR = DATA_DIR / "cache"
RAIZES_HISTORY_FILE = DATA_DIR / "export-history.json"
RAIZES_BACKUP_DIR = ROOT / "backups"
EMAIL_FILE_PATH = DATA_DIR / "emails"
"""


class FreshCloneInstallTests(SimpleTestCase):
    """`instalar` on a computer where the database does not exist yet."""

    def test_install_works_on_a_database_that_was_never_created(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "fresh_settings.py").write_text(
            f"from pathlib import Path\nROOT = Path({str(root)!r})\n" + FRESH_SETTINGS, "utf-8"
        )
        env = {name: value for name, value in os.environ.items() if not name.startswith("RAIZES_")}
        env.update({name: "" for name in ENV_NAMES})
        env.update(
            RAIZES_SECRET_KEY="only-for-this-test",
            RAIZES_DATASET="demo",
            DJANGO_SETTINGS_MODULE="fresh_settings",
            PYTHONPATH=os.pathsep.join([str(root), str(BASE_DIR)]),
        )
        result = subprocess.run(
            [sys.executable, "-m", "django", "instalar", "--no-input", "--demo",
             "--family-name", "Família Carvalho Figueira", "--language", "es",
             "--email", EMAIL, "--view-password", "senha-da-familia"],
            cwd=BASE_DIR, env=env, capture_output=True, text=True, timeout=120,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        database = sqlite3.connect(root / "demo" / "demo.sqlite3")
        try:
            emails = database.execute("select email from auth_user").fetchall()
        finally:
            database.close()
        self.assertEqual(emails, [(EMAIL,)])
        self.assertIn("RAIZES_LANGUAGE=es", (root / ".env").read_text("utf-8"))


class RenameTests(SimpleTestCase):
    """An antivirus may hold a file just written for a moment."""

    def rename(self, failures, system):
        source = mock.Mock()
        source.rename.side_effect = [PermissionError("held")] * failures + [None]
        with (
            mock.patch("config.files.os.name", system),
            mock.patch("config.files.time.sleep") as sleep,
        ):
            try:
                rename(source, "target")
            finally:
                self.tries, self.pauses = source.rename.call_count, sleep.call_count

    def test_windows_tries_again_for_a_while(self):
        self.rename(3, "nt")
        self.assertEqual((self.tries, self.pauses), (4, 3))

        with self.assertRaises(PermissionError):
            self.rename(ATTEMPTS, "nt")
        self.assertEqual(self.tries, ATTEMPTS)

    def test_elsewhere_it_fails_at_once(self):
        with self.assertRaises(PermissionError):
            self.rename(1, "posix")
        self.assertEqual(self.tries, 1)


class BackupTests(TempProject, SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The tests refuse a database they do not know: the one inside a backup.
        cls.databases = cls.databases | {restaurar.ALIAS}

    def fill(self):
        database = sqlite3.connect(self.data / "raizes.sqlite3")
        database.execute("create table person (name text)")
        database.executemany("insert into person values (?)", [("Ana",), ("Rui",)])
        # As if it were up to date: running all the migrations each time is slow.
        database.execute("create table django_migrations (app text, name text, applied text)")
        database.executemany(
            "insert into django_migrations values (?, ?, '')", MigrationLoader(None).disk_migrations
        )
        # What restaurar edits in the copy.
        database.execute("create table access_invitation (used_at text, cancelled_at text)")
        database.execute("create table access_viewerdevice (revoked integer)")
        database.commit()
        database.close()
        (self.data / "media").mkdir()
        (self.data / "media" / "foto.jpg").write_bytes(b"jpeg-bytes")
        (self.data / "cache").mkdir()
        (self.data / "cache" / "small.jpg").write_bytes(b"copy")
        self.env.write_text("RAIZES_LANGUAGE=es\n", "utf-8")

    def rows(self):
        database = sqlite3.connect(self.data / "raizes.sqlite3")
        try:
            return database.execute("select name from person order by name").fetchall()
        finally:
            database.close()

    def make_backup(self):
        run("backup")
        (archive,) = self.backups.glob("raizes-*.zip")
        return archive

    def empty_data(self):
        for path in sorted(self.data.rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()

    def test_backup_and_restore_keep_everything(self):
        self.fill()
        archive = self.make_backup()
        with zipfile.ZipFile(archive) as zipped:
            names = zipped.namelist()
        self.assertIn(".env", names)
        self.assertFalse([name for name in names if "cache" in name])
        self.assertRegex(archive.name, r"^raizes-real-\d{4}-\d{2}-\d{2}-\d{6}\.zip$")

        self.empty_data()
        self.env.unlink()
        run("restaurar", str(archive))

        self.assertEqual(self.rows(), [("Ana",), ("Rui",)])
        self.assertEqual((self.data / "media" / "foto.jpg").read_bytes(), b"jpeg-bytes")
        self.assertEqual(self.env.read_text("utf-8"), "RAIZES_LANGUAGE=es\n")
        self.assertFalse((self.data / "cache").exists())

    def test_the_emails_folder_is_neither_saved_nor_restored(self):
        # Without a mail server the password reset links are written there.
        self.fill()
        (self.data / "emails").mkdir()
        (self.data / "emails" / "reset.log").write_text("https://x/reset/secret", "utf-8")
        archive = self.make_backup()
        with zipfile.ZipFile(archive) as zipped:
            self.assertFalse([name for name in zipped.namelist() if "emails" in name])

        # A backup from before this rule still has them.
        with zipfile.ZipFile(archive, "a") as zipped:
            zipped.writestr("data/emails/old.log", "https://x/reset/old")
        self.empty_data()
        run("restaurar", str(archive))

        self.assertFalse((self.data / "emails").exists())

    def test_restore_overwrites_and_first_saves_what_was_there(self):
        self.fill()
        archive = self.make_backup()
        (self.data / "media" / "foto.jpg").write_bytes(b"newer")

        output = run("restaurar", str(archive))

        self.assertEqual((self.data / "media" / "foto.jpg").read_bytes(), b"jpeg-bytes")
        (safety,) = self.backups.glob("antes-de-restaurar-*.zip")
        self.assertIn(safety.name, output)
        with zipfile.ZipFile(safety) as zipped:
            self.assertEqual(zipped.read("data/media/foto.jpg"), b"newer")

    def contents(self):
        """Every file of the data folder and .env, to see that nothing changed."""
        files = [path for path in (self.env, *self.data.rglob("*")) if path.is_file()]
        return {path.relative_to(self.root).as_posix(): path.read_bytes() for path in files}

    def test_what_is_not_in_the_backup_leaves_and_stays_in_the_safety_copy(self):
        self.fill()
        archive = self.make_backup()
        (self.data / "media" / "later.jpg").write_bytes(b"added later")

        run("restaurar", str(archive))

        self.assertFalse((self.data / "media" / "later.jpg").exists())
        (safety,) = self.backups.glob("antes-de-restaurar-*.zip")
        with zipfile.ZipFile(safety) as zipped:
            self.assertEqual(zipped.read("data/media/later.jpg"), b"added later")
        self.assertEqual(sorted(self.backups.iterdir()), sorted([archive, safety]))

    def test_the_env_is_saved_first_even_without_a_data_folder(self):
        self.fill()
        archive = self.make_backup()
        self.empty_data()
        self.data.rmdir()
        self.env.write_text("RAIZES_EMAIL_USER=typed@example.com\n", "utf-8")

        run("restaurar", str(archive))

        (safety,) = self.backups.glob("antes-de-restaurar-*.zip")
        with zipfile.ZipFile(safety) as zipped:
            self.assertIn(b"typed@example.com", zipped.read(".env"))

    def test_a_damaged_backup_changes_nothing(self):
        self.fill()
        archive = self.make_backup()
        content = archive.read_bytes()
        # The last file of the data folder, so that others were already read.
        place = content.index(b"data/raizes.sqlite3") + 60
        archive.write_bytes(content[:place] + b"damaged" + content[place + 7 :])
        with zipfile.ZipFile(archive) as zipped, self.assertRaises((zipfile.BadZipFile, zlib.error)):
            zipped.read("data/raizes.sqlite3")
        before = self.contents()

        with self.assertRaises(CommandError):
            run("restaurar", str(archive))

        self.assertEqual(self.contents(), before)
        self.assertEqual(list(self.backups.iterdir()), [archive])

    def test_a_backup_without_a_database_changes_nothing(self):
        self.fill()
        archive = self.root / "photos.zip"
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.writestr("data/media/foto.jpg", "x")
        before = self.contents()

        with self.assertRaises(CommandError):
            run("restaurar", str(archive))

        self.assertEqual(self.contents(), before)

    def test_a_restore_that_fails_half_way_puts_everything_back(self):
        self.fill()
        archive = self.make_backup()
        (self.data / "media" / "later.jpg").write_bytes(b"added later")
        self.env.write_text("RAIZES_LANGUAGE=pt-br\n", "utf-8")
        before = self.contents()
        # Each time it fails one step later: .env and the data folder, out and in.
        for step in range(1, 5):
            with self.subTest(step=step):
                calls = []

                def fail_once(source, target):
                    calls.append(target)
                    if len(calls) == step:
                        raise OSError("in use")
                    source.rename(target)

                with (
                    mock.patch("config.files.rename", side_effect=fail_once),
                    mock.patch.object(restaurar.Command, "save_what_is_there"),
                    self.assertRaisesRegex(CommandError, "in use"),
                ):
                    run("restaurar", str(archive))

                self.assertEqual(self.contents(), before)
                self.assertEqual(list(self.root.glob("restaurar-*")), [])

    def test_what_cannot_be_put_back_is_kept_and_its_place_is_said(self):
        self.fill()
        archive = self.make_backup()
        calls = []

        def fail_from_the_fourth(source, target):
            calls.append(target)
            if len(calls) >= 4:
                raise OSError("in use")
            source.rename(target)

        with (
            mock.patch("config.files.rename", side_effect=fail_from_the_fourth),
            mock.patch.object(restaurar.Command, "save_what_is_there"),
            self.assertRaises(CommandError) as caught,
        ):
            run("restaurar", str(archive))

        (kept,) = self.root.glob("restaurar-*/old")
        self.assertIn(str(kept), str(caught.exception))
        self.assertTrue((kept / "data" / "raizes.sqlite3").is_file())

    def test_the_backups_may_be_on_another_disk(self):
        self.fill()
        archive = self.make_backup()
        rename = Path.rename

        def refuse_another_disk(source, target):
            if (self.backups in source.parents) != (self.backups in Path(target).parents):
                raise OSError(errno.EXDEV, "another disk")
            return rename(source, target)

        with mock.patch.object(Path, "rename", refuse_another_disk):
            run("restaurar", str(archive))

        self.assertEqual(self.rows(), [("Ana",), ("Rui",)])
        self.assertEqual(list(self.root.glob("restaurar-*")), [])

    def link(self, link, folder):
        """A folder that is really somewhere else (on Windows, a junction: no special rights)."""
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(folder), str(link))
        else:
            link.symlink_to(folder, target_is_directory=True)

    def test_photos_on_another_disk_are_saved_and_never_deleted(self):
        self.fill()
        elsewhere = self.root / "elsewhere"
        (self.data / "media").rename(elsewhere)
        self.link(self.data / "media", elsewhere)
        archive = self.make_backup()
        with zipfile.ZipFile(archive) as zipped:
            self.assertEqual(zipped.read("data/media/foto.jpg"), b"jpeg-bytes")
        (elsewhere / "later.jpg").write_bytes(b"added later")

        run("restaurar", str(archive))

        # The restored photos are in a normal folder; the ones of the other disk stay there.
        self.assertEqual((self.data / "media").resolve(), self.data.resolve() / "media")
        self.assertEqual([p.name for p in (self.data / "media").iterdir()], ["foto.jpg"])
        self.assertEqual(sorted(p.name for p in elsewhere.iterdir()), ["foto.jpg", "later.jpg"])
        self.assertEqual(list(self.root.glob("restaurar-*")), [])

    def test_a_link_that_goes_round_in_circles_does_not_trap_the_backup(self):
        self.fill()
        self.link(self.data / "media" / "again", self.data / "media")

        with zipfile.ZipFile(self.make_backup()) as zipped:
            photos = [name for name in zipped.namelist() if name.endswith(".jpg")]

        self.assertEqual(photos, ["data/media/foto.jpg"])

    def damage(self, start):
        """Write over the database of the data folder, from this byte on."""
        database = self.data / "raizes.sqlite3"
        content = database.read_bytes()
        database.write_bytes(content[:start] + b"\xff" * (len(content) - start))
        return database.read_bytes()

    def test_a_damaged_database_does_not_block_the_restore(self):
        # That is when a backup is needed. 0: not even a database; 4096: one with broken pages.
        for start in (0, 4096):
            with self.subTest(start=start):
                self.empty_data()
                self.fill()
                archive = self.make_backup()
                damaged = self.damage(start)
                (self.data / "raizes.sqlite3-journal").write_bytes(b"journal")

                output = run("restaurar", str(archive))

                self.assertEqual(self.rows(), [("Ana",), ("Rui",)])
                self.assertIn(gettext(DAMAGED), output)
                (safety,) = self.backups.glob("antes-de-restaurar-*.zip")
                with zipfile.ZipFile(safety) as zipped:
                    self.assertEqual(zipped.read("data/raizes.sqlite3"), damaged)
                    self.assertEqual(zipped.read("data/raizes.sqlite3-journal"), b"journal")
                    self.assertIn("data/media/foto.jpg", zipped.namelist())
                safety.unlink()
                archive.unlink()

    def test_backup_refuses_a_damaged_database(self):
        for start in (0, 4096):
            with self.subTest(start=start):
                self.empty_data()
                self.fill()
                self.damage(start)

                with self.assertRaises(CommandError):
                    run("backup")

                self.assertEqual(list(self.backups.glob("*")), [])

    def test_backup_without_a_database_is_refused(self):
        self.env.write_text("RAIZES_LANGUAGE=es\n", "utf-8")
        for make in (lambda: None, (self.data / "raizes.sqlite3").touch):
            make()
            with self.assertRaisesRegex(CommandError, "raizes.sqlite3"):
                run("backup")
        self.assertFalse(self.backups.exists())

    def test_a_backup_with_a_useless_database_changes_nothing(self):
        self.fill()
        good = (self.data / "raizes.sqlite3").read_bytes()
        before = self.contents()
        broken_pages = good[:4096] + b"\xff" * (len(good) - 4096)
        for case, content in {"empty": b"", "text": b"x" * 5000, "pages": broken_pages}.items():
            with self.subTest(case=case):
                archive = self.root / "bad.zip"
                with zipfile.ZipFile(archive, "w") as zipped:
                    zipped.writestr("data/raizes.sqlite3", content)

                with self.assertRaises(CommandError):
                    run("restaurar", str(archive))

                self.assertEqual(self.contents(), before)
                self.assertFalse(self.backups.exists())

    def test_a_busy_database_stops_the_backup_after_a_while(self):
        self.fill()
        with closing(sqlite3.connect(self.data / "raizes.sqlite3")) as busy:
            busy.execute("begin exclusive")
            with (
                mock.patch("access.management.commands.backup.PATIENCE", 0.3),
                self.assertRaisesMessage(CommandError, gettext(BUSY)),
            ):
                run("backup")
        self.assertEqual(list(self.backups.glob("*")), [])

    def test_a_photo_dated_before_1980_is_saved(self):
        self.fill()
        os.utime(self.data / "media" / "foto.jpg", (0, 0))

        with zipfile.ZipFile(self.make_backup()) as zipped:
            self.assertEqual(zipped.read("data/media/foto.jpg"), b"jpeg-bytes")

    def test_emails_and_cache_stay_out_in_any_case(self):
        self.fill()
        (self.data / "Emails").mkdir()
        (self.data / "Emails" / "reset.log").write_text("secret", "utf-8")
        archive = self.make_backup()
        with zipfile.ZipFile(archive, "a") as zipped:
            self.assertFalse([name for name in zipped.namelist() if "mails" in name])
            zipped.writestr("data/EMAILS/old.log", "secret")
            zipped.writestr("data/Cache/old.jpg", "copy")

        self.empty_data()
        run("restaurar", str(archive))

        self.assertEqual(sorted(p.name for p in self.data.iterdir()), ["media", "raizes.sqlite3"])

    def test_a_folder_that_cannot_be_read_stops_the_backup(self):
        self.fill()
        scandir = os.scandir

        def refuse_media(folder="."):
            # Erasing a temporary folder asks with a number (an open folder), not a path.
            if not isinstance(folder, int) and Path(folder).name == "media":
                raise PermissionError(errno.EACCES, "no access", str(folder))
            return scandir(folder)

        with mock.patch("os.scandir", refuse_media), self.assertRaisesRegex(CommandError, "media"):
            run("backup")

        self.assertEqual(list(self.backups.glob("*")), [])

    # ----- A backup that lacks files the family uses -----

    def lose_a_photo(self):
        """A family with four files in the database; one photo is not on the disk."""
        self.fill_with_the_real_tables()
        with closing(sqlite3.connect(self.data / "raizes.sqlite3")) as database:
            database.execute(
                "insert into family_photo (id, image, date, caption, has_unidentified_people, created_at)"
                " values (7, 'photos/praia.jpg', '', '', 0, '2026-01-01'),"
                " (8, 'photos/festa.jpg', '', '', 0, '2026-01-01')"
            )
            database.execute(
                "insert into family_clip (id, file, caption, date, created_at)"
                " values (3, 'clips/avo.mp3', '', '', '2026-01-01')"
            )
            database.commit()
        for name in ("photos/festa.jpg", "clips/avo.mp3"):
            path = self.data / "media" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"content")

    def incomplete_backup(self):
        with translation.override("en"), self.assertRaises(CommandError) as caught:
            run("backup")
        (archive,) = self.backups.glob("*.zip")
        return archive, str(caught.exception)

    def test_a_backup_without_a_photo_in_use_is_kept_but_is_not_a_success(self):
        self.lose_a_photo()

        archive, message = self.incomplete_backup()

        self.assertRegex(archive.name, r"^raizes-real-incompleta-\d{4}-")
        self.assertIn(archive.name, message)
        self.assertIn("photos/praia.jpg", message)
        self.assertIn("photo 7", message)
        self.assertNotIn("festa.jpg", message)
        with zipfile.ZipFile(archive) as zipped:
            self.assertIn("data/media/photos/festa.jpg", zipped.namelist())

    def test_a_backup_without_a_recording_in_use_names_it(self):
        self.lose_a_photo()
        (self.data / "media" / "clips" / "avo.mp3").unlink()

        _archive, message = self.incomplete_backup()

        self.assertIn("audio or video clip 3: clips/avo.mp3", message)

    def test_an_incomplete_backup_is_only_restored_when_asked(self):
        self.lose_a_photo()
        archive, _message = self.incomplete_backup()
        # The copy here is the good one: it has the photo.
        (self.data / "media" / "photos" / "praia.jpg").write_bytes(b"found again")
        before = self.contents()

        with self.assertRaisesRegex(CommandError, "photos/praia.jpg"):
            run("restaurar", str(archive))

        self.assertEqual(self.contents(), before)
        self.assertEqual(list(self.backups.iterdir()), [archive])

        output = run("restaurar", str(archive), "--aceitar-incompleta")

        self.assertIn("photos/praia.jpg", output)
        self.assertFalse((self.data / "media" / "photos" / "praia.jpg").exists())
        self.assertTrue((self.data / "media" / "photos" / "festa.jpg").exists())

    def test_what_is_here_can_be_incomplete_when_a_good_backup_is_restored(self):
        self.lose_a_photo()
        photo = self.data / "media" / "photos" / "praia.jpg"
        photo.write_bytes(b"content")
        archive = self.make_backup()
        photo.unlink()

        run("restaurar", str(archive))

        self.assertEqual(photo.read_bytes(), b"content")
        (safety,) = self.backups.glob("antes-de-restaurar-*.zip")
        self.assertIn("incompleta", safety.name)

    # ----- Which family is saved -----

    def test_the_backup_says_which_family_it_saves(self):
        self.fill_with_the_real_tables()
        with translation.override("en"):
            output = run("backup")

        self.assertIn("REAL", output)
        self.assertIn("raizes.sqlite3", output)
        self.assertIn("0 people", output)

    def test_a_job_that_expects_another_family_stops(self):
        self.fill()

        with self.assertRaisesRegex(CommandError, "RAIZES_DATASET"):
            run("backup", "--familia", "demo")

        self.assertFalse(self.backups.exists())
        run("backup", "--familia", "real")
        self.assertEqual(len(list(self.backups.glob("raizes-real-*.zip"))), 1)

    def test_the_invented_family_is_not_saved_by_mistake_in_place_of_the_real_one(self):
        self.fill()
        demo = self.root / "demo"
        demo.mkdir()
        shutil.copy(self.data / "raizes.sqlite3", demo / "demo.sqlite3")
        with override_settings(DATA_DIR=demo, DATABASE_FILE=demo / "demo.sqlite3"):
            with self.assertRaisesRegex(CommandError, "RAIZES_DATASET=real"):
                run("backup")
            self.assertFalse(self.backups.exists())

            run("backup", "--familia", "demo")
            shutil.rmtree(self.data)
            self.assertEqual(len(list(self.backups.glob("raizes-demo-*.zip"))), 1)
            with mock.patch("access.management.commands.backup.datetime") as clock:
                clock.datetime.now.return_value = datetime.datetime(2030, 1, 1)
                run("backup")

        self.assertEqual(len(list(self.backups.glob("raizes-demo-*.zip"))), 2)

    def test_the_backup_env_wins_over_the_one_of_this_computer(self):
        self.fill()
        archive = self.make_backup()
        self.empty_data()
        # What `instalar` writes on the new computer.
        self.env.write_text("RAIZES_SECRET_KEY='new-computer'\nRAIZES_DATASET=real\n", "utf-8")

        run("restaurar", str(archive))

        self.assertEqual(self.env.read_text("utf-8"), "RAIZES_LANGUAGE=es\n")

    def test_a_real_family_backup_is_restored_where_the_invented_one_is_loaded(self):
        # On a new computer the invented family (demo/) is loaded until .env says otherwise.
        self.fill()
        self.env.write_text("RAIZES_DATASET=real\n", "utf-8")
        archive = self.make_backup()
        # A fresh copy: only the secret key made by the first command.
        self.empty_data()
        self.env.write_text("RAIZES_SECRET_KEY='new-computer'\n", "utf-8")
        demo = self.root / "demo"
        demo.mkdir()
        with override_settings(DATA_DIR=demo, DATABASE_FILE=demo / "demo.sqlite3"):
            run("restaurar", str(archive))

        self.assertEqual(self.rows(), [("Ana",), ("Rui",)])
        self.assertEqual(self.env.read_text("utf-8"), "RAIZES_DATASET=real\n")

    def test_restore_removes_old_journal_files_of_the_database(self):
        self.fill()
        archive = self.make_backup()
        for suffix in ("-wal", "-shm", "-journal"):
            (self.data / f"raizes.sqlite3{suffix}").write_bytes(b"old pages")

        run("restaurar", str(archive))

        self.assertEqual(self.rows(), [("Ana",), ("Rui",)])
        self.assertEqual(sorted(p.name for p in self.data.glob("raizes.sqlite3*")), ["raizes.sqlite3"])

    def fill_with_the_real_tables(self, **up_to):
        """A database as `migrate` leaves it; the apps given go back to that migration."""
        with restaurar.connected(self.data / "raizes.sqlite3") as alias:
            for args in [(), *up_to.items()]:
                call_command("migrate", *args, database=alias, interactive=False, verbosity=0)

    def applied(self):
        database = sqlite3.connect(self.data / "raizes.sqlite3")
        try:
            return set(database.execute("select app, name from django_migrations"))
        finally:
            database.close()

    def test_a_backup_of_an_older_version_is_brought_up_to_date(self):
        self.fill_with_the_real_tables(family="0001")
        database = sqlite3.connect(self.data / "raizes.sqlite3")
        database.execute("insert into family_place (slug, name) values ('porto', 'Porto')")
        database.commit()
        database.close()
        self.assertNotIn(("family", "0002_photo_date_and_clips"), self.applied())
        archive = self.make_backup()

        output = run("restaurar", str(archive))

        self.assertLessEqual(set(MigrationLoader(None).disk_migrations), self.applied())
        database = sqlite3.connect(self.data / "raizes.sqlite3")
        self.addCleanup(database.close)
        self.assertEqual(database.execute("select name from family_place").fetchall(), [("Porto",)])
        self.assertIn(gettext(OLDER), output)
        self.assertNotIn(restaurar.ALIAS, connections.settings)

    def test_a_backup_of_this_version_is_restored_as_it_is(self):
        self.fill_with_the_real_tables()
        archive = self.make_backup()

        with mock.patch("access.management.commands.restaurar.call_command") as migrate:
            output = run("restaurar", str(archive))

        migrate.assert_not_called()
        self.assertNotIn(gettext(OLDER), output)

    def test_a_backup_of_a_newer_version_changes_nothing(self):
        self.fill_with_the_real_tables()
        database = sqlite3.connect(self.data / "raizes.sqlite3")
        database.execute(
            "insert into django_migrations (app, name, applied)"
            " values ('family', '0999_from_the_future', '2030-01-01')"
        )
        database.commit()
        database.close()
        archive = self.make_backup()
        before = self.contents()

        with self.assertRaisesRegex(CommandError, "family.0999_from_the_future"):
            run("restaurar", str(archive))

        self.assertEqual(self.contents(), before)
        self.assertEqual(list(self.backups.iterdir()), [archive])

    def test_a_database_that_cannot_be_updated_changes_nothing(self):
        self.fill()
        with closing(sqlite3.connect(self.data / "raizes.sqlite3")) as database:
            database.execute("delete from django_migrations where app = 'family'")
            database.commit()
        archive = self.make_backup()
        before = self.contents()

        with mock.patch(
            "access.management.commands.restaurar.call_command", side_effect=DatabaseError("boom")
        ):
            with self.assertRaisesRegex(CommandError, "boom"):
                run("restaurar", str(archive))

        self.assertEqual(self.contents(), before)
        self.assertEqual(list(self.backups.iterdir()), [archive])

    def test_restore_rejects_zip_slip_entries(self):
        bad_names = (
            "../evil.txt",
            "data/../../evil.txt",
            "/abs/evil.txt",
            "C:/evil.txt",
            "..\\evil.txt",
        )
        for bad in bad_names:
            with self.subTest(entry=bad):
                archive = self.root / "bad.zip"
                with zipfile.ZipFile(archive, "w") as zipped:
                    zipped.writestr("data/ok.txt", "fine")
                    zipped.writestr(bad, "evil")
                with self.assertRaises(CommandError):
                    run("restaurar", str(archive))
                self.assertFalse((self.root.parent / "evil.txt").exists())
                self.assertFalse((self.root / "evil.txt").exists())
                self.assertFalse((self.data / "ok.txt").exists())

    def test_backup_is_a_consistent_snapshot_without_journal_files(self):
        self.fill()
        (self.data / "raizes.sqlite3-wal").write_bytes(b"wal")
        (self.data / "raizes.sqlite3-shm").write_bytes(b"shm")
        (self.data / "raizes.sqlite3-journal").write_bytes(b"journal")
        archive = self.make_backup()

        with zipfile.ZipFile(archive) as zipped:
            names = zipped.namelist()
            self.assertIn("data/raizes.sqlite3", names)
            self.assertFalse([n for n in names if n.endswith(("-wal", "-shm", "-journal"))])
            copy = self.root / "copy.sqlite3"
            copy.write_bytes(zipped.read("data/raizes.sqlite3"))
        database = sqlite3.connect(copy)
        try:
            rows = database.execute("select name from person order by name").fetchall()
        finally:
            database.close()
        self.assertEqual(rows, [("Ana",), ("Rui",)])

    def test_backup_copies_other_db_files_as_they_are(self):
        self.fill()
        thumbs = self.data / "media" / "photos"
        thumbs.mkdir()
        (thumbs / "Thumbs.db").write_bytes(b"not sqlite at all")
        archive = self.make_backup()

        with zipfile.ZipFile(archive) as zipped:
            self.assertEqual(zipped.read("data/media/photos/Thumbs.db"), b"not sqlite at all")

    def snapshot_and_then(self, action):
        """Somebody works in the panel right after the database was copied."""

        def patched(source, destination):
            snapshot(source, destination)
            action()

        return mock.patch("access.management.commands.backup.snapshot", side_effect=patched)

    def test_every_photo_of_the_copied_database_is_in_the_backup(self):
        # The names are chosen to come before and after the database's.
        self.fill()

        def add_photos():
            for name in ("a.jpg", "z.jpg"):
                (self.data / name).write_bytes(b"new")
            with sqlite3.connect(self.data / "raizes.sqlite3") as database:
                database.execute("insert into person values ('Zoe')")
            database.close()

        with self.snapshot_and_then(add_photos):
            archive = self.make_backup()

        # The person added later is not in the copy; the later files may be.
        with zipfile.ZipFile(archive) as zipped:
            self.assertLessEqual({"data/a.jpg", "data/z.jpg"}, set(zipped.namelist()))
        self.empty_data()
        run("restaurar", str(archive))
        self.assertEqual(self.rows(), [("Ana",), ("Rui",)])

    def test_a_photo_deleted_during_the_copy_stops_the_backup_and_is_named(self):
        self.fill()

        with self.snapshot_and_then((self.data / "media" / "foto.jpg").unlink):
            with self.assertRaisesRegex(CommandError, "foto.jpg"):
                run("backup")

        self.assertEqual(list(self.backups.glob("*")), [])

    def test_a_backup_stopped_half_way_never_looks_like_a_good_one(self):
        self.fill()
        seen = []

        def stop():
            seen.extend(path.name for path in self.backups.iterdir())
            raise KeyboardInterrupt

        with self.snapshot_and_then(stop):
            with self.assertRaises(KeyboardInterrupt):
                run("backup")

        # Not even while it is being written (the power may go out).
        self.assertFalse([name for name in seen if name.endswith(".zip")])
        self.assertEqual(list(self.backups.glob("*")), [])

    def test_failed_backup_leaves_no_half_written_zip(self):
        self.fill()
        with mock.patch(
            "access.management.commands.backup.snapshot", side_effect=sqlite3.Error("boom")
        ):
            with self.assertRaises(CommandError):
                run("backup")

        self.assertEqual(list(self.backups.glob("*")), [])

    def test_backup_never_overwrites_an_existing_file(self):
        self.fill()
        self.make_backup()

        with self.assertRaises(CommandError):
            run("backup")
        self.assertEqual(len(list(self.backups.glob("raizes-*.zip"))), 1)

    def assertOwnerOnly(self, calls, path, mode):
        self.assertIn(mock.call(path, mode), calls)

    def test_backup_restore_and_env_are_for_the_owner_only(self):
        # Runs everywhere: the permissions are set (Windows has no such modes).
        self.fill()
        with mock.patch("config.env.os.chmod") as chmod:
            archive = self.make_backup()
            self.env.unlink()
            self.empty_data()
            run("restaurar", str(archive))
            set_env_values(self.env, {"RAIZES_LANGUAGE": "es"})
        calls = chmod.call_args_list
        self.assertOwnerOnly(calls, self.backups, 0o700)
        # Before the first byte: the file has another name until it is complete.
        self.assertOwnerOnly(calls, archive.with_name(f"{archive.name}.part"), 0o600)
        # Once by restaurar (before it is in place), once by set_env_values.
        self.assertEqual([call.args[1] for call in calls if call.args[0].name == ".env"], [0o600] * 2)

    def test_a_new_secret_key_is_written_for_the_owner_only(self):
        name = "RAIZES_KEY_ONLY_FOR_THIS_TEST"
        self.addCleanup(os.environ.pop, name, None)
        with mock.patch("config.env.os.chmod") as chmod:
            get_or_create_secret_key(self.env, name)

        chmod.assert_called_once_with(self.env, 0o600)
        self.assertIn(name, self.env.read_text("utf-8"))

    @skipUnless(os.name == "posix", "file modes are a POSIX thing")
    def test_backup_restore_and_env_modes_on_posix(self):
        self.fill()
        old_umask = os.umask(0o022)
        self.addCleanup(os.umask, old_umask)
        archive = self.make_backup()
        self.assertEqual(stat.S_IMODE(self.backups.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(archive.stat().st_mode), 0o600)
        self.env.unlink()
        self.empty_data()
        run("restaurar", str(archive))
        self.assertEqual(stat.S_IMODE(self.env.stat().st_mode), 0o600)

    def test_restore_rejects_a_colon_in_any_component(self):
        for bad in ("data/a.txt:stream", "data/sub:x/a.txt", "data/a/b:c"):
            with self.subTest(entry=bad):
                archive = self.root / "bad.zip"
                with zipfile.ZipFile(archive, "w") as zipped:
                    zipped.writestr(bad, "x")
                with self.assertRaises(CommandError):
                    run("restaurar", str(archive))

    def test_restore_rejects_a_missing_or_foreign_archive(self):
        with self.assertRaises(CommandError):
            run("restaurar", str(self.root / "nope.zip"))
        archive = self.root / "other.zip"
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.writestr("something/else.txt", "x")
        with self.assertRaises(CommandError):
            run("restaurar", str(archive))


@override_settings(
    ALLOWED_HOSTS=["localhost"], CSRF_TRUSTED_ORIGINS=[], RAIZES_PROXY_HEADER="",
    DEBUG=False, RAIZES_VIEW_GATE=True,
)
class ServeTests(SimpleTestCase):
    def serve(self, ip="192.168.0.7", **options):
        with mock.patch("waitress.serve") as serve, mock.patch(
            "access.management.commands.servir.network_ip", return_value=ip
        ), mock.patch("access.management.commands.servir.call_command") as collect:
            output = run("servir", **options)
        self.collect = collect
        return serve, output

    def test_static_files_are_collected_quietly_before_serving(self):
        self.serve()

        self.collect.assert_called_once_with("collectstatic", interactive=False, verbosity=0)

    @override_settings(DEBUG=False)
    def test_network_flag_allows_the_network_address_for_this_run(self):
        from django.conf import settings

        self.serve(rede=True, port=8123)

        self.assertIn("192.168.0.7", settings.ALLOWED_HOSTS)
        self.assertIn("localhost", settings.ALLOWED_HOSTS)
        self.assertNotIn("*", settings.ALLOWED_HOSTS)
        self.assertIn("http://192.168.0.7:8123", settings.CSRF_TRUSTED_ORIGINS)

    def test_local_serve_allows_no_network_address(self):
        from django.conf import settings

        self.serve()

        self.assertEqual(settings.ALLOWED_HOSTS, ["localhost"])

    @override_settings(DEBUG=False, RAIZES_PROXY_HEADER="CF-Connecting-IP")
    def test_network_flag_is_refused_behind_a_proxy(self):
        # Anybody on the network could then type the proxy's header.
        with mock.patch("waitress.serve") as serve, mock.patch(
            "access.management.commands.servir.call_command"
        ):
            with self.assertRaises(CommandError):
                run("servir", rede=True)
        serve.assert_not_called()

    def test_default_host_is_local_only(self):
        serve, output = self.serve()

        kwargs = serve.call_args.kwargs
        self.assertEqual((kwargs["host"], kwargs["port"], kwargs["threads"]), ("127.0.0.1", 8000, 8))
        self.assertIn("http://localhost:8000/", output)
        self.assertNotIn("192.168.0.7", output)

    @override_settings(DEBUG=True)
    def test_debug_on_refuses_to_start_on_any_host(self):
        # Even locally: a tunnel or a proxy may be publishing this computer.
        for options in ({"rede": True}, {"host": "0.0.0.0"}, {}, {"host": "127.0.0.1"}):
            with self.subTest(options=options), mock.patch("waitress.serve") as serve:
                with self.assertRaisesMessage(CommandError, "RAIZES_DEBUG=false"):
                    run("servir", **options)
                serve.assert_not_called()

    @override_settings(RAIZES_VIEW_GATE=False)
    def test_without_the_view_password_it_refuses_to_start(self):
        for options in ({"rede": True}, {}):
            with self.subTest(options=options), mock.patch("waitress.serve") as serve:
                with self.assertRaisesMessage(CommandError, "RAIZES_VIEW_GATE"):
                    run("servir", **options)
                serve.assert_not_called()

    def test_without_a_proxy_waitress_trusts_no_forwarded_header(self):
        serve, _output = self.serve()

        self.assertNotIn("trusted_proxy", serve.call_args.kwargs)

    def test_behind_a_proxy_waitress_trusts_only_the_local_proxy(self):
        for header, expected in (
            ("CF-Connecting-IP", {"x-forwarded-proto"}),
            ("X-Forwarded-For", {"x-forwarded-proto", "x-forwarded-for"}),
        ):
            with self.subTest(header=header), override_settings(RAIZES_PROXY_HEADER=header):
                serve, _output = self.serve()
                kwargs = serve.call_args.kwargs
                self.assertEqual(kwargs["trusted_proxy"], "127.0.0.1")
                self.assertEqual(set(kwargs["trusted_proxy_headers"]), expected)

    @override_settings(DEBUG=False)
    def test_network_flag_binds_everywhere_and_prints_both_addresses(self):
        serve, output = self.serve(rede=True, port=8123)

        self.assertEqual(serve.call_args.kwargs["host"], "0.0.0.0")
        self.assertIn("http://localhost:8123/", output)
        self.assertIn("http://192.168.0.7:8123/", output)

    def test_port_can_be_chosen(self):
        serve, _output = self.serve(port=8001)

        self.assertEqual(serve.call_args.kwargs["port"], 8001)

    @override_settings(DEBUG=False)
    def test_serve_without_a_network_prints_only_the_local_address(self):
        _serve, output = self.serve(ip=None, rede=True)

        self.assertIn("http://localhost:8000/", output)

    def test_network_ip_sends_nothing_and_survives_no_network(self):
        from access.management.commands.servir import network_ip

        with mock.patch("socket.socket") as fake:
            sock = fake.return_value.__enter__.return_value
            sock.getsockname.return_value = ("10.0.0.5", 1)
            self.assertEqual(network_ip(), "10.0.0.5")
            sock.send.assert_not_called()
            sock.getsockname.side_effect = OSError
            self.assertIsNone(network_ip())


@override_settings(RAIZES_DATASET="demo")
class DemoPasswordTests(TestCase):
    def load_demo(self, **environ):
        counts = dict(people=2, unions=1, places=1, photos=1, clips=1, recipes=1)
        with mock.patch.dict(os.environ, environ), mock.patch(
            "family.management.commands.load_demo.load_demo_family", return_value=counts
        ):
            return run("load_demo")

    def test_load_demo_uses_the_password_chosen_in_the_environment(self):
        output = self.load_demo(RAIZES_DEMO_PASSWORD="senha-da-demonstracao")

        self.assertTrue(SiteSettings.get().check_view_password("senha-da-demonstracao"))
        self.assertIn("senha-da-demonstracao", output)

    @translation.override("pt-br")
    def test_the_summary_counts_one_and_many(self):
        self.assertIn(
            "2 pessoas, 1 união, 1 lugar, 1 foto, 1 gravação, 1 receita.", self.load_demo()
        )

    def test_without_a_chosen_password_a_new_one_is_made_and_shown(self):
        first = self.load_demo(RAIZES_DEMO_PASSWORD="")
        site = SiteSettings.get()
        password = next(word for word in first.split() if site.check_view_password(word))
        second = self.load_demo(RAIZES_DEMO_PASSWORD="")

        self.assertGreaterEqual(len(password), 12)
        self.assertNotIn(password, second)
        self.assertNotIn("demo-raizes", first)


class CleanUpTests(TempProject, TestCase):
    def setUp(self):
        super().setUp()
        self.media = self.data / "media"
        self.cache = self.data / "cache"
        override = override_settings(MEDIA_ROOT=self.media, RAIZES_CACHE_DIR=self.cache)
        override.enable()
        self.addCleanup(override.disable)
        # One file for each field that holds files, all of them in use.
        self.used = ["people/lia.jpg", "photos/festa.jpg", "clips/conversa.mp3", "recipes/bolo.jpg"]
        Person.objects.create(given_name="Lia", photo=self.used[0])
        Photo.objects.create(image=self.used[1])
        Clip.objects.create(file=self.used[2])
        Recipe.objects.create(slug="bolo", title="Bolo", photo=self.used[3])
        self.unused = ["photos/apagada.jpg", "clips/velha.mp3"]
        for name in self.used + self.unused:
            path = self.media / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x" * 2048)

    def files(self):
        return {path.relative_to(self.media).as_posix() for path in self.media.rglob("*") if path.is_file()}

    def answer(self, text):
        return mock.patch("builtins.input", side_effect=[text] if isinstance(text, str) else text)

    def test_without_options_it_only_lists(self):
        with self.answer(AssertionError):
            text = run("limpar")

        for name in self.unused:
            self.assertIn(name, text)
        for name in self.used:
            self.assertNotIn(name, text)
        self.assertIn("2,0", text.replace(".", ","))  # the size of each one
        self.assertIn("4,0", text.replace(".", ","))  # and of all together
        self.assertEqual(self.files(), {*self.used, *self.unused})

    @translation.override("pt-br")
    def test_the_total_counts_one_and_many(self):
        self.assertIn("Total: 2 arquivos, ", run("limpar"))
        (self.media / self.unused[0]).unlink()
        self.assertIn("Total: 1 arquivo, ", run("limpar"))

    def test_the_files_are_erased_after_typing_the_word(self):
        with self.answer(" Apagar "):
            run("limpar", apagar=True)

        self.assertEqual(self.files(), set(self.used))

    def test_any_other_answer_erases_nothing(self):
        for text in ("", "sim", "s", "apaga", EOFError):
            with self.subTest(answer=text), self.answer(text):
                run("limpar", apagar=True)

                self.assertEqual(self.files(), {*self.used, *self.unused})

    def test_a_file_that_came_into_use_during_the_question_is_kept(self):
        def slow_answer(prompt=""):
            Photo.objects.create(image="photos/apagada.jpg")
            return "apagar"

        with mock.patch("builtins.input", slow_answer):
            run("limpar", apagar=True)

        self.assertEqual(self.files(), {*self.used, "photos/apagada.jpg"})

    def test_a_name_with_accents_written_in_another_way_is_in_use(self):
        # A backup made on a Mac can bring "ã" as two characters.
        (self.media / "photos" / "a\u0303o.jpg").write_bytes(b"x")
        Photo.objects.create(image="photos/\xe3o.jpg")

        self.assertNotIn("o.jpg (", run("limpar").replace("bolo.jpg", ""))

    def junction(self, link, target):
        """A Windows folder that is really another one (needs no permission)."""
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
        self.addCleanup(lambda: os.path.lexists(link) and os.rmdir(link))

    @skipUnless(os.name == "nt", "junctions only exist on Windows")
    def test_a_junction_inside_the_folder_is_never_entered(self):
        self.junction(self.media / "shortcut", self.media / "photos")

        with self.answer("apagar"):
            text = run("limpar", apagar=True)

        self.assertNotIn("shortcut", text)
        self.assertEqual({name for name in self.files() if not name.startswith("shortcut")}, set(self.used))

    @skipUnless(os.name == "nt", "junctions only exist on Windows")
    def test_a_file_outside_the_folder_is_never_erased(self):
        outside = self.root / "documents"
        outside.mkdir()
        (outside / "letter.txt").write_text("precious")
        self.junction(self.media / "shortcut", outside)

        with self.answer("apagar"):
            text = run("limpar", apagar=True)

        self.assertNotIn("letter", text)
        self.assertEqual((outside / "letter.txt").read_text(), "precious")

    def test_a_link_to_a_file_or_a_folder_is_left_alone(self):
        outside = self.root / "documents"
        outside.mkdir()
        (outside / "letter.txt").write_text("precious")
        try:
            (self.media / "folder").symlink_to(outside, target_is_directory=True)
            (self.media / "letter.txt").symlink_to(outside / "letter.txt")
        except OSError:
            self.skipTest("this computer does not allow links")

        with self.answer("apagar"):
            run("limpar", apagar=True)

        self.assertTrue((self.media / "letter.txt").is_symlink())
        self.assertEqual((outside / "letter.txt").read_text(), "precious")

    @skipUnless(os.name == "nt", "junctions only exist on Windows")
    def test_the_media_folder_itself_may_be_on_another_disk(self):
        real = self.root / "other-disk"
        self.media.rename(real)
        self.junction(self.media, real)

        with self.answer("apagar"):
            run("limpar", apagar=True)

        self.assertEqual({path.relative_to(real).as_posix() for path in real.rglob("*") if path.is_file()}, set(self.used))

    def test_the_same_file_under_another_name_is_in_use(self):
        # On a disk where capitals do not count, or with two names for one file.
        os.link(self.media / "photos" / "festa.jpg", self.media / "photos" / "same.jpg")
        Photo.objects.create(image="clips/VELHA.MP3")

        text = run("limpar")

        self.assertNotIn("same.jpg", text)
        self.assertNotIn("velha.mp3", text)

    def test_each_file_is_checked_again_just_before_it_is_erased(self):
        unlink = Path.unlink

        def slow_unlink(path, **options):
            # While the first one (clips/velha.mp3) is erased, the second comes into use.
            Photo.objects.create(image="photos/apagada.jpg")
            unlink(path, **options)

        with self.answer("apagar"), mock.patch.object(Path, "unlink", slow_unlink):
            run("limpar", apagar=True)

        self.assertEqual(self.files(), {*self.used, "photos/apagada.jpg"})

    # ----- The smaller copies in the cache folder -----

    def make_copies(self):
        """A real photo and a real recording, in use, with their copies made."""
        image = io.BytesIO()
        Image.new("RGB", (600, 400), "green").save(image, "PNG")
        photo = Photo.objects.create(image=SimpleUploadedFile("copia.png", image.getvalue()))
        clip = Clip.objects.create(file=SimpleUploadedFile("copia.wav", make_tone(0.1)))
        return photo, clip, make_variant(photo.image.name, 480), make_clean_copy(clip.file.name)

    def test_the_copies_of_a_deleted_photo_or_recording_are_erased_too(self):
        photo, clip, small, clean = self.make_copies()
        photo.delete()
        clip.delete()

        listed = run("limpar")

        self.assertTrue(small.is_file() and clean.is_file())
        self.assertIn(str(self.cache), listed)
        with self.answer("apagar"):
            run("limpar", apagar=True)
        self.assertFalse(small.exists() or clean.exists())
        self.assertEqual(self.files(), set(self.used))

    def test_copies_left_by_an_older_cleaning_are_erased(self):
        photo, _clip, small, clean = self.make_copies()
        Path(photo.image.path).unlink()
        photo.delete()
        for name in self.unused:
            (self.media / name).unlink()

        with self.answer("apagar"):
            run("limpar", apagar=True)

        self.assertFalse(small.exists())
        self.assertTrue(clean.is_file())

    def test_the_copies_in_use_and_foreign_files_stay(self):
        _photo, _clip, small, clean = self.make_copies()
        foreign = self.cache / "480" / "notes.txt"
        foreign.write_text("mine", "utf-8")

        with self.answer("apagar"):
            run("limpar", apagar=True)

        self.assertTrue(small.is_file() and clean.is_file() and foreign.is_file())

    def test_with_an_original_missing_no_copy_is_erased(self):
        # The copy may be all that is left of that photo.
        photo, clip, small, clean = self.make_copies()
        Path(photo.image.path).unlink()
        clip.delete()

        with self.answer("apagar"):
            output = run("limpar", apagar=True)

        self.assertTrue(small.is_file() and clean.is_file())
        self.assertIn(photo.image.name, output)

    def test_with_nothing_to_erase_it_asks_nothing(self):
        for name in self.unused:
            (self.media / name).unlink()

        with self.answer(AssertionError):
            run("limpar", apagar=True)

        self.assertEqual(self.files(), set(self.used))

    def test_a_family_without_a_media_folder(self):
        shutil.rmtree(self.media)

        run("limpar")


class HelpTests(SimpleTestCase):
    """`manage.py <command> --help` prints the translated help and exits cleanly."""

    # A text of each command's own help, in Portuguese.
    COMMANDS = {
        "servir": "Abre o site e o painel",
        "instalar": "Instala o Raízes",
        "restaurar": "Restaura uma cópia",
        "backup": "Salva a pasta de dados",
        "limpar": "--apagar",
        "export_site": "Exporta o site",
        "load_demo": "Carrega a família inventada",
        "compile_translations": "Compila as traduções",
    }

    def test_every_command_prints_its_help(self):
        from contextlib import redirect_stdout

        for name, expected in self.COMMANDS.items():
            with self.subTest(command=name), translation.override("pt-br"):
                out = io.StringIO()
                with redirect_stdout(out), self.assertRaises(SystemExit) as stop:
                    call_command(name, "--help")

                self.assertEqual(stop.exception.code, 0)
                self.assertIn(expected, out.getvalue())

    def test_option_help_is_translated(self):
        from contextlib import redirect_stdout

        with translation.override("es"):
            out = io.StringIO()
            with redirect_stdout(out), self.assertRaises(SystemExit):
                call_command("servir", "--help")

        self.assertIn("Puerto (por defecto 8000).", out.getvalue())
