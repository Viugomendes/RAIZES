"""`python manage.py limpar`: the photos and recordings that nothing uses any more.

Deleting or replacing a photo in the panel leaves its file in the media folder,
and every backup takes it. Without options this command only lists those files;
with --apagar it erases them, after a typed confirmation.
"""
import os
import unicodedata
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.template.defaultfilters import filesizeformat
from django.utils.translation import gettext as _

from family.images import media_fields

CONFIRMATION = "apagar"


def _same_name(name) -> str:
    """Two ways of writing the same file name give the same text (accents, and on
    Windows also capitals and bars)."""
    return os.path.normcase(unicodedata.normalize("NFC", str(name)))


def unused_files() -> list[Path]:
    """The files of the media folder that no record of the database uses."""
    root = Path(settings.MEDIA_ROOT)
    used = {
        _same_name(name)
        for model, field in media_fields()
        for name in model.objects.exclude(**{field: ""}).values_list(field, flat=True)
    }
    return [
        path
        for path in sorted(root.rglob("*"))
        if path.is_file() and _same_name(path.relative_to(root).as_posix()) not in used
    ]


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
        root = Path(settings.MEDIA_ROOT)
        self.stdout.write(_("Files in %(folder)s that nothing on the site uses:") % {"folder": root})
        sizes = [path.stat().st_size for path in files]
        for path, size in zip(files, sizes):
            self.stdout.write(f"  {path.relative_to(root).as_posix()} ({filesizeformat(size)})")
        self.stdout.write(
            _("Total: %(count)d files, %(size)s.")
            % {"count": len(files), "size": filesizeformat(sum(sizes))}
        )
        if not options["apagar"]:
            self.stdout.write(_("Nothing was erased. To erase them: python manage.py limpar --apagar"))
            return
        if not self.confirmed():
            self.stdout.write(_("Nothing was erased."))
            return
        # Asked again: a photo may have been added while the question was waiting.
        erased = sorted(set(files) & set(unused_files()))
        for path in erased:
            path.unlink(missing_ok=True)
        self.stdout.write(self.style.SUCCESS(_("Files erased: %(count)d.") % {"count": len(erased)}))

    def confirmed(self) -> bool:
        self.stdout.write(
            _("They will be erased for good. Only the backups you already made will still have them.")
        )
        question = _("Type %(word)s to erase them: ") % {"word": CONFIRMATION}
        try:
            return input(question).strip().lower() == CONFIRMATION
        except EOFError:  # nobody is there to answer
            return False
