"""The admin panel: where the owner fills in the family, on their own computer."""
import io
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from family.models import ChildLink, Clip, Person, Photo, Place, Recipe, Union

from . import media_samples
from .base import IsolatedFilesMixin
from .test_models import make_person, make_union

PERSON_FORM = {
    "given_name": "Álvaro",
    "surname": "Figueira Nogueira",
    "nickname": "Alvinho",
    "other_names": "",
    "sex": "m",
    "identifier": "",
    "birth_date": "14/03/1962",
    "death_date": "",
    "occupation": "carpinteiro",
    "tags": "músico, emigrante",
    "interview_url": "",
    "confirmed": "on",
    "source": "contado pela tia Marta",
    "tastes": "",
    "childhood": "",
    "work": "",
    "love": "",
    "origins": "",
    "memories": "",
    "legacy": "",
    "remembrance": "",
}


def inline_children(*rows, initial=0):
    """Form data of the "children" table inside the union form."""
    data = {
        "child_links-TOTAL_FORMS": str(len(rows)),
        "child_links-INITIAL_FORMS": str(initial),
        "child_links-MIN_NUM_FORMS": "0",
        "child_links-MAX_NUM_FORMS": "1000",
    }
    for index, (child, kind) in enumerate(rows):
        data[f"child_links-{index}-child"] = str(child.pk)
        data[f"child_links-{index}-kind"] = kind
    return data


class AdminTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_superuser("owner", password="x")

    def setUp(self):
        self.client.force_login(self.owner)


class PersonAdminTests(AdminTestCase):
    def test_admin_is_in_portuguese_by_default(self):
        response = self.client.get("/painel/family/person/add/")

        self.assertContains(response, "Adicionar pessoa")
        self.assertContains(response, "Data de nascimento")

    def test_person_can_be_added(self):
        response = self.client.post("/painel/family/person/add/", PERSON_FORM)

        self.assertRedirects(response, "/painel/family/person/")
        person = Person.objects.get()
        self.assertEqual(person.identifier, "alvaro-figueira-1962")
        self.assertEqual(person.birth_date, "1962-03-14")
        self.assertEqual(person.tag_list, ["músico", "emigrante"])

    def test_the_birth_can_be_hidden_from_visitors(self):
        self.client.post("/painel/family/person/add/", {**PERSON_FORM, "hide_birth_details": "on"})

        person = Person.objects.get()
        self.assertTrue(person.hide_birth_details)
        self.assertEqual(person.birth_date, "1962-03-14")  # nothing is lost

    def test_invalid_date_shows_an_error_in_portuguese(self):
        response = self.client.post(
            "/painel/family/person/add/", {**PERSON_FORM, "birth_date": "31/02/1962"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Escreva a data como DD/MM/AAAA ou só o ano (AAAA).")
        self.assertFalse(Person.objects.exists())

    def test_repeated_identifier_shows_an_error(self):
        make_person(identifier="alvaro-figueira-1962")

        response = self.client.post(
            "/painel/family/person/add/", {**PERSON_FORM, "identifier": "alvaro-figueira-1962"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "errorlist")
        self.assertEqual(Person.objects.count(), 1)

    def test_identifier_can_be_typed_only_when_creating(self):
        person = make_person(birth_date="1962")

        add_page = self.client.get("/painel/family/person/add/")
        change_page = self.client.get(f"/painel/family/person/{person.pk}/change/")

        self.assertContains(add_page, 'name="identifier"')
        self.assertNotContains(change_page, 'name="identifier"')
        self.assertContains(change_page, "alvaro-figueira-1962")

    def test_editing_a_person_keeps_the_identifier(self):
        person = make_person(birth_date="1962")

        response = self.client.post(
            f"/painel/family/person/{person.pk}/change/",
            {**PERSON_FORM, "given_name": "Raimundo", "birth_date": "1963"},
        )

        self.assertRedirects(response, "/painel/family/person/")
        person.refresh_from_db()
        self.assertEqual(person.given_name, "Raimundo")
        self.assertEqual(person.identifier, "alvaro-figueira-1962")

    def test_broken_link_in_a_text_is_saved_with_a_clear_warning(self):
        response = self.client.post(
            "/painel/family/person/add/",
            {**PERSON_FORM, "childhood": "Brincava com [[marta-figueira-1964]]."},
            follow=True,
        )

        self.assertTrue(Person.objects.filter(identifier="alvaro-figueira-1962").exists())
        warnings = [str(message) for message in response.context["messages"] if message.level_tag == "warning"]
        self.assertEqual(len(warnings), 1)
        self.assertIn("Infância e juventude", warnings[0])
        self.assertIn("[[marta-figueira-1964]]", warnings[0])
        self.assertIn("não existe nenhuma pessoa", warnings[0])

    def test_text_without_problems_has_no_warning(self):
        make_person("Marta", "Figueira", birth_date="1964")

        response = self.client.post(
            "/painel/family/person/add/",
            {**PERSON_FORM, "childhood": "Brincava com [[marta-figueira-1964]]."},
            follow=True,
        )

        warnings = [message for message in response.context["messages"] if message.level_tag == "warning"]
        self.assertEqual(warnings, [])

    def test_person_has_a_link_to_their_page_on_the_site(self):
        person = make_person(birth_date="1962")

        self.assertEqual(person.get_absolute_url(), "/pt-br/people/alvaro-figueira-1962/")
        response = self.client.get(f"/painel/family/person/{person.pk}/change/")
        self.assertContains(response, "viewsitelink")

    def test_people_can_be_searched_by_name(self):
        make_person(birth_date="1962")
        make_person("Rita", "Palmeira")

        response = self.client.get("/painel/family/person/?q=rita")

        self.assertContains(response, "Rita Palmeira")
        self.assertNotContains(response, "Álvaro Figueira")


class DeleteMentionedPersonTests(AdminTestCase):
    """Deleting a person says which texts would be left with a broken link."""

    def setUp(self):
        super().setUp()
        self.marta = make_person("Marta", "Figueira", birth_date="1964")
        self.leo = make_person("Leo", "Macieira", birth_date="1990")
        self.ana = make_person("Ana", "Macieira", childhood="Com [[ marta-figueira-1964 | a tia]].")
        self.union = make_union(self.ana, story="Apresentados por [[marta-figueira-1964]].")
        self.cake = Recipe.objects.create(slug="cake", title="Bolo", text="De [[marta-figueira-1964]].")
        self.links = [
            f"/painel/family/person/{self.ana.pk}/change/",
            f"/painel/family/union/{self.union.pk}/change/",
            f"/painel/family/recipe/{self.cake.pk}/change/",
        ]

    def delete_selected(self, *people, **data):
        return self.client.post(
            "/painel/family/person/",
            {"action": "delete_selected", "_selected_action": [person.pk for person in people], **data},
        )

    def assert_warns(self, response):
        self.assertEqual([mention.url for mention in response.context["mentions"]], self.links)
        for link in self.links:
            self.assertContains(response, f'href="{link}"')
        self.assertContains(response, "Infância e juventude")
        self.assertContains(response, 'name="post"')  # it can still be confirmed

    def test_the_confirmation_lists_the_texts_with_a_link_to_edit(self):
        self.assert_warns(self.client.get(f"/painel/family/person/{self.marta.pk}/delete/"))

    def test_deleting_several_people_lists_them_too(self):
        self.assert_warns(self.delete_selected(self.marta, self.leo))

    def test_a_person_nobody_mentions_has_no_warning(self):
        for response in (
            self.client.get(f"/painel/family/person/{self.leo.pk}/delete/"),
            self.delete_selected(self.leo),
        ):
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, 'class="raizes-mentions"')

    def test_texts_that_are_deleted_too_are_not_listed(self):
        self.marta.work = "Mãe de [[leo-macieira-1990]] e irmã de [[marta-figueira-1964]]."
        self.marta.save()

        response = self.delete_selected(self.marta, self.leo)

        self.assertEqual([mention.url for mention in response.context["mentions"]], self.links)

    def test_the_pages_are_whole_in_each_language(self):
        # Django leaves some of these texts out of its Spanish.
        alone, partner = self.leo, self.ana
        for language, run, sure, protected in (
            ("pt-br", "Executar", "quer remover “Leo Macieira” (pessoa)?", "Para remover “Ana Macieira” (pessoa)"),
            ("es", "Ejecutar", "quieres eliminar “Leo Macieira” (persona)?", "Para eliminar “Ana Macieira” (persona)"),
        ):
            with self.subTest(language=language):
                headers = {"HTTP_ACCEPT_LANGUAGE": language}
                people = self.client.get("/painel/family/person/", **headers)
                self.assertContains(people, f">{run}</button>")
                self.assertContains(
                    self.client.get(f"/painel/family/person/{alone.pk}/delete/", **headers), sure
                )
                self.assertContains(
                    self.client.get(f"/painel/family/person/{partner.pk}/delete/", **headers), protected
                )

    def test_the_message_after_deleting_is_well_written(self):
        for language, person, words in (
            ("pt-br", self.leo, "Você removeu “Leo Macieira” (pessoa)."),
            ("es", self.marta, "Eliminaste “Marta Figueira” (persona)."),
        ):
            with self.subTest(language=language):
                response = self.client.post(
                    f"/painel/family/person/{person.pk}/delete/",
                    {"post": "yes"},
                    follow=True,
                    HTTP_ACCEPT_LANGUAGE=language,
                )
                self.assertContains(response, words)

    def test_both_ways_still_delete(self):
        self.client.post(f"/painel/family/person/{self.marta.pk}/delete/", {"post": "yes"})
        self.delete_selected(self.leo, post="yes")

        self.assertEqual(list(Person.objects.all()), [self.ana])


class UnionAdminTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.alvaro = make_person(birth_date="1962")
        self.rita = make_person("Rita", "Palmeira", birth_date="1964")
        self.pedro = make_person("Pedro", "Figueira", birth_date="1990")
        self.form = {
            "partner1": str(self.alvaro.pk),
            "partner2": str(self.rita.pk),
            "kind": "marriage",
            "start_date": "1988",
            "end_date": "",
            "story": "Conheceram-se em um baile.",
        }

    def test_union_with_a_child_can_be_added(self):
        response = self.client.post(
            "/painel/family/union/add/",
            {**self.form, **inline_children((self.pedro, "biological"))},
        )

        self.assertRedirects(response, "/painel/family/union/")
        union = Union.objects.get()
        self.assertEqual(union.partners, [self.alvaro, self.rita])
        link = union.child_links.get()
        self.assertEqual((link.child, link.kind), (self.pedro, "biological"))

    def test_union_with_an_unknown_partner_can_be_added(self):
        response = self.client.post(
            "/painel/family/union/add/",
            {**self.form, "partner2": "", **inline_children((self.pedro, "foster"))},
        )

        self.assertRedirects(response, "/painel/family/union/")
        self.assertIsNone(Union.objects.get().partner2)
        self.assertEqual(ChildLink.objects.get().kind, "foster")

    def test_same_person_twice_shows_an_error_in_portuguese(self):
        response = self.client.post(
            "/painel/family/union/add/",
            {**self.form, "partner2": str(self.alvaro.pk), **inline_children()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Uma união precisa de duas pessoas diferentes.")
        self.assertFalse(Union.objects.exists())

    def test_partner_as_their_own_child_shows_an_error(self):
        response = self.client.post(
            "/painel/family/union/add/",
            {**self.form, **inline_children((self.alvaro, "biological"))},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Uma pessoa não pode ser filha da própria união.")
        self.assertFalse(Union.objects.exists())

    def test_same_child_twice_shows_an_error(self):
        response = self.client.post(
            "/painel/family/union/add/",
            {
                **self.form,
                **inline_children((self.pedro, "biological"), (self.pedro, "adoptive")),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Union.objects.exists())

    def test_broken_link_in_the_story_is_saved_with_a_warning(self):
        response = self.client.post(
            "/painel/family/union/add/",
            {**self.form, "story": "Apresentados por [[ninguem-1]].", **inline_children()},
            follow=True,
        )

        self.assertTrue(Union.objects.exists())
        warnings = [str(message) for message in response.context["messages"] if message.level_tag == "warning"]
        self.assertEqual(len(warnings), 1)
        self.assertIn("[[ninguem-1]]", warnings[0])

    def test_a_wrong_child_can_be_removed_when_somebody_is_already_their_own_ancestor(self):
        union = make_union(self.alvaro, self.rita, children=[self.pedro])
        make_union(self.pedro, children=[make_person("Leo", "Figueira", birth_date="2015")])
        # Saved without the checks, as before they existed: Leo with his own grandmother.
        Union.objects.filter(pk=union.pk).update(partner2=Person.objects.get(given_name="Leo"))
        link = union.child_links.get()
        form = {
            **self.form,
            "partner2": str(Person.objects.get(given_name="Leo").pk),
            **inline_children((self.pedro, "biological"), initial=1),
            "child_links-0-id": str(link.pk),
            "child_links-0-union": str(union.pk),
        }
        url = f"/painel/family/union/{union.pk}/change/"

        kept = self.client.post(url, form)
        self.assertEqual(kept.status_code, 200)
        self.assertTrue(union.child_links.exists())

        removed = self.client.post(url, {**form, "child_links-0-DELETE": "on"})
        self.assertRedirects(removed, "/painel/family/union/")
        self.assertFalse(union.child_links.exists())

    def test_children_without_a_birth_date_are_last_in_the_form(self):
        zoe, ana = make_person("Zoe", "Figueira"), make_person("Ana", "Figueira")
        leo = make_person("Leo", "Figueira", birth_date="1988")
        union = make_union(self.alvaro, children=[zoe, self.pedro, ana, leo])

        response = self.client.get(f"/painel/family/union/{union.pk}/change/")

        forms = response.context["inline_admin_formsets"][0].formset.initial_forms
        self.assertEqual([form.instance.child for form in forms], [leo, self.pedro, zoe, ana])

    def test_ancestor_as_child_shows_an_error_when_editing(self):
        make_union(self.alvaro, self.rita, children=[self.pedro])
        pedro_union = make_union(self.pedro)

        response = self.client.post(
            f"/painel/family/union/{pedro_union.pk}/change/",
            {
                "partner1": str(self.pedro.pk),
                "partner2": "",
                "kind": "",
                "start_date": "",
                "end_date": "",
                "story": "",
                **inline_children((self.alvaro, "biological")),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "é antepassada de alguém do casal")
        self.assertFalse(pedro_union.child_links.exists())


class AdminSiteTests(AdminTestCase):
    def test_every_model_has_a_list_page(self):
        for name in ("person", "union", "place", "photo", "recipe"):
            with self.subTest(model=name):
                self.assertEqual(self.client.get(f"/painel/family/{name}/").status_code, 200)
                self.assertEqual(self.client.get(f"/painel/family/{name}/add/").status_code, 200)

    def test_queries_of_the_lists_do_not_grow_with_the_family(self):
        def add_one_of_each(number):
            place = Place.objects.create(slug=f"place-{number}", name="Place")
            first = Person.objects.create(given_name="First", birth_place=place)
            second = Person.objects.create(given_name="Second")
            Union.objects.create(partner1=first, partner2=second)
            Photo.objects.create(image="photos/a.png", place=place)
            Clip.objects.create(file="clips/a.mp3")
            Recipe.objects.create(slug=f"recipe-{number}", title="Recipe", author=first)

        def queries():
            counts = {}
            for name in ("person", "union", "place", "photo", "clip", "recipe"):
                with CaptureQueriesContext(connection) as captured:
                    self.client.get(f"/painel/family/{name}/")
                counts[name] = len(captured)
            return counts

        add_one_of_each(1)
        queries()  # the first visit also reads what Django then remembers
        few = queries()
        for number in range(2, 8):
            add_one_of_each(number)

        self.assertEqual(queries(), few)

    def test_header_says_which_family_is_loaded(self):
        response = self.client.get("/painel/")

        self.assertContains(response, "família inventada")

    def test_admin_needs_a_login(self):
        self.client.logout()

        response = self.client.get("/painel/family/person/")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/painel/login/", response["Location"])


class LeftoverFilesTests(IsolatedFilesMixin, AdminTestCase):
    """Deleting or replacing a photo leaves its file: the owner is told."""

    def setUp(self):
        super().setUp()
        image = io.BytesIO()
        Image.new("RGB", (4, 4)).save(image, "PNG")
        self.image = image.getvalue()
        self.photo = Photo.objects.create(image=SimpleUploadedFile("festa.png", self.image), caption="Festa")

    def notices(self, address, data):
        response = self.client.post(address, data, follow=True)
        self.assertEqual(response.status_code, 200)
        return [str(message) for message in response.context["messages"] if "limpar" in str(message)]

    def test_after_deleting_a_photo(self):
        address = reverse("admin:family_photo_delete", args=[self.photo.pk])

        self.assertEqual(len(self.notices(address, {"post": "yes"})), 1)
        self.assertFalse(Photo.objects.exists())

    def test_after_deleting_several_from_the_list(self):
        data = {"action": "delete_selected", "_selected_action": [self.photo.pk], "post": "yes"}

        self.assertEqual(len(self.notices(reverse("admin:family_photo_changelist"), data)), 1)
        self.assertFalse(Photo.objects.exists())

    def test_after_replacing_a_photo_but_not_after_changing_its_caption(self):
        address = reverse("admin:family_photo_change", args=[self.photo.pk])

        self.assertEqual(self.notices(address, {"caption": "Outra"}), [])
        replaced = {"caption": "Outra", "image": SimpleUploadedFile("nova.png", self.image)}
        self.assertEqual(len(self.notices(address, replaced)), 1)

    def test_not_after_deleting_somebody_without_a_photo(self):
        person = make_person("Lia")

        self.assertEqual(self.notices(reverse("admin:family_person_delete", args=[person.pk]), {"post": "yes"}), [])
        self.assertFalse(Person.objects.exists())


class ClipAdminTests(IsolatedFilesMixin, AdminTestCase):
    def upload(self, name, content):
        return self.client.post(
            reverse("admin:family_clip_add"), {"file": SimpleUploadedFile(name, content), "caption": "Conversa"}
        )

    def test_a_good_recording_is_accepted_and_kept_whole(self):
        for name, make in (("a.mp3", media_samples.mp3), ("b.MP4", media_samples.mp4), ("c.webm", media_samples.webm), ("d.opus", media_samples.ogg_opus)):
            with self.subTest(name=name):
                response = self.upload(name, make())

                self.assertEqual(response.status_code, 302)
                clip = Clip.objects.latest("id")
                self.assertEqual((Path(settings.MEDIA_ROOT) / clip.file.name).read_bytes(), make())

    def test_a_recording_that_cannot_be_cleaned_is_refused(self):
        for name, content in (("a.mp3", b"not a song"), ("a.mp4", media_samples.webm()), ("a.exe", b"x")):
            with self.subTest(name=name):
                response = self.upload(name, content)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(len(response.context["errors"]), 1)
                self.assertFalse(Clip.objects.exists())

    def test_an_old_recording_that_cannot_be_cleaned_is_pointed_out_in_the_list(self):
        self.upload("a.mp3", media_samples.mp3())
        clip = Clip.objects.get()
        address = reverse("admin:family_clip_changelist")
        self.assertEqual(list(self.client.get(address, follow=True).context["messages"])[1:], [])

        (Path(settings.MEDIA_ROOT) / clip.file.name).write_bytes(b"not a song")

        (message,) = self.client.get(address).context["messages"]
        self.assertIn("Conversa", str(message))

    def test_somebody_who_cannot_see_the_recordings_is_told_nothing_about_them(self):
        Clip.objects.create(file="clips/none.mp3", caption="Conversa")
        staff = get_user_model().objects.create_user("other", password="x", is_staff=True)
        self.client.force_login(staff)

        self.assertEqual(self.client.get(reverse("admin:family_clip_changelist")).status_code, 403)

        # Nor on the next page of the panel, where waiting messages are shown.
        self.assertEqual(list(self.client.get(reverse("admin:index")).context["messages"]), [])

    def test_the_list_does_not_clean_again_what_is_already_clean(self):
        self.upload("a.mp3", media_samples.mp3())
        address = reverse("admin:family_clip_changelist")
        self.client.get(address)

        with mock.patch("family.images.clean_recording", side_effect=AssertionError):
            self.assertEqual(self.client.get(address).status_code, 200)
