"""The data models and their validations."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import translation

from family.models import ChildLink, Person, Place, Recipe, RetiredIdentifier, Union


def make_person(given_name="Álvaro", surname="Figueira Nogueira", **fields) -> Person:
    """Create a person the way the admin does: validate, then save."""
    person = Person(given_name=given_name, surname=surname, **fields)
    person.full_clean()
    person.save()
    return person


def make_union(partner1, partner2=None, children=(), **fields) -> Union:
    union = Union(partner1=partner1, partner2=partner2, **fields)
    union.full_clean()
    union.save()
    for child in children:
        link = ChildLink(union=union, child=child)
        link.full_clean()
        link.save()
    return union


class PersonIdentifierTests(TestCase):
    def test_identifier_is_created_from_name_and_birth_year(self):
        person = make_person(birth_date="1962-03-14")

        self.assertEqual(person.identifier, "alvaro-figueira-1962")

    def test_second_person_with_same_name_and_year_gets_a_suffix(self):
        make_person(birth_date="1962")
        second = make_person(birth_date="1962")

        self.assertEqual(second.identifier, "alvaro-figueira-1962-2")

    def test_unknown_birth_year_uses_a_number(self):
        self.assertEqual(make_person("Maria", "Silva").identifier, "maria-silva-1")

    def test_identifier_of_a_very_long_name_fits_the_field(self):
        person = make_person("A" * 99, "Figueira", birth_date="1962")

        self.assertLessEqual(len(person.identifier), Person._meta.get_field("identifier").max_length)
        self.assertTrue(person.identifier.endswith("-1962"))
        person.full_clean()  # the form accepts it again when the person is edited

    def test_typed_identifier_is_kept(self):
        person = make_person(identifier="alvinho-1962", birth_date="1962")

        self.assertEqual(person.identifier, "alvinho-1962")

    def test_identifier_with_invalid_characters_is_rejected(self):
        with self.assertRaises(ValidationError) as caught:
            make_person(identifier="Álvaro Figueira")

        self.assertIn("identifier", caught.exception.message_dict)

    def test_repeated_identifier_is_rejected(self):
        make_person(identifier="alvaro-figueira-1962")

        with self.assertRaises(ValidationError) as caught:
            make_person(identifier="alvaro-figueira-1962")

        self.assertIn("identifier", caught.exception.message_dict)

    def test_the_identifier_of_a_deleted_person_is_never_given_to_another(self):
        # The stories that mention the first one would silently name the second.
        make_person("Ana Lúcia", "Silva Lima", birth_date="1980").delete()

        second = make_person("Ana Maria", "Silva Castro", birth_date="1980")

        self.assertEqual(second.identifier, "ana-silva-1980-2")

    def test_deleting_several_people_at_once_reserves_every_identifier(self):
        make_person("Ana", "Silva", birth_date="1980")
        make_person("Rui", "Silva", birth_date="1981")
        Person.objects.all().delete()

        self.assertEqual(make_person("Ana", "Silva", birth_date="1980").identifier, "ana-silva-1980-2")
        self.assertEqual(make_person("Rui", "Silva", birth_date="1981").identifier, "rui-silva-1981-2")

    def test_the_identifier_of_a_deleted_person_cannot_be_typed(self):
        make_person(identifier="ana-silva-1980").delete()

        with self.assertRaises(ValidationError) as caught:
            make_person(identifier="ana-silva-1980")
        self.assertIn("identifier", caught.exception.message_dict)
        with self.assertRaises(ValueError):
            Person(given_name="Ana", identifier="ana-silva-1980").save()

    def test_a_deletion_that_is_undone_reserves_nothing(self):
        person = make_person(identifier="ana-silva-1980")
        with self.assertRaises(RuntimeError), transaction.atomic():
            person.delete()
            raise RuntimeError

        Person.objects.get(identifier="ana-silva-1980").full_clean()
        self.assertFalse(RetiredIdentifier.objects.exists())

    def test_the_name_of_a_deleted_person_is_not_kept(self):
        make_person(identifier="ana-silva-1980").delete()

        self.assertNotIn("ana", RetiredIdentifier.objects.get().digest)

    def test_identifier_does_not_change_when_name_or_date_is_corrected(self):
        person = make_person(birth_date="1962")
        person.given_name = "Raimundo"
        person.birth_date = "1963"
        person.full_clean()
        person.save()

        self.assertEqual(Person.objects.get(pk=person.pk).identifier, "alvaro-figueira-1962")

    def test_changing_the_identifier_is_rejected(self):
        person = make_person(birth_date="1962")
        person.identifier = "another-name-1962"

        with self.assertRaises(ValidationError) as caught:
            person.full_clean()

        self.assertIn("identifier", caught.exception.message_dict)

    def test_saving_a_changed_identifier_without_validating_is_refused(self):
        person = make_person(birth_date="1962")
        person.identifier = "another-name-1962"

        with self.assertRaises(ValueError):
            person.save()


class PersonDateTests(TestCase):
    def test_brazilian_date_format_is_stored_as_iso(self):
        person = make_person(birth_date="14/03/1962")

        self.assertEqual(person.birth_date, "1962-03-14")

    def test_invalid_date_has_a_message_in_portuguese(self):
        with translation.override("pt-br"), self.assertRaises(ValidationError) as caught:
            make_person(birth_date="31/02/1962")

        self.assertEqual(
            caught.exception.message_dict["birth_date"],
            ["Escreva a data como DD/MM/AAAA ou só o ano (AAAA)."],
        )

    def test_death_before_birth_is_rejected(self):
        with self.assertRaises(ValidationError) as caught:
            make_person(birth_date="1962", death_date="1950")

        self.assertIn("death_date", caught.exception.message_dict)

    def test_death_in_the_birth_year_is_accepted_when_only_the_year_is_known(self):
        person = make_person(birth_date="1962-03-14", death_date="1962")

        self.assertEqual(person.death_date, "1962")

    def test_person_with_death_date_is_marked_as_deceased(self):
        person = make_person(birth_date="1900", death_date="1980")

        self.assertTrue(person.deceased)
        self.assertTrue(person.is_deceased)

    def test_person_can_be_deceased_without_a_known_date(self):
        person = make_person(deceased=True)

        self.assertTrue(person.is_deceased)

    def test_years_of_a_living_person(self):
        self.assertEqual(make_person(birth_date="1962-03-14").years_display, "1962")

    def test_years_of_a_deceased_person(self):
        person = make_person(birth_date="1900-01-02", death_date="1980")

        self.assertEqual(person.years_display, "1900–1980")

    def test_years_with_an_approximate_birth(self):
        person = make_person(
            birth_date="1885", birth_date_approximate=True, death_date="1950"
        )

        self.assertEqual(person.years_display, "c. 1885–1950")

    def test_years_of_a_deceased_person_without_death_date(self):
        self.assertEqual(make_person(birth_date="1885", deceased=True).years_display, "1885–?")

    def test_years_when_only_the_death_is_known(self):
        self.assertEqual(make_person(death_date="1950").years_display, "?–1950")

    def test_years_when_nothing_is_known(self):
        self.assertEqual(make_person().years_display, "")


class PersonFieldTests(TestCase):
    def test_full_name(self):
        self.assertEqual(make_person().full_name, "Álvaro Figueira Nogueira")

    def test_full_name_without_surname(self):
        self.assertEqual(make_person("Benedita", "").full_name, "Benedita")

    def test_initials_use_the_given_name_and_the_last_surname(self):
        self.assertEqual(make_person().initials, "ÁN")
        self.assertEqual(make_person("Benedita", "").initials, "B")

    def test_tags_are_tidied_up(self):
        person = make_person(tags="  Músico, emigrante ,músico,, ")

        self.assertEqual(person.tags, "músico, emigrante")
        self.assertEqual(person.tag_list, ["músico", "emigrante"])

    def test_interview_accepts_the_two_youtube_formats(self):
        first = make_person(interview_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        second = make_person(interview_url="https://youtu.be/dQw4w9WgXcQ")

        self.assertEqual(first.youtube_id, "dQw4w9WgXcQ")
        self.assertEqual(second.youtube_id, "dQw4w9WgXcQ")

    def test_interview_from_another_site_has_a_message_in_portuguese(self):
        with translation.override("pt-br"), self.assertRaises(ValidationError) as caught:
            make_person(interview_url="https://vimeo.com/123456")

        self.assertEqual(
            caught.exception.message_dict["interview_url"],
            [
                "Cole o link do vídeo no YouTube, num destes formatos: "
                "https://www.youtube.com/watch?v=CODIGO ou https://youtu.be/CODIGO."
            ],
        )

    def test_person_without_interview_has_no_video(self):
        self.assertIsNone(make_person().youtube_id)

    def test_place_in_use_cannot_be_deleted(self):
        place = Place.objects.create(slug="ouro-preto", name="Ouro Preto, Brasil")
        make_person(birth_place=place)

        with self.assertRaises(ProtectedError):
            place.delete()


class PlaceTests(TestCase):
    def test_latitude_out_of_range_is_rejected(self):
        place = Place(slug="nowhere", name="Nowhere", latitude=120, longitude=10)

        with self.assertRaises(ValidationError) as caught:
            place.full_clean()

        self.assertIn("latitude", caught.exception.message_dict)

    def test_latitude_without_longitude_is_rejected(self):
        place = Place(slug="half", name="Half", latitude=10)

        with self.assertRaises(ValidationError) as caught:
            place.full_clean()

        self.assertIn("longitude", caught.exception.message_dict)

    def test_place_without_coordinates_is_accepted(self):
        Place(slug="somewhere", name="Somewhere").full_clean()


class UnionTests(TestCase):
    def setUp(self):
        self.alvaro = make_person(birth_date="1962")
        self.rita = make_person("Rita", "Palmeira", birth_date="1964")

    def test_union_between_two_people(self):
        union = make_union(self.alvaro, self.rita, kind=Union.Kind.MARRIAGE, start_date="1988")

        self.assertEqual(union.partners, [self.alvaro, self.rita])
        self.assertEqual(union.partner_of(self.alvaro), self.rita)

    def test_union_with_an_unknown_partner(self):
        union = make_union(self.rita)

        self.assertEqual(union.partners, [self.rita])
        self.assertIsNone(union.partner_of(self.rita))

    def test_person_cannot_be_in_a_union_with_themselves(self):
        with self.assertRaises(ValidationError) as caught:
            make_union(self.alvaro, self.alvaro)

        self.assertIn("partner2", caught.exception.message_dict)

    def test_end_before_start_is_rejected(self):
        with self.assertRaises(ValidationError) as caught:
            make_union(self.alvaro, self.rita, start_date="1988", end_date="1980")

        self.assertIn("end_date", caught.exception.message_dict)

    def test_union_without_end_is_current(self):
        self.assertFalse(make_union(self.alvaro, self.rita, start_date="1988").is_ended)

    def test_union_with_end_date_is_ended(self):
        union = make_union(self.alvaro, self.rita, start_date="1988", end_date="2001")

        self.assertTrue(union.is_ended)
        self.assertTrue(union.ended)

    def test_union_can_be_ended_without_a_known_date(self):
        self.assertTrue(make_union(self.alvaro, self.rita, ended=True).is_ended)

    def test_person_in_a_union_cannot_be_deleted(self):
        make_union(self.alvaro, self.rita)

        with self.assertRaises(ProtectedError):
            self.alvaro.delete()


class ChildLinkTests(TestCase):
    def setUp(self):
        self.alvaro = make_person(birth_date="1962")
        self.rita = make_person("Rita", "Palmeira", birth_date="1964")
        self.pedro = make_person("Pedro", "Figueira", birth_date="1990")
        self.union = make_union(self.alvaro, self.rita, children=[self.pedro])

    def test_link_is_biological_by_default(self):
        self.assertEqual(self.union.child_links.get().kind, ChildLink.Kind.BIOLOGICAL)

    def test_person_can_be_a_child_in_more_than_one_union(self):
        stepfather = make_person("Luis", "Pérez", birth_date="1960")
        second_union = make_union(self.rita, stepfather)
        link = ChildLink(union=second_union, child=self.pedro, kind=ChildLink.Kind.FOSTER)
        link.full_clean()
        link.save()

        self.assertEqual(self.pedro.parent_links.count(), 2)

    def test_same_child_twice_in_the_same_union_is_rejected(self):
        with self.assertRaises(ValidationError):
            ChildLink(union=self.union, child=self.pedro).full_clean()

    def test_partner_cannot_be_a_child_of_their_own_union(self):
        with self.assertRaises(ValidationError) as caught:
            ChildLink(union=self.union, child=self.alvaro).full_clean()

        self.assertIn("child", caught.exception.message_dict)

    def test_person_cannot_be_the_child_of_their_own_descendant(self):
        ana = make_person("Ana", "Macieira", birth_date="1991")
        grandchild = make_person("Leo", "Figueira", birth_date="2015")
        pedro_union = make_union(self.pedro, ana, children=[grandchild])
        grandchild_union = make_union(grandchild)

        for union in (pedro_union, grandchild_union):
            with self.subTest(union=str(union)), self.assertRaises(ValidationError) as caught:
                ChildLink(union=union, child=self.alvaro).full_clean()
            self.assertIn("child", caught.exception.message_dict)

    def test_a_new_partner_cannot_descend_from_a_child_of_the_union(self):
        grandmother = make_person("Dalva", "Oliveira", birth_date="1940")
        first_union = make_union(grandmother, children=[self.rita])  # Rita > Pedro

        for field in ("partner1", "partner2"):
            for partner in (self.pedro, self.rita):
                union = Union.objects.get(pk=first_union.pk)
                setattr(union, field, partner)
                with self.subTest(field=field, partner=str(partner)):
                    with self.assertRaises(ValidationError) as caught:
                        union.full_clean()
                    self.assertEqual(list(caught.exception.message_dict), [field])

    def test_any_other_partner_is_accepted_in_a_union_with_children(self):
        self.union.partner2 = make_person("Luis", "Pérez", birth_date="1960")

        self.union.full_clean()

    def test_deleting_a_union_removes_its_child_links(self):
        self.union.delete()

        self.assertEqual(ChildLink.objects.count(), 0)
        self.assertTrue(Person.objects.filter(pk=self.pedro.pk).exists())


class RecipeTests(TestCase):
    def test_an_identifier_that_differs_only_in_capitals_is_rejected(self):
        # On Windows and macOS both pages would be the same file.
        Recipe.objects.create(slug="bolo", title="Bolo da avó")

        with self.assertRaises(ValidationError) as caught:
            Recipe(slug="Bolo", title="Bolo de milho").full_clean()

        self.assertEqual(list(caught.exception.message_dict), ["slug"])
        self.assertIn("Bolo da avó", str(caught.exception))

    def test_a_recipe_can_be_saved_again(self):
        recipe = Recipe.objects.create(slug="Bolo", title="Bolo")

        recipe.slug = "bolo"
        recipe.full_clean()
