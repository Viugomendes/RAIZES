"""The switch of a person that hides the birth date and the birth place from visitors."""
import re
import tempfile
from pathlib import Path

from django.core.files.base import ContentFile
from django.test import TestCase

from family.demo import draw_scene
from family.export import export_site
from family.models import ChildLink, Person, Photo, Place, Recipe
from family.site_data import build_site_data

from .base import IsolatedFilesMixin
from .test_models import make_person, make_union


def date_patterns(year: int, month: int, day: int, month_names: str) -> dict[str, str]:
    """Regular expressions for the ways a day and a month may be written.

    The names of the month are searched alone: nothing else in the family of
    these tests happened in those months.
    """
    m, d, gap = f"0?{month}", f"0?{day}", r"\D{1,8}"
    return {
        "year first": rf"(?<!\d){year}{gap}{m}{gap}{d}(?!\d)",  # 2009-07-23 and [2009,7,23]
        "year last": rf"(?<!\d)(?:{d}{gap}{m}|{m}{gap}{d}){gap}{year}(?!\d)",
        "no separators": rf"{year}{month:02d}{day:02d}",
        "day and month": rf"(?<![\d.]){d}/{m}(?![\d.])|(?<![\d.-]){month:02d}-{day:02d}(?![\d.-])",
        "name of the month": rf"\b(?:{month_names})\b",
    }


# What must not be found of each person, in any file.
SECRETS = {
    "leo-ruiz-2009": {
        **date_patterns(2009, 7, 23, "julho|julio|july|jul"),
        "city": "quixeramobim",
        "latitude": r"5[.,]1971",
        "longitude": r"39[.,]2931",
    },
    "dalva-ruiz-1931": {
        **date_patterns(1931, 8, 19, "agosto|august|ago|aug"),
        "city": "itaquaquecetuba",
        "latitude": r"23[.,]4862",
        "longitude": r"46[.,]3483",
        # From 19/08/1931 to 03/02/1990: the years alone would give 59.
        "exact age": r"\b58 (?:anos|años|years)\b",
    },
}


class HiddenBirthTestCase(IsolatedFilesMixin, TestCase):
    """A small family with one living and one deceased person who may be hidden."""

    @classmethod
    def setUpTestData(cls):
        def place(name, latitude, longitude):
            return Place.objects.create(
                slug=name.lower(), name=f"{name}, Brasil", latitude=latitude, longitude=longitude
            )

        cls.recife = place("Recife", -8.05, -34.9)
        cls.leo = make_person(
            "Leo", "Ruiz", birth_date="2009-07-23", lives_in=cls.recife,
            birth_place=place("Quixeramobim", -5.1971, -39.2931),
        )
        cls.dalva = make_person(
            "Dalva", "Ruiz", birth_date="1931-08-19", death_date="1990-02-03",
            birth_place=place("Itaquaquecetuba", -23.4862, -46.3483),
            death_place=cls.recife, resting_place=cls.recife,
        )
        cls.ana = make_person("Ana", "Ruiz", birth_date="1965-03-14", birth_place=cls.recife)
        cls.rui = make_person("Rui", "Costa", birth_date="1964")
        cls.eva = make_person("Eva", "Ruiz", birth_date="2012-05-06", birth_place=cls.recife)
        make_union(cls.dalva, children=[cls.ana])
        make_union(cls.ana, cls.rui, children=[cls.leo, cls.eva], start_date="1999-12-04", story="Na praia.")
        photo = Photo(caption="Na praia", date="2015-01-02", place=cls.recife)
        photo.image.save("beach.png", ContentFile(draw_scene("beach", "")))
        photo.people.set([cls.leo, cls.dalva, cls.eva])
        Recipe.objects.create(slug="cake", title="Bolo", author=cls.dalva, text="De [[leo-ruiz-2009]].")

    def hide(self, hidden: bool = True):
        Person.objects.filter(identifier__in=SECRETS).update(hide_birth_details=hidden)


class HiddenBirthExportTests(HiddenBirthTestCase):
    def export(self) -> dict[str, str]:
        """{name: name and contents} of every exported file written from the family's data."""
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "dist"
            export_site(output)
            names = {path: path.relative_to(output).as_posix() for path in output.rglob("*") if path.is_file()}
            # static/ is a copy of the files of the code: it knows nothing of the family.
            return {
                name: name + "\n" + path.read_text(encoding="utf-8", errors="ignore")
                for path, name in names.items()
                if not name.startswith("static/")
            }

    def test_nothing_of_a_hidden_birth_is_in_any_file(self):
        self.hide()
        files = self.export()

        self.assertIn("data/family.js", files)
        self.assertIn("es/people/leo-ruiz-2009/index.html", files)
        for person, secrets in SECRETS.items():
            for secret, pattern in secrets.items():
                found = [name for name, text in files.items() if re.search(pattern, text, re.IGNORECASE)]
                with self.subTest(person=person, secret=secret):
                    self.assertEqual(found, [])

    def test_the_search_finds_them_when_they_are_not_hidden(self):
        """Otherwise the test above could pass because it looks for the wrong thing."""
        self.hide(False)
        files = self.export()

        for person, secrets in SECRETS.items():
            for secret, places in {
                "year first": ["data/family.js"],
                "name of the month": [f"pt-br/people/{person}/index.html", f"es/people/{person}/index.html"],
                "city": ["data/family.js", f"pt-br/people/{person}/index.html", f"es/people/{person}/index.html"],
                "latitude": ["data/family.js", f"pt-br/people/{person}/index.html"],
                "longitude": ["data/family.js", f"pt-br/people/{person}/index.html"],
            }.items():
                for name in places:
                    with self.subTest(person=person, secret=secret, file=name):
                        self.assertRegex(files[name].lower(), secrets[secret])

    def test_the_order_of_the_lists_tells_nothing_more_than_the_year(self):
        bia = make_person("Bia", "Ruiz", birth_date="2009-06-10")
        make_union(self.dalva, self.rui, children=[bia])
        ChildLink.objects.create(union=self.ana.unions_as_partner1.get(), child=bia)
        self.hide()
        exports = []
        for leo, dalva in (("2009-01-05", "1931-01-05"), ("2009-12-20", "1931-12-20")):
            Person.objects.filter(pk=self.leo.pk).update(birth_date=leo)
            Person.objects.filter(pk=self.dalva.pk).update(birth_date=dalva)
            exports.append(self.export())

        january, december = exports
        self.assertEqual(january.keys(), december.keys())
        self.assertEqual([name for name in january if january[name] != december[name]], [])

    def test_the_search_knows_the_other_ways_of_writing_a_date(self):
        for secret, text in (
            ("year first", "2009-07-23"),
            ("year first", "[2009,7,23]"),
            ("year first", "[2009, 7, 23]"),
            ("year last", "23/07/2009"),
            ("year last", "7/23/2009"),
            ("no separators", "20090723"),
            ("day and month", "23/7"),
            ("day and month", 'data-day="07-23"'),
            ("name of the month", "23 de julho"),
        ):
            with self.subTest(text=text):
                self.assertRegex(text, SECRETS["leo-ruiz-2009"][secret])


class HiddenBirthDataTests(HiddenBirthTestCase):
    def test_it_is_off_for_a_new_person(self):
        self.assertFalse(Person().hide_birth_details)

    def test_visitors_see_the_year_and_no_place(self):
        self.hide()
        html = self.client.get("/pt-br/people/leo-ruiz-2009/").content.decode()

        self.assertRegex(html, r"<dt>Nascimento</dt>\s*<dd>2009</dd>")

    def test_only_the_year_reaches_the_browser(self):
        """With no day, the news board leaves the birthday out (mural.js)."""
        self.hide()
        people = {person["id"]: person for person in build_site_data()["people"]}

        self.assertEqual(people["leo-ruiz-2009"]["birth"], [2009])
        self.assertIsNone(people["leo-ruiz-2009"]["birthPlace"])
        self.assertEqual(people["leo-ruiz-2009"]["livesIn"], "recife")
        self.assertEqual(people["dalva-ruiz-1931"]["birth"], [1931])
        self.assertEqual(people["dalva-ruiz-1931"]["death"], [1990, 2, 3])
        # Nobody else changes.
        self.assertEqual(people["eva-ruiz-2012"]["birth"], [2012, 5, 6])
        self.assertEqual(people["eva-ruiz-2012"]["birthPlace"], "recife")

    def test_a_place_that_somebody_else_uses_stays_in_the_list(self):
        self.hide()
        self.assertEqual(set(build_site_data()["places"]), {"recife"})

        Person.objects.filter(pk=self.ana.pk).update(birth_place=self.leo.birth_place)
        self.assertEqual(set(build_site_data()["places"]), {"recife", "quixeramobim"})

    def test_a_place_that_nobody_uses_is_listed_as_before(self):
        Place.objects.create(slug="olinda", name="Olinda")

        self.assertIn("olinda", build_site_data()["places"])

    def test_the_date_checks_and_the_identifier_use_the_real_date(self):
        self.leo.hide_birth_details = True

        self.assertEqual(str(self.leo.birth), "2009-07-23")
        self.assertEqual(self.leo.birth_year, 2009)
