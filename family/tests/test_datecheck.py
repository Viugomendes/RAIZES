"""Dates that cannot be, and dates that are only unlikely."""
import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone, translation

from family.datecheck import person_date_warnings, union_date_warnings
from family.models import ChildLink, Person, Union

from .base import DemoFamilyTestCase
from .test_admin import PERSON_FORM, inline_children
from .test_models import make_person, make_union


def clock_at(year, month, day, hour=12):
    """The computer's clock, in the family's time zone."""
    moment = datetime.datetime(year, month, day, hour, 30, tzinfo=ZoneInfo(settings.TIME_ZONE))
    return mock.patch("django.utils.timezone.now", return_value=moment)


class FutureDateTests(TestCase):
    def assert_refused(self, record, field):
        with self.assertRaises(ValidationError) as caught:
            record.full_clean()
        self.assertEqual(list(caught.exception.message_dict), [field])

    def test_birth_and_death_after_tomorrow_are_refused(self):
        with clock_at(2026, 12, 28):
            for field in ("birth_date", "death_date"):
                for date in ("2026-12-30", "2027", "2962", "2962-03-14"):
                    with self.subTest(field=field, date=date):
                        self.assert_refused(Person(given_name="Leo", **{field: date}), field)
                # Tomorrow has already begun for a relative further east.
                for date in ("2026", "2026-12-28", "2026-12-29"):
                    with self.subTest(field=field, date=date):
                        Person(given_name="Leo", **{field: date}).full_clean()

    def test_a_planned_union_is_accepted_until_the_end_of_next_year(self):
        ana = make_person("Ana")
        with clock_at(2026, 12, 28):
            for field in ("start_date", "end_date"):
                for date in ("2028", "2028-01-01", "2962"):
                    with self.subTest(field=field, date=date):
                        self.assert_refused(Union(partner1=ana, **{field: date}), field)
                for date in ("2027", "2027-12-31"):
                    with self.subTest(field=field, date=date):
                        Union(partner1=ana, **{field: date}).full_clean()

    def test_the_day_is_the_one_of_the_family_not_the_utc_one(self):
        ana = make_person("Ana")
        with clock_at(2026, 12, 31, hour=23):  # already 1 January in UTC
            self.assert_refused(Person(given_name="Leo", birth_date="2027-01-02"), "birth_date")
            self.assert_refused(Union(partner1=ana, start_date="2028"), "start_date")

    def test_a_refused_year_leaves_no_identifier_behind(self):
        person = Person(given_name="Leo", birth_date="2962")
        self.assert_refused(person, "birth_date")

        person.birth_date = "1962"
        person.full_clean()

        self.assertEqual(person.identifier, "leo-1962")


class UnlikelyDatesTests(TestCase):
    """The warnings about one parent and one child."""

    def warnings(self, parent: dict, child: dict, kind="biological") -> list[str]:
        """The warnings of the union, the same on the page of each person."""
        # Marked as deceased, so that nobody is "too old to be alive".
        parent = Person.objects.create(given_name="Parent", deceased=True, **parent)
        child = Person.objects.create(given_name="Child", deceased=True, **child)
        union = Union.objects.create(partner1=parent)
        ChildLink.objects.create(union=union, child=child, kind=kind)
        with translation.override("en"):
            found = union_date_warnings(union)
            self.assertEqual(person_date_warnings(parent), found)
            self.assertEqual(person_date_warnings(child), found)
        return found

    def assert_warning(self, text, parent, child):
        with self.subTest(parent=parent, child=child):
            found = self.warnings(parent, child)
            self.assertEqual(len(found), 1, found)
            self.assertIn(text, found[0])

    def assert_no_warning(self, parent, child, **options):
        with self.subTest(parent=parent, child=child, **options):
            self.assertEqual(self.warnings(parent, child, **options), [])

    def test_parent_born_after_the_child(self):
        self.assert_warning("born after", {"birth_date": "1930"}, {"birth_date": "1900"})
        self.assert_warning("born after", {"birth_date": "1930-05-02"}, {"birth_date": "1930-05-01"})

    def test_parent_too_young(self):
        self.assert_warning("less than 12", {"birth_date": "1930"}, {"birth_date": "1941"})
        self.assert_warning("less than 12", {"birth_date": "1930-05-02"}, {"birth_date": "1942-05-01"})
        self.assert_no_warning({"birth_date": "1930"}, {"birth_date": "1942"})
        self.assert_no_warning({"birth_date": "1930-05-02"}, {"birth_date": "1942-05-02"})

    def test_mother_too_old_but_a_father_may_be(self):
        self.assert_warning("more than 60", {"birth_date": "1900", "sex": "f"}, {"birth_date": "1962"})
        self.assert_no_warning({"birth_date": "1900", "sex": "f"}, {"birth_date": "1961"})
        self.assert_no_warning({"birth_date": "1900", "sex": "m"}, {"birth_date": "1975"})
        self.assert_no_warning({"birth_date": "1900"}, {"birth_date": "1975"})

    def test_mother_dead_before_the_birth(self):
        self.assert_warning("died before", {"death_date": "1950", "sex": "f"}, {"birth_date": "1951"})
        self.assert_warning("died before", {"death_date": "1950-03-01", "sex": "f"}, {"birth_date": "1950-03-02"})
        self.assert_no_warning({"death_date": "1950", "sex": "f"}, {"birth_date": "1950-12-31"})
        self.assert_no_warning({"death_date": "1950-03-01", "sex": "f"}, {"birth_date": "1950-03-01"})

    def test_father_dead_more_than_a_year_before_the_birth(self):
        self.assert_warning("more than a year", {"death_date": "1950", "sex": "m"}, {"birth_date": "1952"})
        self.assert_no_warning({"death_date": "1950", "sex": "m"}, {"birth_date": "1951"})
        self.assert_no_warning({"death_date": "1950-03-01"}, {"birth_date": "1950-11-20"})

    def test_approximate_dates_have_some_years_of_room(self):
        about_1930 = {"birth_date": "1930", "birth_date_approximate": True}
        self.assert_no_warning(about_1930, {"birth_date": "1938"})
        self.assert_no_warning({"birth_date": "1930"}, {"birth_date": "1938", "birth_date_approximate": True})
        self.assert_warning("born after", about_1930, {"birth_date": "1900"})
        self.assert_no_warning(
            {"death_date": "1950", "death_date_approximate": True, "sex": "f"}, {"birth_date": "1954"}
        )

    def test_the_room_of_an_approximate_date_is_five_years(self):
        about_1930 = {"birth_date": "1930", "birth_date_approximate": True}
        self.assert_warning("less than 12", about_1930, {"birth_date": "1936"})
        self.assert_no_warning(about_1930, {"birth_date": "1937"})

    def test_a_person_has_no_warning_about_the_other_parent(self):
        father = make_person("Rui", birth_date="1960")
        mother = make_person("Marta", birth_date="1985")
        make_union(father, mother, children=[make_person("Leo", birth_date="1990")])

        self.assertEqual(person_date_warnings(father), [])
        self.assertEqual(len(person_date_warnings(mother)), 1)

    def test_a_child_in_two_unions_of_the_couple_is_warned_about_once(self):
        mother = make_person("Marta", birth_date="1985")
        child = make_person("Leo", birth_date="1990")
        for _union in range(2):
            make_union(mother, children=[child])

        self.assertEqual(len(person_date_warnings(mother)), 1)

    def test_nothing_is_said_about_adopted_or_foster_children(self):
        for kind in ("adoptive", "foster"):
            self.assert_no_warning({"birth_date": "1930"}, {"birth_date": "1900"}, kind=kind)

    def test_unknown_dates_say_nothing(self):
        self.assert_no_warning({}, {"birth_date": "1900"})
        self.assert_no_warning({"birth_date": "1930", "death_date": "1931"}, {})


class LongLifeTests(TestCase):
    def warnings(self, **fields) -> list[str]:
        with translation.override("en"):
            return person_date_warnings(make_person("Leo", **fields))

    def test_a_life_of_more_than_120_years(self):
        self.assertEqual(len(self.warnings(birth_date="1800", death_date="1922")), 1)
        self.assertEqual(self.warnings(birth_date="1800", death_date="1921"), [])
        self.assertEqual(self.warnings(birth_date="1800", death_date="1925", birth_date_approximate=True), [])

    def test_somebody_very_old_who_is_not_marked_as_deceased(self):
        self.assertEqual(len(self.warnings(birth_date="1800")), 1)
        self.assertEqual(self.warnings(birth_date="1800", deceased=True), [])
        self.assertEqual(self.warnings(birth_date=str(timezone.localdate().year - 120)), [])


    def test_the_day_is_the_one_of_the_family_not_the_utc_one(self):
        with clock_at(2026, 12, 31, hour=23):  # already 1 January in UTC
            self.assertEqual(self.warnings(birth_date="1906-01-01"), [])
        with clock_at(2027, 1, 1):
            self.assertEqual(len(self.warnings(birth_date="1906-01-01")), 1)


class PanelTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser("owner", password="x"))

    def warnings(self, response) -> list[str]:
        return [str(message) for message in response.context["messages"] if message.level_tag == "warning"]

    def test_a_year_in_the_future_shows_an_error_and_saves_nothing(self):
        response = self.client.post("/painel/family/person/add/", {**PERSON_FORM, "birth_date": "2962"})

        self.assertIn("birth_date", response.context["adminform"].form.errors)
        self.assertFalse(Person.objects.exists())

    def test_a_union_with_unlikely_ages_is_saved_with_a_warning_for_each_parent(self):
        alvaro = make_person(birth_date="1930")
        rita = make_person("Rita", "Palmeira", birth_date="1930")
        pedro = make_person("Pedro", "Figueira", birth_date="1900")

        response = self.client.post(
            "/painel/family/union/add/",
            {
                "partner1": str(alvaro.pk),
                "partner2": str(rita.pk),
                "kind": "marriage",
                "start_date": "",
                "end_date": "",
                "story": "",
                **inline_children((pedro, "biological")),
            },
            follow=True,
        )

        self.assertTrue(ChildLink.objects.exists())
        warnings = self.warnings(response)
        self.assertEqual(len(warnings), 2)
        self.assertIn("Álvaro Figueira Nogueira", warnings[0])
        self.assertIn("Rita Palmeira", warnings[1])

    def test_a_person_with_an_unlikely_age_is_saved_with_a_warning(self):
        alvaro = make_person(birth_date="1962")
        make_union(alvaro, children=[make_person("Pedro", "Figueira", birth_date="1990")])

        response = self.client.post(
            f"/painel/family/person/{alvaro.pk}/change/", {**PERSON_FORM, "birth_date": "1992"}, follow=True
        )

        alvaro.refresh_from_db()
        self.assertEqual(alvaro.birth_date, "1992")
        self.assertEqual(len(self.warnings(response)), 1)
        self.assertIn("Pedro Figueira", self.warnings(response)[0])


class DemoFamilyTests(DemoFamilyTestCase):
    def test_the_invented_family_has_no_warning(self):
        warnings = [text for person in Person.objects.all() for text in person_date_warnings(person)]
        warnings += [text for union in Union.objects.all() for text in union_date_warnings(union)]

        self.assertEqual(warnings, [])
