"""The skeleton of the site: languages, header and the language selector."""
import re
from pathlib import Path

from django.conf import settings
from django.test import TestCase, override_settings

from family.home_hero import LEAVES, build_home_hero
from family.models import Person

from .base import DemoFamilyTestCase


class SiteSkeletonTests(TestCase):
    def test_root_address_redirects_to_the_default_language(self):
        response = self.client.get("/")

        self.assertRedirects(response, "/pt-br/")

    def test_home_page_opens_in_portuguese(self):
        response = self.client.get("/pt-br/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<html lang="pt-br"')

    def test_home_page_opens_in_spanish(self):
        response = self.client.get("/es/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<html lang="es"')

    def test_an_unknown_address_says_so_in_the_language_of_the_page(self):
        for address, language, title in (
            ("/pt-br/people/ninguem-1900/", "pt-br", "Página não encontrada"),
            ("/es/no-existe/", "es", "No se encontró la página"),
        ):
            with self.subTest(address=address):
                response = self.client.get(address)

                self.assertContains(response, f"<h1>{title}</h1>", status_code=404)
                self.assertContains(response, f'<a href="/{language}/">', status_code=404)

    def test_language_selector_links_to_the_same_page_in_the_other_language(self):
        response = self.client.get("/pt-br/search/")

        self.assertContains(response, 'href="/es/search/"')

    @override_settings(RAIZES_FAMILY_NAME="Família Teste")
    def test_family_name_appears_in_the_header(self):
        response = self.client.get("/pt-br/")

        self.assertContains(response, "Família Teste")

    def test_pages_ask_search_engines_not_to_index_them(self):
        response = self.client.get("/pt-br/")

        self.assertContains(response, '<meta name="robots" content="noindex, nofollow">')

    def test_pages_load_nothing_from_other_servers(self):
        response = self.client.get("/pt-br/")
        html = response.content.decode()

        self.assertNotIn('src="http', html)
        self.assertNotIn('href="http', html)
        self.assertNotIn("//cdn", html)


def without_lazy_scripts(html: str) -> str:
    """The page without the scripts kept for later (the search in place)."""
    return re.sub(r'<template id="quick-search-scripts">.*?</template>', "", html, flags=re.DOTALL)


def site_nav(html: str) -> str:
    return re.search(r'<nav class="site-nav".*?</nav>', html, re.DOTALL).group(0)


class HeaderTests(TestCase):
    """The thin header: icons with names, one flag, the theme and the search."""

    def html(self, path: str) -> str:
        return self.client.get(path).content.decode()

    def test_one_flag_of_the_current_language_links_to_the_other_one(self):
        html = self.html("/pt-br/search/")
        flags = re.findall(r'<a class="flag[^"]*"[^>]*>', html)

        self.assertEqual(len(flags), 1)
        self.assertIn('href="/es/search/"', flags[0])
        self.assertIn('lang="es"', flags[0])
        self.assertIn('hreflang="es"', flags[0])
        # Said in the language it leads to, so its readers understand it.
        self.assertIn('aria-label="Cambiar idioma a Español"', flags[0])
        self.assertIn('title="Cambiar idioma a Español"', flags[0])
        flag = re.search(r'<a class="flag[^"]*".*?</a>', html, re.DOTALL).group(0)
        self.assertIn("#009b3a", flag)  # the Brazilian flag: the page is in Portuguese

    def test_flag_on_a_spanish_page(self):
        flag = re.search(r'<a class="flag[^"]*".*?</a>', self.html("/es/tree/"), re.DOTALL).group(0)

        self.assertIn('href="/pt-br/tree/"', flag)
        self.assertIn('aria-label="Mudar idioma para Português"', flag)
        self.assertIn('lang="pt-br"', flag)
        self.assertIn("#c60b1e", flag)

    def test_current_page_is_marked_in_the_navigation(self):
        for path, current in (("/pt-br/", "Novidades"), ("/pt-br/tree/", "Árvore"), ("/pt-br/search/", "Busca")):
            with self.subTest(page=path):
                nav = site_nav(self.html(path))
                marked = re.findall(r'<a [^>]*aria-current="page"[^>]*>.*?</a>', nav, re.DOTALL)
                self.assertEqual(len(marked), 1)
                self.assertIn(current, marked[0])

    def test_navigation_has_news_tree_and_the_magnifier(self):
        nav = site_nav(self.html("/es/"))
        links = re.findall(r'<a ([^>]*)>(.*?)</a>', nav, re.DOTALL)

        self.assertEqual(
            [re.search(r'href="([^"]+)"', attributes).group(1) for attributes, _ in links],
            ["/es/", "/es/tree/", "/es/search/"],
        )
        self.assertIn('class="nav-search"', links[2][0])
        for attributes, inside in links:
            # An icon the screen reader skips, and the name in words.
            self.assertIn('<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"', inside)
            self.assertRegex(inside, r'<span class="nav-label">[^<]+</span>')
        self.assertEqual(
            [re.search(r'<span class="nav-label">([^<]+)</span>', inside).group(1) for _, inside in links],
            ["Novedades", "Árbol", "Búsqueda"],
        )

    def test_on_a_phone_the_name_is_under_each_icon(self):
        css = (Path(settings.BASE_DIR) / "static" / "css" / "site.css").read_text(encoding="utf-8")
        phone = css[css.index("@media (max-width: 45rem)"):].split("\n}\n")[0]
        label = re.search(r"\.site-nav \.nav-search \.nav-label \{([^}]*)\}", phone).group(1)

        self.assertIn("position: static", label)
        # Never cut, even with letters at 200% on the narrowest phones.
        size, limit = re.search(r"font-size: min\(([\d.]+)rem, ([\d.]+)vw\)", label).groups()
        self.assertGreaterEqual(float(size) * 16, 12)
        self.assertGreaterEqual(float(limit) * 320 / 100, 12)
        # What makes room for the bar follows its height.
        self.assertEqual(phone.count("calc(var(--bottom-bar) + env(safe-area-inset-bottom))"), 2)

    def test_theme_script_runs_in_the_head_before_the_page_is_drawn(self):
        html = self.html("/pt-br/")
        head = html.split("</head>")[0]

        self.assertIn('<script src="/static/js/theme.js"></script>', head)
        self.assertLess(head.index("js/theme.js"), head.index("css/site.css"))

    def test_theme_button_says_the_current_theme(self):
        html = self.html("/pt-br/")
        button = re.search(r'<button type="button" class="theme-toggle[^"]*".*?</button>', html, re.DOTALL).group(0)
        self.assertIn('title="Mudar o tema"', button)

        for label in (
            "Mudar o tema (agora: automático)",
            "Mudar o tema (agora: claro)",
            "Mudar o tema (agora: escuro)",
        ):
            self.assertIn(label, button)

    def test_search_on_a_phone_is_a_sheet_at_the_top_above_the_keyboard(self):
        from pathlib import Path

        static = Path(__file__).resolve().parents[2] / "static"
        css = (static / "css" / "site.css").read_text(encoding="utf-8")
        phone = css[css.index("@media (max-width: 45rem)"):]
        self.assertRegex(phone, r"\.quick-search \{[^}]*top: var\(--quick-top, 0px\);[^}]*height: var\(--quick-height, 100dvh\)")
        self.assertIn("env(safe-area-inset-top)", phone)
        # The dim covers the whole screen, behind the keyboard too, not only
        # the part above it (iPhones show the page through the keyboard bar).
        self.assertRegex(phone, r"\.quick-search::before \{[^}]*position: fixed;[^}]*bottom: -40vh;[^}]*background: rgba")
        self.assertRegex(phone, r"html\.search-open \.site-nav \{\s*display: none;")
        self.assertNotIn("column-reverse", phone)
        js = (static / "js" / "header.js").read_text(encoding="utf-8")
        self.assertIn("visualViewport", js)
        self.assertIn('setProperty("--quick-height"', js)
        self.assertIn('classList.add("search-open")', js)

    def test_search_in_place_is_a_combobox_that_loads_the_data_only_when_opened(self):
        html = self.html("/pt-br/tree/")
        panel = re.search(r'<div class="quick-search".*?</p>\s*</div>', html, re.DOTALL).group(0)

        self.assertIn("hidden", panel.split(">")[0])
        self.assertRegex(panel, r'<input[^>]*role="combobox"[^>]*aria-expanded="false"[^>]*aria-controls="quick-search-list"')
        self.assertIn('<ul id="quick-search-list" role="listbox"', panel)
        # Messages ("nobody with this name") are outside the listbox, which holds only options.
        self.assertRegex(panel, r'<div class="quick-results" hidden>\s*<p class="quick-empty" hidden></p>\s*<ul id="quick-search-list" role="listbox"[^>]*></ul>')
        self.assertIn('aria-live="polite"', panel)
        # The data comes later, from the browser, and is not loaded with the page.
        self.assertNotIn('src="/data/family.js"', without_lazy_scripts(html))
        scripts = re.search(r'<template id="quick-search-scripts">(.*?)</template>', html, re.DOTALL).group(1)
        self.assertIn('src="/data/family.js"', scripts)
        self.assertIn('src="/static/js/search.js"', scripts)
        self.assertIn('id="header-strings"', html)
        self.assertIn('src="/static/js/header.js" defer', html)

    def test_password_page_follows_the_chosen_theme(self):
        from django.template.loader import render_to_string
        from django.test import RequestFactory

        html = render_to_string("access/enter.html", {"enter_languages": []}, request=RequestFactory().get("/entrar/"))
        # The same theme button as the site, so the choice can be made there too.
        self.assertIn('<button type="button" class="theme-toggle header-button" title="Mudar o tema">', html)
        self.assertIn("Mudar o tema (agora: escuro)", html)

        self.assertIn('<script src="/static/js/theme.js"></script>', html.split("</head>")[0])


class HomeHeroTests(DemoFamilyTestCase):
    """The family at the top of the News page."""

    def test_it_says_the_family_and_leads_to_the_tree_and_the_map(self):
        html = self.client.get("/es/").content.decode()
        hero = re.search(r'<section class="home-hero">.*?</section>', html, re.DOTALL).group(0)

        self.assertIn("Nuestro árbol genealógico", hero)
        self.assertIn(f"<strong>{Person.objects.count()}</strong> personas", hero)
        self.assertIn('href="/es/tree/"', hero)
        self.assertIn('href="/es/tree/map/"', hero)

    def test_the_central_person_is_in_the_middle_of_the_drawn_tree(self):
        leaves = build_home_hero()["leaves"]

        self.assertEqual(len(leaves), len(LEAVES))
        self.assertIn("lia-carvalho-1996", leaves[0]["photo"])
        self.assertEqual(len({leaf["photo"] for leaf in leaves}), len(LEAVES))

    def test_without_a_photo_of_the_central_person_every_leaf_is_still_used(self):
        Person.objects.filter(identifier="lia-carvalho-1996").update(photo="")

        self.assertTrue(all(leaf["photo"] for leaf in build_home_hero()["leaves"]))

    def test_without_photos_the_leaves_are_empty(self):
        Person.objects.update(photo="")

        html = self.client.get("/pt-br/").content.decode()

        self.assertEqual(html.count('class="hero-leaf is-empty"'), len(LEAVES))
        self.assertNotIn("<image", html)
