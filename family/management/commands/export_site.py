"""`python manage.py export_site`

Writes the whole site into the dist/ folder as static files. Open
dist/index.html in the browser to see it: Django does not need to be running.
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.template.defaultfilters import filesizeformat
from django.utils.translation import gettext as _

from family.export import ExportError, export_site


class Command(BaseCommand):
    # Translated when argparse reads it (a lazy text crashes `--help`).
    @property
    def help(self):
        return _("Exports the site, as ready-made pages, into dist/ (or the folder given in --output).")

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            default=None,
            help=_("Folder to write the site into (default dist/)."),
        )

    def handle(self, *args, **options):
        try:
            report = export_site(options["output"])
        except ExportError as error:
            lines = [str(error)] + [f"  - {problem}" for problem in error.problems]
            lines.append(
                _("The export failed, so do not publish now: the folder may still hold an older site.")
            )
            raise CommandError("\n".join(lines)) from error

        self.stdout.write(
            self.style.SUCCESS(
                _("Site exported: %(pages)d pages, %(files)d files, %(size)s.")
                % {
                    "pages": report.pages,
                    "files": report.files,
                    "size": filesizeformat(report.size),
                }
            )
        )
        self.stdout.write(
            _("Family exported: invented family (demo).")
            if settings.RAIZES_DATASET == "demo"
            else _("Family exported: REAL family.")
        )
        self.stdout.write(
            _("Open this file in the browser: %(path)s")
            % {"path": report.output_dir / "index.html"}
        )
