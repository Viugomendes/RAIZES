"""`python manage.py load_demo`

Creates the database if needed and fills it with the invented family of
demo/family.toml. It only works with the demo dataset, so it can never erase
the real family.
"""
import os

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from access.models import SiteSettings
from access.passwords import generate_admin_password
from family.demo import load_demo_family


def summary(counts: dict[str, int]) -> str:
    """ "2 people, 1 union, 3 places...": each word in its own singular or plural."""
    people, unions, places = counts["people"], counts["unions"], counts["places"]
    photos, clips, recipes = counts["photos"], counts["clips"], counts["recipes"]
    return ", ".join(
        [
            ngettext("%(count)s person", "%(count)s people", people) % {"count": people},
            ngettext("%(count)s union", "%(count)s unions", unions) % {"count": unions},
            ngettext("%(count)s place", "%(count)s places", places) % {"count": places},
            ngettext("%(count)s photo", "%(count)s photos", photos) % {"count": photos},
            ngettext("%(count)s recording", "%(count)s recordings", clips) % {"count": clips},
            ngettext("%(count)s recipe", "%(count)s recipes", recipes) % {"count": recipes},
        ]
    )


class Command(BaseCommand):
    # Translated when argparse reads it (a lazy text crashes `--help`).
    @property
    def help(self):
        return _("Loads the invented family (it erases the invented family that is there).")

    def handle(self, *args, **options):
        if settings.RAIZES_DATASET != "demo":
            raise CommandError(
                _(
                    "This command erases the database before loading the invented "
                    "family, so it only runs with RAIZES_DATASET=demo. The real "
                    "family was not touched."
                )
            )
        call_command("migrate", interactive=False, verbosity=0)
        counts = load_demo_family()
        self.stdout.write(
            self.style.SUCCESS(
                _("Invented family loaded: %(summary)s.") % {"summary": summary(counts)}
            )
        )
        # Chosen in .env (RAIZES_DEMO_PASSWORD), or a new one each time: never in the code.
        password = os.environ.get("RAIZES_DEMO_PASSWORD", "").strip() or generate_admin_password()
        SiteSettings.get().set_view_password(password)
        self.stdout.write(
            _("Password to open the invented family: %(password)s") % {"password": password}
        )
