"""The data of the browser (data/family.js): how it is read from the database."""
import datetime
import json
import tempfile
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import markdown
from django.conf import settings
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_distill.errors import DistillError

from access.models import SiteSettings
from family.export import ExportError, export_site
from family.models import ChildLink, Person, Photo, Place, Recipe, Union
from family.site_data import build_site_data

from .base import DemoFamilyTestCase, IsolatedFilesMixin


class QueryCountTests(DemoFamilyTestCase):
    def setUp(self):
        super().setUp()
        SiteSettings.get()  # the first call creates the row, with queries of its own

    def queries(self, served: bool) -> int:
        with CaptureQueriesContext(connection) as captured:
            build_site_data(served=served)
        return len(captured)

    def add_family(self, number: int) -> None:
        """Two people with every kind of place, their union, a child, a photo and a recipe."""
        place = Place.objects.create(slug=f"place-{number}", name=f"Place {number}")
        parent, child = [
            Person.objects.create(
                given_name=f"{role}{number}",
                birth_place=place,
                death_place=place,
                resting_place=place,
                lives_in=place,
            )
            for role in ("Parent", "Child")
        ]
        parent.lived_in.set([place])
        child.lived_in.set([place])
        union = Union.objects.create(partner1=parent)
        ChildLink.objects.create(union=union, child=child)
        photo = Photo.objects.create(image=f"photos/{number}.png", place=place)
        photo.people.set([parent, child])
        Recipe.objects.create(slug=f"recipe-{number}", title=f"Recipe {number}", author=parent)

    def test_queries_do_not_grow_with_the_family(self):
        self.add_family(1)
        small = [self.queries(served=False), self.queries(served=True)]

        for number in range(2, 12):
            self.add_family(number)

        self.assertEqual([self.queries(served=False), self.queries(served=True)], small)


class PhraseTests(TestCase):
    """The quotes of the news board: plain text, without the marks of Markdown."""

    def phrases(self, text: str, **fields) -> list[str]:
        Person.objects.create(given_name="Dalva", memories=text, **fields)
        return [phrase["text"] for phrase in build_site_data()["phrases"]]

    def test_links_show_their_text_or_the_name(self):
        Person.objects.create(given_name="Lia", surname="Carvalho", birth_date="1996")
        Place.objects.create(slug="recife", name="Recife")
        Recipe.objects.create(slug="cake", title="Corn cake")

        self.assertEqual(
            self.phrases(
                "> **Sempre** dizia [[lia-carvalho-1996|a Lia]]: *vem*, [[lia-carvalho-1996]],\n"
                "> de [[lugar:recife]] com [[receita:cake]] e [isto](https://example.com)."
            ),
            ["Sempre dizia a Lia: vem, Lia Carvalho, de Recife com Corn cake e isto."],
        )

    def test_signs_that_are_not_marks_stay(self):
        text = "1962. Tom & Bia: 3 < 5 > 2, “sim” e 'não'"

        self.assertEqual(self.phrases(f"> {text}"), [text])

    def test_a_minute_of_the_interview_loses_its_brackets(self):
        text = self.phrases("> Olha [04:12]", interview_url="https://youtu.be/dQw4w9WgXcQ")

        self.assertEqual(text, ["Olha 04:12"])

    def test_all_the_quotes_share_one_markdown_converter(self):
        with mock.patch("family.markup.markdown.Markdown", wraps=markdown.Markdown) as created:
            for _number in range(5):
                self.phrases("> Oi, **tia**")

            created.reset_mock()
            build_site_data()

        self.assertEqual(created.call_count, 1)

    def test_quotes_make_no_query_per_person(self):
        self.phrases("> Oi, [[dalva-1]]")
        SiteSettings.get()
        with CaptureQueriesContext(connection) as one:
            build_site_data()
        for _number in range(5):
            self.phrases("> Oi, [[dalva-1]]")
        with CaptureQueriesContext(connection) as many:
            build_site_data()

        self.assertEqual(len(many), len(one))


def read_news(script: str) -> set[tuple[str, str]]:
    data = json.loads(script.removeprefix("window.RAIZES_DATA = ").removesuffix(";\n"))
    return {(item["type"], item["key"]) for item in data["news"]}


def created(record, days_ago: int, hour: int = 12, minute: int = 0) -> None:
    """Pretend the record was created that many days ago, at that local time."""
    day = timezone.localdate() - datetime.timedelta(days=days_ago)
    moment = datetime.datetime.combine(day, datetime.time(hour, minute), ZoneInfo(settings.TIME_ZONE))
    type(record).objects.filter(pk=record.pk).update(created_at=moment)


def add_person(name: str, days_ago: int = 0) -> Person:
    person = Person.objects.create(given_name=name)
    created(person, days_ago)
    return person


class ServedCase(IsolatedFilesMixin, TestCase):
    """A family whose first day of filling in was 100 days ago."""

    def setUp(self):
        super().setUp()
        Path(settings.RAIZES_HISTORY_FILE).unlink(missing_ok=True)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dist = Path(folder.name) / "dist"
        self.first = add_person("First", days_ago=100)

    def served_news(self) -> set[tuple[str, str]]:
        response = self.client.get("/data/family.js")
        return read_news(response.content.decode())

    def publish(self) -> None:
        with override_settings(RAIZES_EXPORT_DIR=self.dist):
            export_site()

    def exported_news(self) -> set[tuple[str, str]]:
        return read_news((self.dist / "data" / "family.js").read_text(encoding="utf-8"))


class ServedNewsTests(ServedCase):
    def test_something_added_later_is_new_without_any_export(self):
        person = add_person("Later", days_ago=2)
        photo = Photo.objects.create(image="photos/a.png")
        recipe = Recipe.objects.create(slug="cake", title="Cake")

        self.assertEqual(
            self.served_news(),
            {("person", person.identifier), ("photo", str(photo.pk)), ("recipe", "cake")},
        )

    def test_the_date_is_the_day_it_was_created(self):
        person = add_person("Later", days_ago=5)

        news = build_site_data(served=True)["news"]

        day = timezone.localdate() - datetime.timedelta(days=5)
        self.assertEqual(news, [{"type": "person", "key": person.identifier, "date": day.isoformat()}])

    def test_the_day_is_the_local_one_not_the_utc_one(self):
        # 23:30 in Sao Paulo is already the next day in UTC.
        person = add_person("Night")
        created(person, days_ago=3, hour=23, minute=30)

        day = timezone.localdate() - datetime.timedelta(days=3)
        self.assertEqual(build_site_data(served=True)["news"][0]["date"], day.isoformat())

    def test_it_stops_being_new_after_thirty_days(self):
        recent = add_person("Recent", days_ago=30)
        add_person("Old", days_ago=31)

        self.assertEqual(self.served_news(), {("person", recent.identifier)})

    def test_what_was_created_on_the_first_day_is_not_news(self):
        created(self.first, days_ago=4, hour=8)
        add_person("Same day", days_ago=4)
        later = add_person("Next day", days_ago=3)

        self.assertEqual(self.served_news(), {("person", later.identifier)})

    def test_the_first_day_may_be_that_of_a_photo(self):
        photo = Photo.objects.create(image="photos/a.png")
        created(photo, days_ago=200)

        # The first person was added later than the photo, but too long ago to be new.
        created(self.first, days_ago=10)

        self.assertEqual(self.served_news(), {("person", self.first.identifier)})

    def test_an_empty_family_has_no_news(self):
        Person.objects.all().delete()

        self.assertEqual(self.served_news(), set())

    def test_a_publication_does_not_change_what_the_served_site_shows(self):
        self.publish()
        add_person("Older", days_ago=40)
        recent = add_person("Recent", days_ago=2)
        self.publish()

        self.assertEqual(self.served_news(), {("person", recent.identifier)})


class ExportNewsTests(ServedCase):
    def test_an_export_still_uses_the_history(self):
        self.publish()
        # Created on the first day: not news when served, but never published before.
        late = add_person("Late", days_ago=100)
        self.publish()

        self.assertEqual(self.exported_news(), {("person", late.identifier)})
        self.assertEqual(self.served_news(), set())

    def test_a_failed_export_leaves_serving_as_it_was(self):
        person = add_person("Later", days_ago=2)

        with mock.patch("family.export.render_pattern", side_effect=DistillError("broken")):
            with self.assertRaises(ExportError):
                self.publish()

        self.assertEqual(self.served_news(), {("person", person.identifier)})
