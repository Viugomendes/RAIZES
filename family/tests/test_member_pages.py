"""What a relative with their own device sees: "My page", and what they are to each person."""
import re
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils.html import escape

from access.middleware import SESSION_KEY
from access.models import Member, SiteSettings, ViewerDevice
from family.export import export_site
from family.models import Person, Place

from .base import DemoFamilyTestCase
from .test_models import make_person, make_union

LIA = "lia-carvalho-1996"
STEP = re.compile(r'<li class="path-step">(.*?)</li>', re.DOTALL)
TAG = re.compile(r"<[^>]+>")


def text_of(html: str) -> str:
    return " ".join(TAG.sub(" ", html).split())


@override_settings(RAIZES_VIEW_GATE=True)
class MemberPagesTests(DemoFamilyTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.site = SiteSettings.get()
        cls.site.set_view_password("bolo-de-fuba")
        cls.member = Member.objects.create(person=Person.objects.get(identifier=LIA))

    def setUp(self):
        self.connect(self.client, self.member)

    def connect(self, client, member=None):
        device = ViewerDevice.objects.create(
            member=member, password_version=self.site.password_version
        )
        session = client.session
        session[SESSION_KEY] = str(device.pk)
        session.save()
        return client

    def page(self, path, client=None):
        response = (client or self.client).get(path)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def person_page(self, identifier, language="pt-br", client=None):
        return self.page(f"/{language}/people/{identifier}/", client)

    def sentence(self, html):
        """The heading of the block, or None without the block."""
        found = re.search(r'<h2 id="relationship-title">(.*?)</h2>', html, re.DOTALL)
        return found and text_of(found[1])

    # ----- My page -----------------------------------------------------------

    def test_the_header_of_every_page_leads_to_my_page(self):
        for language, label in (("pt-br", "Minha página"), ("es", "Mi página")):
            for path in ("", "tree/", "search/", "people/olga-figueira-1943/"):
                with self.subTest(language=language, path=path):
                    html = self.page(f"/{language}/{path}")
                    link = re.search(r'<a class="my-page"([^>]*)>(.*?)</a>', html, re.DOTALL)
                    self.assertIn(f'href="/{language}/people/{LIA}/"', link[1])
                    self.assertNotIn("aria-current", link[1])
                    self.assertEqual(text_of(link[2]), label)

    def test_my_own_page_says_so_and_has_no_relationship(self):
        for language, sentence in (("pt-br", "Esta é a sua página"), ("es", "Esta es tu página")):
            with self.subTest(language=language):
                html = self.person_page(LIA, language)
                self.assertEqual(self.sentence(html), sentence)
                self.assertNotIn("path-step", html)
                self.assertRegex(html, r'<a class="my-page"[^>]* aria-current="page"')

    # ----- What we are to each other -----------------------------------------

    def test_the_relationship_with_a_living_relative(self):
        for language, sentence in (("pt-br", "É sua tia-avó"), ("es", "Es tu tía abuela")):
            with self.subTest(language=language):
                self.assertEqual(
                    self.sentence(self.person_page("olga-figueira-1943", language)), sentence
                )

    def test_a_deceased_relative_is_told_in_the_past(self):
        for language, sentence in (("pt-br", "Era seu bisavô"), ("es", "Era tu bisabuelo")):
            with self.subTest(language=language):
                self.assertEqual(
                    self.sentence(self.person_page("vicente-carvalho-1910", language)), sentence
                )

    def test_deceased_without_a_date_is_the_past_too(self):
        Person.objects.filter(identifier="olga-figueira-1943").update(deceased=True)

        self.assertEqual(self.sentence(self.person_page("olga-figueira-1943")), "Era sua tia-avó")

    def test_the_path_goes_person_by_person(self):
        expected = [
            ("helena-figueira-1970", "madre"),
            ("anselmo-figueira-1940", "padre"),
            ("benedita-aroeira-1915", "madre"),
            ("olga-figueira-1943", "hija"),
        ]
        steps = STEP.findall(self.person_page("olga-figueira-1943", "es"))

        self.assertEqual(len(steps), len(expected))
        for step, (identifier, label) in zip(steps, expected):
            with self.subTest(person=identifier):
                name = escape(Person.objects.get(identifier=identifier).full_name)
                self.assertIn(f'href="/es/people/{identifier}/"', step)
                self.assertEqual(text_of(step), f"{label} {name}")

    def test_only_the_last_step_is_the_page_that_is_open(self):
        steps = STEP.findall(self.person_page("olga-figueira-1943"))

        self.assertEqual(
            ['aria-current="page"' in step for step in steps], [False] * (len(steps) - 1) + [True]
        )

    def test_a_union_that_ended_is_told_as_such(self):
        for language, sentence in (("pt-br", "É ex-marido da sua tia"), ("es", "Es exmarido de tu tía")):
            with self.subTest(language=language):
                self.assertEqual(self.sentence(self.person_page("mauro-ipe-1976", language)), sentence)

    def test_the_latest_union_decides_whatever_the_order_they_were_typed(self):
        lia, noel = self.member.person, make_person("Noel", "Oliveira", sex="m")
        # The latest was typed first, and only its year is known.
        for kind, start in (("marriage", "2010"), ("dating", "1995-03-01")):
            make_union(lia, noel, kind=kind, start_date=start, ended=True)

        self.assertEqual(self.sentence(self.person_page(noel.identifier)), "É seu ex-marido")

    def test_a_distant_relative_reads_well_in_the_sentence(self):
        alice = Person.objects.get(identifier="alice-loureiro-2016")
        client = self.connect(Client(), Member.objects.create(person=alice))
        for language, sentence in (("pt-br", "É uma parente sua"), ("es", "Es una familiar tuya")):
            with self.subTest(language=language):
                html = self.person_page("sofia-ipe-2006", language, client)
                self.assertEqual(self.sentence(html), sentence)
                self.assertTrue(STEP.findall(html))

    def test_someone_with_no_link(self):
        make_person("Noel", "Prado")
        stranger = Person.objects.get(given_name="Noel")
        for language, sentence in (
            ("pt-br", "Ainda não há ligação entre você e esta pessoa na árvore"),
            ("es", "Todavía no hay conexión entre tú y esta persona en el árbol"),
        ):
            with self.subTest(language=language):
                html = self.person_page(stranger.identifier, language)
                self.assertEqual(self.sentence(html), sentence)
                self.assertNotIn("path-step", html)
                self.assertNotIn("None", text_of(html))

    def test_a_relative_of_unknown_sex(self):
        Person.objects.filter(identifier="olga-figueira-1943").update(sex="")

        html = self.person_page("olga-figueira-1943")

        self.assertEqual(self.sentence(html), "É seu tio-avô ou sua tia-avó")

    def test_hidden_birth_details_stay_hidden(self):
        # A place and a month that nothing else on the page mentions.
        place = Place.objects.create(slug="quixeramobim", name="Quixeramobim, Brasil")
        olga = Person.objects.filter(identifier="olga-figueira-1943")
        secrets = ("23 de julho", "Quixeramobim")

        for hide in (False, True):
            with self.subTest(hide=hide):
                olga.update(birth_date="1943-07-23", birth_place=place, hide_birth_details=hide)
                html = self.person_page("olga-figueira-1943")
                self.assertEqual(self.sentence(html), "É sua tia-avó")
                for secret in secrets:
                    self.assertEqual(secret in html, not hide, secret)

    # ----- Who sees it -------------------------------------------------------

    def test_a_panel_user_with_an_account_sees_it_too(self):
        owner = get_user_model().objects.create_superuser("dona", "dona@example.com", "x")
        self.member.user = owner
        self.member.save()
        client = Client()
        client.force_login(owner)

        self.assertEqual(
            self.sentence(self.person_page("olga-figueira-1943", client=client)), "É sua tia-avó"
        )

    def test_a_visitor_with_the_family_password_sees_none_of_it(self):
        visitor = self.connect(Client())
        for identifier in (LIA, "olga-figueira-1943"):
            with self.subTest(person=identifier):
                html = self.person_page(identifier, client=visitor)
                self.assertNotIn("my-page", html)
                self.assertNotIn("relationship", html)

    def test_the_export_has_none_of_it(self):
        with tempfile.TemporaryDirectory() as folder:
            export_site(Path(folder))
            # The style sheet is the same file for everybody.
            files = [f for f in Path(folder).rglob("*") if f.suffix in (".html", ".js")]
            self.assertTrue(files)
            for file in files:
                content = file.read_text(encoding="utf-8")
                for mark in ("my-page", "relationship"):
                    self.assertNotIn(mark, content, file)

    def test_it_costs_few_queries(self):
        visitor = self.connect(Client())
        for path, extra in (("/es/", 0), ("/es/people/olga-figueira-1943/", 4)):
            with self.subTest(path=path):
                self.page(path)  # whatever is only read once
                with CaptureQueriesContext(connection) as as_visitor:
                    self.page(path, visitor)
                with CaptureQueriesContext(connection) as as_member:
                    self.page(path)
                self.assertLessEqual(len(as_member), len(as_visitor) + extra)
