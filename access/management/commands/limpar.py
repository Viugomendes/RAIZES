"""`python manage.py limpar`: the photos and recordings that nothing uses any more.

Deleting or replacing a photo in the panel leaves its file in the media folder,
and every backup takes it. Without options this command only lists those files;
with --apagar it erases them, after a typed confirmation.
"""
import unicodedata
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.template.defaultfilters import filesizeformat
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from family.images import media_fields

CONFIRMATION = "apagar"


def _plain(name) -> str:
    """The same text for two ways of writing a file name (accents, capitals)."""
    return unicodedata.normalize("NFC", str(name)).casefold()


def _names_in_use() -> set[str]:
    return {
        name
        for model, field in media_fields()
        for name in model.objects.exclude(**{field: ""}).values_list(field, flat=True)
    }


def _files_of(root: Path) -> list[Path]:
    """The files that are really inside the folder.

    A link, or a Windows junction, shows files that are somewhere else (in another
    folder of the photos, or in somebody's documents): it is never entered.
    """
    files = []
    for folder, folders, names in root.walk():
        folders[:] = [name for name in folders if (folder / name).resolve() == folder / name]
        files += [folder / name for name in names if (folder / name).resolve() == folder / name]
    return sorted(files)


def unused_files() -> list[Path]:
    """The files of the media folder that no record of the database uses."""
    root = Path(settings.MEDIA_ROOT).resolve()
    names = _names_in_use()
    plain_names = {_plain(name) for name in names}
    # Two names can lead to one file: compare the files too, not only the names.
    real = [(root / name).stat() for name in names if (root / name).is_file()]
    identities = {(file.st_dev, file.st_ino) for file in real}
    unused = []
    for path in _files_of(root):
        file = path.stat()
        if _plain(path.relative_to(root).as_posix()) in plain_names:
            continue
        if (file.st_dev, file.st_ino) not in identities:
            unused.append(path)
    return unused


class Command(BaseCommand):
    # Translated when argparse reads it (a lazy text crashes `--help`).
    @property
    def help(self):
        return _("Lists the photos and recordings that the site no longer uses, and can erase them.")

    def add_arguments(self, parser):
        parser.add_argument(
            "--apagar", action="store_true", help=_("Erase the files listed, after asking.")
        )

    def handle(self, *args, **options):
        files = unused_files()
        if not files:
            self.stdout.write(self.style.SUCCESS(_("Every photo and recording is in use.")))
            return
        root = Path(settings.MEDIA_ROOT).resolve()
        self.stdout.write(_("Files in %(folder)s that nothing on the site uses:") % {"folder": root})
        sizes = [path.stat().st_size for path in files]
        for path, size in zip(files, sizes):
            self.stdout.write(f"  {path.relative_to(root).as_posix()} ({filesizeformat(size)})")
        self.stdout.write(
            ngettext("Total: %(count)d file, %(size)s.", "Total: %(count)d files, %(size)s.", len(files))
            % {"count": len(files), "size": filesizeformat(sum(sizes))}
        )
        if not options["apagar"]:
            self.stdout.write(_("Nothing was erased. To erase them: python manage.py limpar --apagar"))
            return
        if not self.confirmed():
            self.stdout.write(_("Nothing was erased."))
            return
        erased, names, unused = 0, None, []
        for path in files:
            # Asked again before each one: a photo may have been added in the meantime.
            names_now = _names_in_use()
            if names_now != names:
                names, unused = names_now, unused_files()
            if path in unused and path.resolve() == path:
                path.unlink(missing_ok=True)
                erased += 1
        self.stdout.write(self.style.SUCCESS(_("Files erased: %(count)d.") % {"count": erased}))

    def confirmed(self) -> bool:
        self.stdout.write(
            _("They will be erased for good. Only the backups you already made will still have them.")
        )
        question = _("Type %(word)s to erase them: ") % {"word": CONFIRMATION}
        try:
            return input(question).strip().lower() == CONFIRMATION
        except EOFError:  # nobody is there to answer
            return False
