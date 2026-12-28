"""The scripts that run in the browser, tested with Node.

They are skipped when Node is not installed.
"""
import datetime
import json
import shutil
import subprocess
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase
from django.utils import translation

from family.graph import load_family_graph
from family.kinship import CENTER
from family.site_data import build_site_data
from family.strings import mural_strings

from .base import DemoFamilyTestCase
from .test_kinship import family, raised_by_grandparents, union

NODE = shutil.which("node")
RUNNER = Path(__file__).parent / "js" / "run.js"


def day(text: str) -> dict:
    value = datetime.date.fromisoformat(text)
    return {"y": value.year, "m": value.month, "d": value.day}


@skipUnless(NODE, "Node is not installed")
class JavaScriptTestCase(DemoFamilyTestCase):
    def setUp(self):
        self.data = build_site_data(today=datetime.date(2026, 11, 17))

    def run_js(self, task: str, **arguments):
        # A test can send its own small family with data=...
        request = json.dumps({"task": task, "data": self.data, **arguments})
        completed = subprocess.run(
            [NODE, str(RUNNER)], input=request, capture_output=True, text=True, encoding="utf-8", check=False
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return json.loads(completed.stdout)


@skipUnless(NODE, "Node is not installed")
class NodeTestFiles(SimpleTestCase):
    """The tests written for Node itself."""

    def test_password_function_tests_pass(self):
        # The Cloudflare function that asks for the family password.
        self.assert_node_tests_pass("middleware.test.mjs")

    def test_tree_page_tests_pass(self):
        # What the tree shows when it opens, moves or changes size.
        self.assert_node_tests_pass("tree.test.mjs")

    def test_invitation_button_tests_pass(self):
        # A second tap must not cancel the answer of the first.
        self.assert_node_tests_pass("one-tap.test.mjs")

    def test_copy_message_button_tests_pass(self):
        # The message of an invitation, with and without a clipboard.
        self.assert_node_tests_pass("panel.test.mjs")

    def test_map_page_tests_pass(self):
        # The places of the map, also as a list, and the names of its buttons.
        self.assert_node_tests_pass("map.test.mjs")

    def test_strip_search_and_photo_tests_pass(self):
        # Sliding and stopping the strip, folding the filters, opening a photo.
        self.assert_node_tests_pass("pages.test.mjs")

    def assert_node_tests_pass(self, name):
        tests = Path(__file__).parent / "js" / name
        completed = subprocess.run(
            [NODE, "--test", str(tests)], capture_output=True, text=True, encoding="utf-8", check=False
        )

        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("fail 0", completed.stdout)


class KinshipInTheBrowserTests(JavaScriptTestCase):
    def assert_same_as_python(self, graph, **arguments):
        browser = self.run_js("kinship", **arguments)

        for person in graph.people:
            with self.subTest(central=person):
                result = browser[person]
                self.assertEqual(result["distance"], graph.distances(person))
                self.assertEqual(result["generation"], graph.generations(person))
                self.assertEqual(result["side"], graph.sides(person))
                self.assertEqual(result["figures"], graph.parental_figures(person))

    def test_same_results_as_python_for_every_central_person(self):
        self.assert_same_as_python(load_family_graph())

    def test_same_results_as_python_for_children_raised_by_their_grandparents(self):
        graphs = {
            "foster": raised_by_grandparents("foster"),
            "adoptive": raised_by_grandparents("adoptive"),
            "great-grandparents": family(
                union("ggf ggm", "gm", foster="me"), union("gm", "mother"), union("mother", "me")
            ),
            "new wife": family(
                union("gf gm", "mother"), union("mother", "me"), union("gf new_wife", "late", foster="me")
            ),
            "no biological parent": family(union("gf gm", "uncle", adoptive="me")),
            "no link can be counted": family(
                union("a", "d"), union("b", "c"), union("a c", foster="me"), union("b d", adoptive="me")
            ),
        }
        for name, graph in graphs.items():
            data = {
                "people": [{"id": person} for person in graph.people],
                "unions": [
                    {"id": record.id, "partners": record.partners, "children": record.children}
                    for record in graph.unions
                ],
            }
            with self.subTest(family=name):
                self.assert_same_as_python(graph, data=data)

    def test_center_has_the_same_name(self):
        browser = self.run_js("kinship")

        self.assertEqual(browser["lia-carvalho-1996"]["side"]["bento-carvalho-1993"], CENTER)


class MuralTests(JavaScriptTestCase):
    def mural(self, *dates):
        return self.run_js("mural", days=[day(text) for text in dates])

    def test_photo_taken_on_this_day_in_another_year(self):
        (result,) = self.mural("2026-11-18")
        photo = next(p for p in self.data["photos"] if p["caption"] == "Casamento de Anselmo e Dalva")

        self.assertIn({"kind": "photo", "photo": photo["id"], "years": 65}, result["onThisDay"])

    def test_birthdays_of_the_week_only_for_the_living(self):
        (result,) = self.mural("2026-05-10")
        week = {(entry["person"], entry["years"]) for entry in result["week"]}

        self.assertIn(("lia-carvalho-1996", 30), week)  # 12 May
        self.assertTrue(all(not self.person(person)["deceased"] for person, _years in week))

    def test_the_week_goes_on_into_the_new_year_with_the_new_age(self):
        theo = self.person("theo-carvalho-2021")
        theo["birth"] = [2021, 1, 2]

        december, before = self.mural("2026-12-28", "2026-12-26")

        self.assertEqual(
            [entry for entry in december["week"] if entry["person"] == theo["id"]],
            [{"person": theo["id"], "day": {"y": 2027, "m": 1, "d": 2}, "years": 6, "isToday": False}],
        )
        self.assertNotIn(theo["id"], [entry["person"] for entry in before["week"]])

    def test_today_is_marked_in_the_week(self):
        (result,) = self.mural("2026-05-12")
        lia = next(entry for entry in result["week"] if entry["person"] == "lia-carvalho-1996")

        self.assertTrue(lia["isToday"])

    def test_week_ends_after_seven_days(self):
        early, late = self.mural("2026-05-06", "2026-05-05")

        self.assertIn("lia-carvalho-1996", [entry["person"] for entry in early["week"]])
        self.assertNotIn("lia-carvalho-1996", [entry["person"] for entry in late["week"]])

    def test_birth_of_someone_who_died_is_on_this_day(self):
        (result,) = self.mural("2026-06-20")  # Anselmo, born 20 June 1940

        self.assertIn({"kind": "birth", "person": "anselmo-figueira-1940", "years": 86}, result["onThisDay"])
        self.assertNotIn("anselmo-figueira-1940", [entry["person"] for entry in result["week"]])

    def test_deaths_are_remembered_apart(self):
        (result,) = self.mural("2027-01-08")  # Anselmo died on 8 January 2015

        self.assertEqual(result["inMemory"], [{"kind": "death", "person": "anselmo-figueira-1940", "years": 12}])

    def test_wedding_anniversary(self):
        (result,) = self.mural("2029-10-05")  # Bento and Íris, 5 October 2019

        self.assertIn(
            {"kind": "marriage", "people": ["bento-carvalho-1993", "iris-salgueiro-1994"], "years": 10},
            result["onThisDay"],
        )

    def test_born_on_29_february_celebrates_on_the_28th_in_other_years(self):
        leap, other = self.mural("2028-02-29", "2027-02-28")

        self.assertIn(("gabriel-carvalho-2000", 28), [(e["person"], e["years"]) for e in leap["week"] if e["isToday"]])
        self.assertIn(("gabriel-carvalho-2000", 27), [(e["person"], e["years"]) for e in other["week"] if e["isToday"]])

    def test_dates_with_only_the_year_or_approximate_never_appear(self):
        results = self.mural(*[f"2026-{month:02d}-15" for month in range(1, 13)])
        mentioned = {
            entry.get("person")
            for result in results
            for entry in result["week"] + result["onThisDay"] + result["inMemory"]
        }

        self.assertNotIn("teodoro-figueira-1885", mentioned)  # c. 1885
        self.assertNotIn("olga-figueira-1943", mentioned)  # 1943

    def test_day_without_events_shows_a_memory_that_changes_with_the_date(self):
        quiet_days = [f"2026-03-{d:02d}" for d in range(1, 29)]
        results = self.mural(*quiet_days)
        memories = [json.dumps(r["memoryOfTheDay"]) for r in results if not r["onThisDay"]]

        self.assertTrue(memories)
        self.assertTrue(all(memory != "null" for memory in memories))
        self.assertGreater(len(set(memories)), 3)

    def test_new_on_the_site_lists_recent_items_newest_first(self):
        self.data["news"] = [
            {"type": "recipe", "key": "bolo-de-fuba-da-dalva", "date": "2026-11-01"},
            {"type": "person", "key": "theo-carvalho-2021", "date": "2026-09-01"},
            {"type": "person", "key": "lia-carvalho-1996", "date": "2026-11-16"},
        ]

        (result,) = self.mural("2026-11-17")

        self.assertEqual([item["key"] for item in result["news"]], ["lia-carvalho-1996", "bolo-de-fuba-da-dalva"])

    def person(self, identifier):
        return next(p for p in self.data["people"] if p["id"] == identifier)


class MuralPageTests(JavaScriptTestCase):
    """The news board as the visitor sees it, in both languages."""

    def pages(self, dates: list[str], lang: str, **arguments) -> list[str]:
        with translation.override(lang):
            strings = mural_strings()
        days = [day(date) for date in dates]
        pages = self.run_js("mural-page", days=days, lang=lang, strings=strings, **{"root": "/", **arguments})
        for html in pages:
            for leftover in ("%(", "undefined", "null", "NaN", "[object"):
                self.assertNotIn(leftover, html)
        return pages

    def page(self, date: str, lang: str, **arguments) -> str:
        return self.pages([date], lang, **arguments)[0]

    def assert_shows(self, html: str, *texts: str):
        for text in texts:
            self.assertIn(text, html)

    def test_birthday_today(self):
        for lang, week, today, turns in (
            ("pt-br", "Aniversários da semana", "Hoje", "faz 30 anos"),
            ("es", "Cumpleaños de la semana", "Hoy", "cumple 30 años"),
        ):
            with self.subTest(lang=lang):
                self.assert_shows(
                    self.page("2026-05-12", lang), week, today, turns, "birthday is-today",
                    f'<a href="/{lang}/people/lia-carvalho-1996/">Lia</a>',
                )

    def test_on_this_day_and_in_memory(self):
        for lang in ("pt-br", "es"):
            with self.subTest(lang=lang):
                wedding = self.page("2026-11-18", lang)
                self.assert_shows(wedding, 'class="mural-photo"', "Casamento de Anselmo e Dalva", "65")
                self.assert_shows(
                    self.page("2027-01-08", lang), 'class="mural-memory"', "12",
                    f'<a href="/{lang}/people/anselmo-figueira-1940/">Anselmo Figueira</a>',
                )

    def test_spanish_says_e_before_a_name_that_starts_with_the_sound_i(self):
        # Bento and Íris, married on 5 October 2019.
        iris = next(p for p in self.data["people"] if p["id"] == "iris-salgueiro-1994")
        for name, word in (
            ("Íris", "e"), ("Hilda", "e"), ("Ignacio", "e"), ("Yvonne", "e"),
            ("Hielo", "y"), ("Iago", "y"), ("Yolanda", "y"), ("Rita", "y"),
        ):
            iris["name"] = name
            with self.subTest(name=name):
                self.assertRegex(self.page("2029-10-05", "es"), f"</a> {word} <a [^>]*>{name}</a>")
        self.assertRegex(self.page("2029-10-05", "pt-br"), "</a> e <a [^>]*>Rita</a>")

    def test_a_quiet_day_shows_a_photo_a_quote_or_a_recipe(self):
        for lang in ("pt-br", "es"):
            month = "".join(self.pages([f"2026-03-{number:02d}" for number in range(1, 29)], lang))
            with self.subTest(lang=lang):
                self.assert_shows(month, "mural-photo", "mural-quote", "mural-recipe")

    def test_new_on_the_site_links_to_each_kind_of_item(self):
        photo = self.data["photos"][0]
        self.data["news"] = [
            {"type": "person", "key": "theo-carvalho-2021", "date": "2026-11-16"},
            {"type": "photo", "key": str(photo["id"]), "date": "2026-11-16"},
            {"type": "recipe", "key": "bolo-de-fuba-da-dalva", "date": "2026-11-16"},
        ]
        for lang in ("pt-br", "es"):
            with self.subTest(lang=lang):
                self.assert_shows(
                    self.page("2026-11-17", lang), 'class="mural-news"', photo["large"],
                    f'href="/{lang}/people/theo-carvalho-2021/"', f'href="/{lang}/recipes/bolo-de-fuba-da-dalva/"',
                )

    def test_the_exported_site_uses_relative_addresses(self):
        html = self.page("2026-05-12", "es", root="../index.html")

        self.assertIn('href="../es/people/lia-carvalho-1996/index.html"', html)

    def test_names_are_never_read_as_html(self):
        self.data["people"][0]["given"] = "<b>Lia</b>"
        self.data["people"][0].update(birth=[1990, 5, 12], birthApprox=False, deceased=False)

        html = self.page("2026-05-12", "pt-br")

        self.assertIn("&lt;b&gt;Lia&lt;/b&gt;", html)
        self.assertNotIn("<b>", html)

    def test_an_empty_family_shows_only_a_notice(self):
        empty = {
            "people": [], "unions": [], "photos": [], "recipes": [], "phrases": [], "news": [], "newsDays": 30
        }
        for lang, notice in (("pt-br", "Ainda não há nada"), ("es", "Todavía no hay nada")):
            with self.subTest(lang=lang):
                html = self.page("2026-05-12", lang, data=empty)
                self.assert_shows(html, 'class="notice"', notice)
                self.assertNotIn("<section", html)


class SearchTests(JavaScriptTestCase):
    def search(self, **criteria):
        (result,) = self.run_js("search", criteria=[criteria])
        return result

    def test_no_filter_lists_everybody_alphabetically_ignoring_accents(self):
        result = self.search()

        self.assertEqual(len(result), len(self.data["people"]))
        self.assertLess(result.index("alice-loureiro-2016"), result.index("alvaro-figueira-1962"))
        self.assertLess(result.index("alvaro-figueira-1962"), result.index("amelia-castanheira-1941"))

    def test_name_ignores_accents_and_capitals(self):
        self.assertEqual(self.search(text="CECILIA"), ["cecilia-figueira-1964"])
        self.assertEqual(self.search(text="sônia"), ["sonia-cerejeira-1966"])

    def test_nickname_and_several_words(self):
        self.assertEqual(self.search(text="quinzinho"), ["joaquim-carvalho-1938"])
        self.assertEqual(self.search(text="lia carvalho"), ["lia-carvalho-1996"])

    def test_birth_year_range(self):
        result = self.search(**{"from": "1938", "to": "1941"})

        self.assertEqual(
            sorted(result),
            ["amelia-castanheira-1941", "anselmo-figueira-1940", "joaquim-carvalho-1938"],
        )

    def test_single_birth_year(self):
        self.assertEqual(self.search(**{"from": "2021", "to": "2021"}), ["theo-carvalho-2021"])

    def test_birth_place_and_places_lived(self):
        self.assertIn("rui-pinheiro-1965", self.search(born="recife"))
        self.assertNotIn("rui-pinheiro-1965", self.search(born="curitiba"))
        self.assertIn("ines-figueira-1972", self.search(lived="valencia"))

    def test_place_filters_compare_whole_places(self):
        self.assertEqual(self.search(born="sao"), [])
        self.assertEqual(self.search(lived="santo"), [])

    def test_distance_and_generation(self):
        near = self.search(distance="1")
        grandparents = self.search(generation="-2")

        self.assertEqual(
            sorted(near),
            ["davi-amoreira-1995", "helena-figueira-1970", "lia-carvalho-1996", "rui-pinheiro-1965", "tomas-carvalho-1968"],
        )
        self.assertIn("anselmo-figueira-1940", grandparents)
        self.assertIn("gabriel-carvalho-2000", self.search(generation="-1"))

    def test_living_or_deceased(self):
        deceased = self.search(status="deceased")

        self.assertIn("maria-jacaranda-1", deceased)
        self.assertNotIn("lia-carvalho-1996", deceased)
        self.assertNotIn("maria-jacaranda-1", self.search(status="living"))

    def test_occupation_and_tag(self):
        self.assertEqual(self.search(occupation="ferreiro"), ["horacio-figueira-1912", "teodoro-figueira-1885"])
        self.assertIn("ines-figueira-1972", self.search(tag="emigrante"))

    def test_has_photos_interview_or_recipe(self):
        self.assertIn("lia-carvalho-1996", self.search(photos=True))
        self.assertNotIn("davi-amoreira-1995", self.search(photos=True))
        self.assertEqual(self.search(interview=True), ["helena-figueira-1970"])
        self.assertEqual(
            sorted(self.search(recipe=True)),
            ["cecilia-figueira-1964", "dalva-oliveira-1944", "olga-figueira-1943"],
        )

    def test_recipes_are_found_by_title(self):
        (result, empty) = self.run_js("recipes", texts=["bolo FUBA", ""])

        self.assertEqual(result, ["bolo-de-fuba-da-dalva"])
        self.assertEqual(empty, [])


class QuickSearchTests(JavaScriptTestCase):
    """The search in place of the header (static/js/header.js)."""

    def quick(self, *texts, search_href="/pt-br/search/"):
        return self.run_js("quick-search", texts=list(texts), searchHref=search_href)

    def test_names_match_like_the_search_page(self):
        (lia, accents) = self.quick("LIA carvalho", "sônia")

        self.assertEqual(lia["people"], ["lia-carvalho-1996"])
        self.assertEqual(lia["total"], 1)
        self.assertEqual(accents["people"], ["sonia-cerejeira-1966"])

    def test_names_that_start_with_the_text_come_first(self):
        (lia,) = self.quick("lia")

        self.assertEqual(lia["people"][0], "lia-carvalho-1996")
        self.assertIn("amelia-castanheira-1941", lia["people"][1:])

    def test_at_most_eight_people_but_the_count_of_all(self):
        (many,) = self.quick("a")

        self.assertEqual(len(many["people"]), 8)
        self.assertGreater(many["total"], 8)

    def test_nothing_typed_shows_nobody(self):
        (empty,) = self.quick("   ")

        self.assertEqual((empty["people"], empty["total"]), ([], 0))

    def test_nickname_in_quotes_or_else_the_years(self):
        (joaquim, lia) = self.quick("quinzinho", "lia carvalho")
        person = next(p for p in self.data["people"] if p["id"] == "lia-carvalho-1996")

        self.assertEqual(joaquim["details"], ["“Quinzinho”"])
        self.assertEqual(lia["details"], [f"“{person['nickname']}”" if person["nickname"] else person["years"]])

    def test_see_all_opens_the_search_page_with_the_text(self):
        (typed,) = self.quick(" lia & bento ")
        (exported,) = self.quick("lia", search_href="../search/index.html?x=1#top")

        self.assertEqual(typed["seeAll"], "/pt-br/search/?text=lia%20%26%20bento")
        self.assertEqual(exported["seeAll"], "../search/index.html?text=lia")


class ScriptLoaderTests(JavaScriptTestCase):
    """The scripts of the search in place: each fetched once, a failure tried again."""

    def test_reopening_during_a_load_fetches_nothing_twice_and_a_retry_only_the_failed_one(self):
        result = self.run_js("script-loader")

        self.assertEqual(result["afterFirst"], ["data", "common", "search"])
        self.assertEqual(result["added"], ["data", "common", "search", "data"])
        self.assertEqual(
            result["log"],
            [["first", False], ["reopened while loading", False], ["retry", True]],
        )


class SearchPageAddressTests(JavaScriptTestCase):
    def test_text_of_the_address_fills_the_field_only_when_given(self):
        result = self.run_js("initial-text", searches=["?text=lia%20carvalho", "?q=bento", "", "?other=1", "?text="])

        # None: the field keeps what the browser restored after "Back".
        self.assertEqual(result, ["lia carvalho", "bento", None, None, ""])

    def test_search_works_without_kinship(self):
        result = self.run_js("search-without-kinship", criteria={"text": "lia carvalho"})

        self.assertEqual(result, {"found": ["lia-carvalho-1996"], "kinship": False})


class FoldedFiltersTests(JavaScriptTestCase):
    def test_counts_the_filters_in_use_without_the_name(self):
        result = self.run_js(
            "active-filters",
            criteria=[
                {"text": "lia", "from": "", "generation": "", "photos": False},
                {"text": "", "from": "1940", "to": "1950", "generation": "0", "photos": True},
            ],
        )

        self.assertEqual(result, [0, 4])

    def test_only_the_name_is_outside_the_fold(self):
        html = self.client.get("/pt-br/search/").content.decode()
        before, inside = html.split('<details class="more-filters"')
        inside = inside.split("</details>")[0]

        self.assertIn('name="text"', before)
        for name in ("from", "to", "born", "lived", "distance", "generation", "status", "occupation", "tag", "photos"):
            self.assertIn(f'name="{name}"', inside)
        self.assertRegex(inside, r'<summary>.*id="active-filters"')


class ThemeTests(JavaScriptTestCase):
    def test_same_cycle_as_the_panel(self):
        steps = [["auto", False], ["dark", False], ["light", False], ["auto", True], ["light", True], ["dark", True], ["nonsense", False]]

        self.assertEqual(self.run_js("theme", steps=steps), ["dark", "light", "auto", "light", "dark", "auto", "auto"])


class TreeViewTests(JavaScriptTestCase):
    """The view of the tree: where it opens and how far it zooms (static/js/treeview.js)."""

    PHONE = {"width": 318, "height": 440}
    COMPUTER = {"width": 1238, "height": 560}
    DEMO = {"x": -1236, "y": -40, "width": 1973, "height": 1374}
    HUGE = {"x": -16580, "y": -40, "width": 29703, "height": 1374}
    ALONE = {"x": -40, "y": -40, "width": 100, "height": 130}
    LIA = {"id": "lia", "x": 100, "y": 960, "font": 15, "central": True}
    FAR = {"id": "far", "x": -1200, "y": 56, "font": 13, "central": False}
    MIDDLE = {"id": "middle", "x": -250, "y": 700, "font": 14, "central": False}

    def view(self, *calls):
        return self.run_js("tree-view", calls=calls)

    def test_only_narrow_screens_open_on_a_person(self):
        people = [self.FAR, self.LIA]
        tablet = {"width": 701, "height": 500}
        limit = {"width": 700, "height": 500}

        result = self.view(*[["opensWhole", self.DEMO, size, people, 800] for size in (self.COMPUTER, tablet, limit, self.PHONE)])

        self.assertEqual(result, [True, True, False, False])

    def test_a_phone_on_its_side_also_opens_on_a_person_but_not_a_laptop(self):
        windows = [(667, 375), (844, 390), (932, 430), (1280, 600), (1366, 768)]

        result = self.view(
            *[
                ["opensWhole", self.DEMO, {"width": width - 42, "height": height * 0.7}, [self.FAR, self.LIA], height]
                for width, height in windows
            ]
        )

        self.assertEqual(result, [False, False, False, True, True])

    def test_small_family_with_readable_names_opens_whole_on_a_phone(self):
        self.assertEqual(self.view(["opensWhole", self.ALONE, self.PHONE, [self.LIA], 740]), [True])

    def test_opens_on_the_person_asked_for_or_the_central_one_or_the_one_in_the_middle(self):
        people = [self.FAR, self.MIDDLE, self.LIA]

        chosen = self.view(
            ["startPerson", people, self.DEMO, "far"],
            ["startPerson", people, self.DEMO, "nobody"],
            ["startPerson", people[:2], self.DEMO, None],
        )

        self.assertEqual([person["id"] for person in chosen], ["far", "lia", "middle"])

    def test_the_person_is_centred_with_a_name_of_14_pixels(self):
        for person, view in zip([self.LIA, self.FAR], self.view(["focusOn", self.LIA], ["focusOn", self.FAR])):
            with self.subTest(person=person["id"]):
                self.assertEqual((view["x"], view["y"]), (person["x"], person["y"]))
                self.assertAlmostEqual(person["font"] * view["scale"], 14)
                self.assertGreaterEqual(13 * view["scale"], 12)  # the smallest names around

    def test_whole_family_is_centred_and_fits(self):
        (view,) = self.view(["wholeFamily", self.DEMO, self.COMPUTER, [self.LIA]])

        self.assertEqual((view["x"], view["y"]), (-249.5, 647))
        self.assertAlmostEqual(view["scale"], 560 / 1374)  # here the height is what limits it

    def test_zoom_goes_from_beyond_the_whole_family_to_names_of_28_pixels(self):
        for whole in (self.ALONE, self.DEMO, self.HUGE):
            for size in (self.PHONE, self.COMPUTER):
                with self.subTest(family=whole["width"], screen=size["width"]):
                    (limits,) = self.view(["limits", whole, size, [self.FAR, self.LIA]])

                    self.assertAlmostEqual(13 * limits["max"], 28)
                    self.assertLess(limits["min"], limits["whole"])
                    self.assertLessEqual(limits["whole"], limits["max"])
                    self.assertLessEqual(limits["min"], 14 / 15)  # opening on a person is allowed

    def test_zoom_keeps_the_point_in_its_place_and_stops_at_the_limits(self):
        limits = {"min": 0.5, "whole": 1, "max": 3}
        view = {"x": 100, "y": 50, "scale": 1}

        closer, closest, stuck, furthest = self.view(
            ["zoomed", view, {"x": 200, "y": 50}, 2, limits],
            ["zoomed", view, {"x": 100, "y": 50}, 100, limits],
            ["zoomed", {**view, "scale": 3}, {"x": 200, "y": 50}, 2, limits],
            ["zoomed", view, {"x": 100, "y": 50}, 0.01, limits],
        )

        # The point was 100 px to the right of the middle, and still is.
        self.assertEqual(closer, {"x": 150, "y": 50, "scale": 2})
        self.assertEqual(closest["scale"], 3)
        self.assertEqual(stuck, {"x": 100, "y": 50, "scale": 3})
        self.assertEqual(furthest["scale"], 0.5)

    def test_view_box_has_the_proportions_of_the_screen(self):
        # So the browser adds no margins and the scale is the real one.
        view = {"x": 100, "y": 50, "scale": 2}

        self.assertEqual(self.view(["viewBox", view, {"width": 400, "height": 100}]), ["0 25 200 50"])


class CarouselTests(JavaScriptTestCase):
    """The strip of photos on the News page: random order, filled screen, calm speed."""

    def carousel(self, **arguments):
        defaults = {"items": ["a", "b", "c", "d"], "random": [0, 0, 0], "widths": [], "rounds": []}
        return self.run_js("carousel", **{**defaults, **arguments})

    def test_shuffle_follows_the_random_numbers(self):
        # Fisher-Yates from the end: 0 swaps d with a, then c with d, then b with c.
        result = self.carousel(random=[0, 0, 0])

        self.assertEqual(result["shuffled"], ["b", "c", "d", "a"])

    def test_shuffle_with_numbers_near_one_keeps_the_order(self):
        result = self.carousel(random=[0.999, 0.999, 0.999])

        self.assertEqual(result["shuffled"], ["a", "b", "c", "d"])

    def test_shuffle_keeps_every_photo_once_and_does_not_change_the_list(self):
        result = self.carousel()

        self.assertEqual(result["shuffledByChance"], ["a", "b", "c", "d"])
        self.assertEqual(result["untouched"], ["a", "b", "c", "d"])

    def test_few_photos_are_repeated_until_they_fill_the_screen(self):
        result = self.carousel(widths=[[1500, 1300], [1300, 1300], [700, 1300], [240, 1920], [0, 1300]])

        self.assertEqual(result["rounds"], [1, 1, 2, 8, 1])

    def test_speed_does_not_grow_with_the_number_of_photos(self):
        result = self.carousel(rounds=[1400, 2800, 14000])
        speeds = [width / seconds for width, seconds in zip([1400, 2800, 14000], result["durations"])]

        self.assertEqual(len(set(round(speed, 6) for speed in speeds)), 1)
        self.assertLess(speeds[0], 60)

    def test_moves_only_with_four_photos_or_more_and_without_reduce_motion(self):
        result = self.carousel(moves=[[0, False], [3, False], [4, False], [40, False], [40, True]])

        self.assertEqual(result["moves"], [False, False, True, True, False])

    def test_a_card_reached_with_the_keyboard_goes_to_the_middle(self):
        # Card 225 px wide, 1285 px screen: 530 px free on each side.
        result = self.carousel(centred=[[1000, 225, 1285], [1600, 225, 1285]])

        self.assertEqual(result["centred"], [470, 1070])

    def test_leaving_the_keyboard_the_strip_goes_on_from_the_same_place(self):
        # The animation starts one round in (the first row is a copy).
        result = self.carousel(phases=[[1000, 1000], [1470, 1000], [2999, 1000], [600, 1000]])

        self.assertEqual(result["phases"], [0, 470, 999, 600])


    def test_the_finger_slides_the_strip_without_end(self):
        # Always inside the row in the middle: a copy waits on each side.
        slides = [[1200, -100, 1000], [1200, 300, 1000], [1900, -150, 1000], [1000, 2500, 1000]]

        self.assertEqual(self.run_js("carousel-slid", slides=slides), [1300, 1900, 1050, 1500])

    def test_the_button_stops_the_strip_and_starts_it_again(self):
        self.assertEqual(
            self.run_js("carousel-pause"),
            [[False, "Pause", False], [False, "Play", True], [False, "Pause", False]],
        )


class CarouselPageTests(DemoFamilyTestCase):
    def test_pause_button_comes_before_the_photos_hidden_until_they_move(self):
        html = self.client.get("/pt-br/").content.decode()

        self.assertRegex(html, r'<button type="button" class="carousel-pause" id="carousel-pause" data-pause="[^"]+" data-play="[^"]+" hidden>')
        self.assertLess(html.index('id="carousel-pause"'), html.index('id="carousel"'))

    def test_news_page_has_the_strip_hidden_until_the_script_fills_it(self):
        html = self.client.get("/pt-br/").content.decode()

        self.assertRegex(html, r'<section class="carousel" id="carousel" aria-label="Fotos da família"[^>]* hidden>')
        self.assertIn('data-untitled="Foto sem legenda"', html)
        self.assertIn("js/carousel.js", html)

    def test_strip_label_in_spanish(self):
        html = self.client.get("/es/").content.decode()

        self.assertIn('aria-label="Fotos de la familia"', html)
