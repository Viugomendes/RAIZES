"""The page of a person, with its 10 sections, and the other pages of the site."""
import re

from django.conf import settings

from family.models import ChildLink, Person, Photo, Recipe, Union
from family.textcheck import all_text_problems

from .test_demo import DemoFamilyTestCase


def section(html: str, section_id: str) -> str:
    """The HTML of one <section id="..."> of the page ("" when absent)."""
    match = re.search(rf'<section id="{section_id}".*?</section>', html, re.DOTALL)
    return match.group(0) if match else ""


def row(html: str, label: str) -> str:
    """The value of one row of the "basic data" table ("" when absent)."""
    match = re.search(rf"<dt>{re.escape(label)}</dt>\s*<dd>(.*?)</dd>", html, re.DOTALL)
    return match.group(1) if match else ""


class PersonPageTestCase(DemoFamilyTestCase):
    def page(self, identifier: str, language: str = "pt-br") -> str:
        response = self.client.get(f"/{language}/people/{identifier}/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()


class PersonHeaderTests(PersonPageTestCase):
    def test_header_shows_name_nickname_years_place_and_occupation(self):
        html = self.page("lia-carvalho-1996")
        header = re.search(r'<header class="person-header">.*?</header>', html, re.DOTALL).group(0)

        self.assertIn("<h1>Lia Figueira Carvalho</h1>", header)
        self.assertIn("Lili", header)
        self.assertIn("1996", header)
        self.assertIn("Curitiba, Brasil", header)
        self.assertIn("ilustradora", header)

    def test_person_without_photo_shows_their_initials(self):
        html = self.page("marcos-carvalho-1984")

        self.assertIn('class="avatar avatar-initials"', html)
        self.assertNotIn("<img class=\"avatar\"", html)

    def test_unknown_person_is_a_404(self):
        response = self.client.get("/pt-br/people/nobody-here-1900/")

        self.assertEqual(response.status_code, 404)

    def test_unconfirmed_person_is_marked(self):
        self.assertIn("ainda não foram confirmadas", self.page("maria-jacaranda-1"))
        self.assertNotIn("ainda não foram confirmadas", self.page("lia-carvalho-1996"))

    def test_every_person_has_a_page(self):
        for identifier in Person.objects.values_list("identifier", flat=True):
            with self.subTest(person=identifier):
                self.page(identifier)
                self.page(identifier, language="es")


class PersonPhotoTests(PersonPageTestCase):
    def test_person_with_photo_shows_a_small_copy_of_it(self):
        html = self.page("lia-carvalho-1996")

        self.assertIn('<img class="avatar" src="/media/v/320/people/lia-carvalho-1996.png.jpg"', html)
        self.assertNotIn("avatar-initials", html)

    def test_link_to_see_the_person_in_the_tree(self):
        self.assertIn('href="/pt-br/tree/?person=lia-carvalho-1996"', self.page("lia-carvalho-1996"))


class BasicDataTests(PersonPageTestCase):
    def test_birth_date_and_place(self):
        basic = section(self.page("lia-carvalho-1996"), "basic-data")

        self.assertIn("12 de maio de 1996", row(basic, "Nascimento"))
        self.assertIn("São Paulo, Brasil", row(basic, "Nascimento"))

    def test_living_person_shows_where_they_live_and_no_death(self):
        basic = section(self.page("lia-carvalho-1996"), "basic-data")

        self.assertIn("Curitiba, Brasil", row(basic, "Mora em"))
        self.assertEqual(row(basic, "Falecimento"), "")

    def test_deceased_person_shows_death_and_resting_place(self):
        basic = section(self.page("anselmo-figueira-1940"), "basic-data")

        self.assertIn("8 de janeiro de 2015", row(basic, "Falecimento"))
        self.assertIn("Ouro Preto, Brasil", row(basic, "Descansa em"))
        self.assertEqual(row(basic, "Mora em"), "")

    def test_deceased_person_without_a_date(self):
        basic = section(self.page("maria-jacaranda-1"), "basic-data")

        self.assertIn("data desconhecida", row(basic, "Falecimento"))

    def test_approximate_date(self):
        basic = section(self.page("teodoro-figueira-1885"), "basic-data")

        self.assertIn("c. 1885", row(basic, "Nascimento"))

    def test_three_parental_figures_with_links(self):
        parents = row(section(self.page("lia-carvalho-1996"), "basic-data"), "Pais")

        self.assertIn('href="/pt-br/people/helena-figueira-1970/"', parents)
        self.assertIn('href="/pt-br/people/tomas-carvalho-1968/"', parents)
        self.assertIn('href="/pt-br/people/rui-pinheiro-1965/"', parents)
        self.assertEqual(parents.count("de criação"), 1)

    def test_person_with_an_unknown_father_shows_one_parent(self):
        parents = row(section(self.page("rui-pinheiro-1965"), "basic-data"), "Pais")

        self.assertEqual(parents.count("<a "), 1)
        self.assertIn("Zélia Pinheiro", parents)

    def test_person_without_known_parents_has_no_parents_row(self):
        basic = section(self.page("davi-amoreira-1995"), "basic-data")

        self.assertEqual(row(basic, "Pais"), "")

    def test_full_half_and_step_siblings_are_listed_separately(self):
        basic = section(self.page("lia-carvalho-1996"), "basic-data")

        self.assertIn("Bento Figueira Carvalho", row(basic, "Irmãos"))
        self.assertNotIn("Nina", row(basic, "Irmãos"))
        self.assertIn("Nina Figueira Pinheiro", row(basic, "Meios-irmãos"))
        self.assertIn("Otávio Macieira Pinheiro", row(basic, "Irmãos de criação"))

    def test_child_raised_by_the_grandparents_is_not_a_sibling_of_the_mother(self):
        grandparents = Union.objects.get(child_links__child__identifier="helena-figueira-1970")
        lia = Person.objects.get(identifier="lia-carvalho-1996")
        ChildLink.objects.create(union=grandparents, child=lia, kind=ChildLink.Kind.FOSTER)

        lia_page = section(self.page("lia-carvalho-1996"), "basic-data")
        helena_page = section(self.page("helena-figueira-1970"), "basic-data")

        self.assertEqual(lia_page.count('href="/pt-br/people/helena-figueira-1970/"'), 1)  # only as a parent
        self.assertIn("Dalva", row(lia_page, "Pais"))
        self.assertEqual(row(helena_page, "Irmãos").count("<a "), 7)
        self.assertEqual(row(helena_page, "Meios-irmãos"), "")
        self.assertEqual(row(helena_page, "Irmãos de criação"), "")

    def test_eight_siblings(self):
        siblings = row(section(self.page("helena-figueira-1970"), "basic-data"), "Irmãos")

        self.assertEqual(siblings.count("<a "), 7)

    def test_three_unions_with_their_children(self):
        unions = row(section(self.page("joaquim-carvalho-1938"), "basic-data"), "Uniões")

        self.assertEqual(unions.count('<li class="union"'), 3)
        self.assertIn("Amélia Castanheira", unions)
        self.assertIn("Lúcia Laranjeira", unions)
        self.assertIn("Sônia Cerejeira", unions)
        self.assertIn("Gabriel Cerejeira Carvalho", unions)
        self.assertIn("1982–1995", unions)
        self.assertIn("desde 1998", unions)

    def test_union_ends_with_the_death_of_a_partner_without_being_marked_as_ended(self):
        unions = row(section(self.page("joaquim-carvalho-1938"), "basic-data"), "Uniões")
        with_amelia = unions.split('<li class="union"')[1]

        self.assertIn("1962–1979", with_amelia)
        self.assertNotIn("desde", with_amelia)
        self.assertNotIn("terminou", with_amelia)

    def test_union_with_a_partner_who_died_on_an_unknown_date(self):
        unions = row(section(self.page("teodoro-figueira-1885"), "basic-data"), "Uniões")

        self.assertNotIn("desde", unions)

    def test_ended_union_is_marked_and_current_union_is_not(self):
        unions = row(section(self.page("helena-figueira-1970"), "basic-data"), "Uniões")
        first, second = unions.split('<li class="union"')[1:]

        self.assertIn("Tomás", first)
        self.assertIn("terminou", first)
        self.assertIn("Rui", second)
        self.assertNotIn("terminou", second)

    def test_dating_relationship(self):
        unions = row(section(self.page("lia-carvalho-1996"), "basic-data"), "Uniões")

        self.assertIn("Namoro", unions)
        self.assertIn("Davi Amoreira", unions)

    def test_union_with_an_unknown_partner_lists_the_children(self):
        unions = row(section(self.page("zelia-pinheiro-1942"), "basic-data"), "Uniões")

        self.assertIn("desconhecido", unions)
        self.assertIn("Rui Pinheiro", unions)

    def test_union_with_an_unknown_partner_shows_no_period(self):
        # "until 1941" would be only the death of this person.
        person = Person.objects.get(identifier="baltazar-carvalho-1880")
        unions = row(section(self.page(person.identifier), "basic-data"), "Uniões")

        self.assertIn("desconhecido", unions)
        self.assertNotIn("union-period", unions)

    def test_union_with_an_unknown_partner_shows_what_the_family_wrote(self):
        union = Union.objects.get(partner1__identifier="baltazar-carvalho-1880")
        for fields, shown in (
            ({"start_date": "1905", "ended": True}, ["1905–?", "terminou"]),
            ({"start_date": "1905", "ended": False}, ["1905–1941"]),
            ({"start_date": "", "ended": True}, ["terminou"]),
        ):
            with self.subTest(**fields):
                Union.objects.filter(pk=union.pk).update(story="Uma história.", **fields)
                html = self.page("baltazar-carvalho-1880")
                period = re.search(r'<span class="union-period">(.*?)</span>', html).group(1)
                for text in shown:
                    self.assertIn(text, period)
                    if text[0].isdigit():
                        self.assertIn(f'<span class="years">{text}</span></h3>', html)

    def test_adopted_child_is_marked_on_both_pages(self):
        marta = row(section(self.page("marta-figueira-1966"), "basic-data"), "Uniões")
        jonas = row(section(self.page("jonas-nogueira-2001"), "basic-data"), "Pais")

        self.assertEqual(marta.count("por adoção"), 1)
        self.assertEqual(jonas.count("por adoção"), 2)

    def test_foster_children_are_listed_with_the_union_that_raised_them(self):
        unions = row(section(self.page("rui-pinheiro-1965"), "basic-data"), "Uniões")

        self.assertIn("Lia Figueira Carvalho", unions)
        self.assertEqual(unions.count("de criação"), 2)

    def test_grandchildren(self):
        basic = section(self.page("joaquim-carvalho-1938"), "basic-data")

        self.assertEqual(row(basic, "Netos").count("<a "), 4)
        self.assertEqual(row(section(self.page("lia-carvalho-1996"), "basic-data"), "Netos"), "")

    def test_source_and_tags(self):
        basic = section(self.page("lia-carvalho-1996"), "basic-data")

        self.assertIn("ela mesma", row(basic, "Fonte"))
        self.assertIn("artista", row(basic, "Etiquetas"))


class TextSectionsTests(PersonPageTestCase):
    def test_section_with_text_appears_with_its_title(self):
        html = self.page("lia-carvalho-1996")

        self.assertIn("<h2>Gostos e manias</h2>", section(html, "tastes"))
        self.assertIn("<h2>Infância e juventude</h2>", section(html, "childhood"))
        self.assertIn("<h2>Legado</h2>", section(html, "legacy"))

    def test_empty_section_does_not_appear(self):
        html = self.page("lia-carvalho-1996")

        for empty in ("work", "origins", "memories", "remembrance"):
            with self.subTest(section=empty):
                self.assertEqual(section(html, empty), "")

    def test_person_with_only_basic_data_has_a_single_section(self):
        html = self.page("maria-jacaranda-1")

        self.assertEqual(html.count("<section id="), 1)
        self.assertNotEqual(section(html, "basic-data"), "")

    def test_sections_always_appear_in_the_same_order(self):
        html = self.page("helena-figueira-1970")

        found = re.findall(r'<section id="([\w-]+)"', html)

        self.assertEqual(found, ["basic-data", "childhood", "work", "love", "memories", "gallery"])

    def test_links_in_the_text_lead_to_the_other_person(self):
        childhood = section(self.page("lia-carvalho-1996"), "childhood")

        self.assertIn(
            '<a class="person-link" href="/pt-br/people/bento-carvalho-1993/">meu irmão Bento</a>',
            childhood,
        )
        self.assertIn("Helena Oliveira Figueira</a>", childhood)

    def test_story_of_the_couple_appears_on_both_pages(self):
        for identifier in ("helena-figueira-1970", "tomas-carvalho-1968"):
            with self.subTest(person=identifier):
                self.assertIn("festa junina", section(self.page(identifier), "love"))

    def test_love_section_has_one_block_per_union_with_a_story(self):
        love = section(self.page("joaquim-carvalho-1938"), "love")

        self.assertEqual(love.count('class="union-story"'), 2)
        self.assertIn("Casei três vezes", love)

    def test_section_for_those_who_died_is_remembered_by_others(self):
        html = self.page("anselmo-figueira-1940")

        self.assertIn("<h2>Na memória dos outros</h2>", section(html, "remembrance"))
        self.assertIn("assobiava", section(html, "remembrance"))

    def test_content_is_not_translated_but_the_interface_is(self):
        html = self.page("lia-carvalho-1996", language="es")

        self.assertIn("<h2>Gustos y manías</h2>", html)
        self.assertIn("Hermanos", html)
        self.assertIn("meu irmão Bento", html)
        self.assertIn('href="/es/people/bento-carvalho-1993/"', html)


class GallerySectionTests(PersonPageTestCase):
    def test_interview_is_embedded_without_cookies(self):
        gallery = section(self.page("helena-figueira-1970"), "gallery")

        self.assertIn('src="https://www.youtube-nocookie.com/embed/aqz-KE-bpKQ"', gallery)
        self.assertIn('href="https://www.youtube.com/watch?v=aqz-KE-bpKQ"', gallery)

    def test_minutes_in_the_text_link_to_the_interview(self):
        childhood = section(self.page("helena-figueira-1970"), "childhood")

        self.assertIn('data-seconds="42"', childhood)
        self.assertIn('data-seconds="195"', childhood)

    def test_places_where_the_person_lived(self):
        gallery = section(self.page("helena-figueira-1970"), "gallery")

        for place in ("Ouro Preto, Brasil", "São Paulo, Brasil", "Curitiba, Brasil"):
            with self.subTest(place=place):
                self.assertIn(place, gallery)

    def test_person_without_interview_or_places_has_no_gallery_section(self):
        self.assertEqual(section(self.page("maria-jacaranda-1"), "gallery"), "")

    def test_page_without_interview_loads_nothing_from_youtube(self):
        self.assertNotIn("youtube", self.page("lia-carvalho-1996"))


class GalleryContentsTests(PersonPageTestCase):
    def test_photos_where_the_person_appears_with_small_and_large_copies(self):
        gallery = section(self.page("lia-carvalho-1996"), "gallery")
        photos = Photo.objects.filter(people__identifier="lia-carvalho-1996")

        self.assertEqual(gallery.count('class="photo-link"'), photos.count())
        for photo in photos:
            with self.subTest(photo=photo.caption):
                self.assertIn(f'href="/media/v/1600/{photo.image.name}.jpg"', gallery)
                self.assertIn(f'src="/media/v/480/{photo.image.name}.jpg"', gallery)
        self.assertNotIn(f'src="/media/{photos[0].image.name}"', gallery)

    def test_other_people_in_the_photo_are_linked(self):
        gallery = section(self.page("lia-carvalho-1996"), "gallery")

        self.assertIn('href="/pt-br/people/theo-carvalho-2021/">Theo</a>', gallery)

    def test_no_comma_is_left_after_the_last_name(self):
        # Whoever is first, last or alone in the photo, the page of each one is clean.
        photo = Photo.objects.get(caption="Casamento de Anselmo e Dalva")
        for person in photo.people.all():
            with self.subTest(page=person.identifier):
                gallery = section(self.page(person.identifier), "gallery")
                tagged = re.findall(r'<span class="tagged">(.*?)</span>', gallery, re.DOTALL)
                self.assertTrue(tagged)
                for names in tagged:
                    self.assertNotRegex(names, r",\s*($|<a href=\"/pt-br/photos/who/)")

    def test_photo_with_only_this_person_has_no_list_of_names(self):
        photo = Photo.objects.filter(has_unidentified_people=False, people__identifier="lia-carvalho-1996").first()
        photo.people.set([Person.objects.get(identifier="olga-figueira-1943")])
        gallery = section(self.page("olga-figueira-1943"), "gallery")

        self.assertIn(photo.caption, gallery)
        self.assertEqual(gallery.count('class="tagged"'), gallery.count('class="photo-link"') - 1)

    def test_names_and_dates_under_the_photos_are_14_pixels_or_more(self):
        css = (settings.BASE_DIR / "static" / "css" / "site.css").read_text(encoding="utf-8")
        rule = re.search(r"\.photo-grid \.years,\s*\.tagged \{[^}]*font-size: ([\d.]+)rem", css)

        self.assertIsNotNone(rule)
        self.assertGreaterEqual(float(rule.group(1)) * 16, 14)

    def test_photo_with_someone_unidentified_links_to_who_is_this(self):
        gallery = section(self.page("helena-figueira-1970"), "gallery")

        self.assertIn('href="/pt-br/photos/who/"', gallery)

    def test_recording_is_played_inside_the_page(self):
        gallery = section(self.page("dalva-oliveira-1944"), "gallery")

        self.assertIn('<audio controls preload="none" src="/media/clips/segredo-do-bolo', gallery)

    def test_recipes_of_the_person(self):
        gallery = section(self.page("dalva-oliveira-1944"), "gallery")

        self.assertIn('href="/pt-br/recipes/bolo-de-fuba-da-dalva/"', gallery)

    def test_personal_map_with_every_place_of_the_life(self):
        html = self.page("anselmo-figueira-1940")
        places = re.search(r'<script id="personal-places" type="application/json">(.*?)</script>', html).group(1)

        self.assertIn("Ouro Preto, Brasil", places)
        self.assertIn('id="personal-map"', html)
        self.assertIn("leaflet.js", html)

    def test_person_without_places_loads_no_map(self):
        self.assertNotIn("leaflet", self.page("maria-jacaranda-1"))


class OtherPagesTests(PersonPageTestCase):
    def test_recipe_page(self):
        response = self.client.get("/pt-br/recipes/bolo-de-fuba-da-dalva/")

        self.assertContains(response, "<h1>Bolo de fubá da vó Dalva</h1>")
        self.assertContains(response, 'href="/pt-br/people/dalva-oliveira-1944/"')
        self.assertContains(response, "<strong>Ingredientes:</strong>")

    def test_every_recipe_has_a_page(self):
        for slug in Recipe.objects.values_list("slug", flat=True):
            with self.subTest(recipe=slug):
                self.assertEqual(self.client.get(f"/es/recipes/{slug}/").status_code, 200)

    def test_who_is_this_lists_only_photos_with_someone_unidentified(self):
        html = self.client.get("/pt-br/photos/who/").content.decode()

        for photo in Photo.objects.all():
            with self.subTest(photo=photo.caption):
                self.assertEqual(f"/media/v/480/{photo.image.name}.jpg" in html, photo.has_unidentified_people)

    def test_who_is_this_with_everybody_identified_asks_nothing(self):
        Photo.objects.update(has_unidentified_people=False)

        html = self.client.get("/pt-br/photos/who/").content.decode()

        self.assertIn("já foi identificado", html)
        self.assertNotIn("ninguém identificou", html)

    def test_photos_are_never_wider_than_the_page_with_large_letters(self):
        css = (settings.BASE_DIR / "static" / "css" / "site.css").read_text(encoding="utf-8")

        self.assertRegex(css, r"\.photo-grid \{[^}]*minmax\(min\(11rem, 100%\), 1fr\)")

    def test_place_link_in_a_text_opens_the_map(self):
        html = self.page("lia-carvalho-1996")

        self.assertIn('<a class="place-link" href="/pt-br/tree/map/#place-ouro-preto">', html)

    def test_recipe_link_in_a_text_opens_the_recipe(self):
        html = self.page("lia-carvalho-1996")

        self.assertIn('<a class="recipe-link" href="/pt-br/recipes/bolo-de-fuba-da-dalva/">', html)

    def test_news_search_and_map_pages_load_their_scripts_and_texts(self):
        for path, script, strings in (
            ("/pt-br/", "js/mural.js", "mural-strings"),
            ("/pt-br/search/", "js/search.js", "search-strings"),
            ("/pt-br/tree/map/", "js/map.js", "map-strings"),
        ):
            with self.subTest(page=path):
                response = self.client.get(path)
                self.assertContains(response, script)
                self.assertContains(response, f'id="{strings}"')
                self.assertContains(response, 'src="/data/family.js"')

    def test_map_notice_is_outside_the_filters_that_can_be_hidden(self):
        html = self.client.get("/pt-br/tree/map/").content.decode()
        form = re.search(r'<form class="filters map-filters".*?</form>', html, re.DOTALL).group(0)

        self.assertNotIn("map-count", form)
        self.assertIn('id="map-count"', html)

    def test_zoom_buttons_of_both_maps_are_translated(self):
        for path in ("/pt-br/tree/map/", "/pt-br/people/anselmo-figueira-1940/"):
            with self.subTest(page=path):
                map_tag = re.search(r'<div id="(?:family|personal)-map"[^>]*>', self.client.get(path).content.decode()).group(0)
                self.assertRegex(map_tag, r'data-zoom-in="Aproximar" data-zoom-out="Afastar"')

    def test_enlarged_photo_window_and_its_close_button_have_names(self):
        paths = ("/pt-br/", "/pt-br/photos/who/", "/pt-br/people/lia-carvalho-1996/", "/pt-br/recipes/bolo-de-fuba-da-dalva/")
        for path in paths:
            with self.subTest(page=path):
                html = self.client.get(path).content.decode()
                self.assertIn("js/gallery.js", html)
                dialog = re.search(r'<dialog class="lightbox" id="lightbox" aria-label="[^"]+">.*?</dialog>', html, re.DOTALL)
                self.assertIsNotNone(dialog)
                self.assertRegex(dialog.group(0), r'<button class="lightbox-close"[^>]* aria-label="Fechar"')

    def test_navigation_has_news_tree_and_search(self):
        html = self.client.get("/pt-br/").content.decode()
        nav = re.search(r'<nav class="site-nav".*?</nav>', html, re.DOTALL).group(0)

        self.assertEqual(re.findall(r'<span class="nav-label">([^<]+)</span>', nav), ["Novidades", "Árvore", "Busca"])

    def test_one_language_flag_named_by_the_language_it_opens(self):
        html = self.client.get("/pt-br/").content.decode()
        flags = re.findall(r'<a class="flag[^"]*"[^>]*aria-label="([^"]+)"', html)

        self.assertEqual(flags, ["Cambiar idioma a Español"])

class DemoTextsTests(DemoFamilyTestCase):
    def test_invented_family_has_no_broken_links(self):
        self.assertEqual(all_text_problems(), [])

    def test_broken_link_is_reported_with_the_person_and_the_section(self):
        lia = Person.objects.get(identifier="lia-carvalho-1996")
        lia.work = "Trabalhei com [[ninguem-silva-1900]]."
        lia.save()

        problems = all_text_problems()

        self.assertEqual(len(problems), 1)
        self.assertIn("Lia Figueira Carvalho", problems[0])
        self.assertIn("Trabalho e vida adulta", problems[0])
        self.assertIn("[[ninguem-silva-1900]]", problems[0])
