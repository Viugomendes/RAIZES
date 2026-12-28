"""`python manage.py compile_translations`

Run it after editing a file in locale/: Django only sees the new texts after
the .po files are compiled into .mo files.
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from family.pofiles import compile_po_file


class Command(BaseCommand):
    # Translated when argparse reads it (a lazy text crashes `--help`).
    @property
    def help(self):
        return _("Compiles the translations in locale/ (from .po to .mo).")

    def handle(self, *args, **options):
        count = 0
        for locale_dir in settings.LOCALE_PATHS:
            for po_path in sorted(Path(locale_dir).glob("*/LC_MESSAGES/*.po")):
                mo_path = compile_po_file(po_path)
                self.stdout.write(f"{po_path} -> {mo_path.name}")
                count += 1
        done = ngettext("%(count)s file compiled.", "%(count)s files compiled.", count)
        self.stdout.write(self.style.SUCCESS(done % {"count": count}))
