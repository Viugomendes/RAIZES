"""Turns the texts typed in the admin into the HTML shown on the pages.

The texts are written in Markdown, with two additions:

    [[alvaro-figueira-1962]]              link to a person, showing the full name
    [[alvaro-figueira-1962|o tio Álvaro]] link to a person, showing the chosen text
    [[lugar:ouro-preto]]                  the name of a place
    [[receita:feijoada-da-vo]]            the title of a recipe
    [04:12]                               link to that minute of the interview

A link to something that does not exist is never ignored: it is reported as a
problem, shown in the admin and blocking the export.
"""
import html
import re
import xml.etree.ElementTree as etree
from dataclasses import dataclass, field
from functools import cached_property

import markdown
from django.urls import reverse
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import gettext as _
from markdown.extensions import Extension
from markdown.inlinepatterns import InlineProcessor
from markdown.treeprocessors import Treeprocessor

from .youtube import watch_url

_WIKILINK = r"\[\[([^\[\]|]+)(?:\|([^\[\]]+))?\]\]"
# [mm:ss] or [h:mm:ss], but not the text of a normal link: [04:12](https://...)
_TIMESTAMP = r"\[(\d{1,3}):([0-5]\d)(?::([0-5]\d))?\](?!\()"

_PLACE_PREFIXES = {"lugar", "place"}
_RECIPE_PREFIXES = {"receita", "receta", "recipe"}

# Run after code spans and escapes, before Markdown's own links.
_PRIORITY = 175


@dataclass
class LinkTargets:
    """Everything a [[link]] may point to: {identifier: name shown}."""

    people: dict[str, str] = field(default_factory=dict)
    places: dict[str, str] = field(default_factory=dict)
    recipes: dict[str, str] = field(default_factory=dict)
    # Places with coordinates: only these can open the map.
    mapped_places: set[str] = field(default_factory=set)

    @classmethod
    def from_database(cls) -> "LinkTargets":
        from .models import Person, Place, Recipe

        return cls(
            people={person.identifier: person.full_name for person in Person.objects.all()},
            places=dict(Place.objects.values_list("slug", "name")),
            recipes=dict(Recipe.objects.values_list("slug", "title")),
            mapped_places=set(
                Place.objects.filter(latitude__isnull=False).values_list("slug", flat=True)
            ),
        )


def linked_people(text: str) -> set[str]:
    """The identifiers of the people a text has a [[link]] to."""
    targets = {match[1].strip() for match in re.finditer(_WIKILINK, text or "")}
    return {target for target in targets if ":" not in target}  # "lugar:", "receita:"


@dataclass
class Rendered:
    html: SafeString
    problems: list[str]


def _broken(original: str, problem: str) -> etree.Element:
    element = etree.Element("span")
    element.set("class", "broken-link")
    element.set("title", problem)
    element.text = original
    return element


class _WikiLinkProcessor(InlineProcessor):
    def __init__(self, pattern, md, targets: LinkTargets, problems: list[str]):
        super().__init__(pattern, md)
        self.targets = targets
        self.problems = problems

    def handleMatch(self, match, data):
        original = match.group(0)
        target = match.group(1).strip()
        label = (match.group(2) or "").strip()
        prefix, separator, rest = target.partition(":")
        prefix = prefix.strip().lower()

        if separator and prefix in _PLACE_PREFIXES:
            slug = rest.strip()
            href = None
            if slug in self.targets.mapped_places:
                href = reverse("family:map") + f"#place-{slug}"
            element = self._named(slug, label, self.targets.places, "place-link", href)
            problem = _("%(link)s: there is no place with this identifier.")
        elif separator and prefix in _RECIPE_PREFIXES:
            slug = rest.strip()
            href = reverse("family:recipe_detail", args=[slug]) if slug in self.targets.recipes else None
            element = self._named(slug, label, self.targets.recipes, "recipe-link", href)
            problem = _("%(link)s: there is no recipe with this identifier.")
        else:
            element = self._person(target, label)
            problem = _("%(link)s: there is no person with this identifier.")

        if element is None:
            problem = problem % {"link": original}
            self.problems.append(problem)
            element = _broken(original, problem)
        return element, match.start(0), match.end(0)

    def _person(self, identifier: str, label: str) -> etree.Element | None:
        if identifier not in self.targets.people:
            return None
        element = etree.Element("a")
        element.set("class", "person-link")
        element.set("href", reverse("family:person_detail", args=[identifier]))
        element.text = label or self.targets.people[identifier]
        return element

    def _named(self, slug: str, label: str, names: dict[str, str], css_class: str, href):
        """A link to a place or a recipe; plain text when there is nowhere to go."""
        if slug not in names:
            return None
        element = etree.Element("a" if href else "span")
        element.set("class", css_class)
        if href:
            element.set("href", href)
        element.text = label or names[slug]
        return element


class _TimestampProcessor(InlineProcessor):
    video_id: str | None = None  # the interview of the text being converted

    def __init__(self, pattern, md, problems: list[str]):
        super().__init__(pattern, md)
        self.problems = problems

    def handleMatch(self, match, data):
        original = match.group(0)
        first, second, third = match.group(1), match.group(2), match.group(3)
        if third is None:
            seconds = int(first) * 60 + int(second)
        else:
            seconds = int(first) * 3600 + int(second) * 60 + int(third)

        if not self.video_id:
            self.problems.append(
                _("%(time)s: there is no interview to link this minute to.") % {"time": original}
            )
            element = etree.Element("span")
            element.set("class", "broken-link")
            element.text = original
        else:
            element = etree.Element("a")
            element.set("class", "timestamp")
            element.set("data-seconds", str(seconds))
            element.set("href", watch_url(self.video_id, start=seconds))
            element.text = original[1:-1]
        return element, match.start(0), match.end(0)


_SAFE_SCHEMES = {"http", "https", "mailto"}
_SCHEME = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")
_INVISIBLE = re.compile(r"[\x00-\x20\x7f]")


def is_safe_href(href: str) -> bool:
    """Only web pages, e-mail addresses and addresses inside the site.

    The address is read the way a browser reads it: entities like "&#58;"
    decoded, and invisible characters (spaces, tabs, control characters)
    removed, so "javascript&#58;..." or "java\\tscript:..." are recognised.
    """
    plain = _INVISIBLE.sub("", html.unescape(href or ""))
    if match := _SCHEME.match(plain):
        return match[1].lower() in _SAFE_SCHEMES
    # No scheme: a path inside the site or an anchor; never "//other-site".
    return not plain.startswith(("//", "\\", "/\\")) and ":" not in plain.split("/", 1)[0]


class _SafeLinksProcessor(Treeprocessor):
    """Keep only links to web pages and e-mail addresses.

    Any other kind of address (like "javascript:") is shown as plain text and
    reported, so a typing mistake can never run code on the site.
    """

    def __init__(self, md, problems: list[str]):
        super().__init__(md)
        self.problems = problems

    def run(self, root):
        for element in root.iter("a"):
            href = element.get("href", "")
            if not is_safe_href(href):
                self.problems.append(
                    _("%(link)s: only links to web pages (https://...) are allowed.")
                    % {"link": href}
                )
                element.tag = "span"
                element.attrib.clear()
                element.set("class", "broken-link")


class _RaizesExtension(Extension):
    def __init__(self, targets: LinkTargets, problems: list[str]):
        super().__init__()
        self.targets = targets
        self.problems = problems

    def extendMarkdown(self, md):
        # HTML typed in a text is shown as text instead of being interpreted:
        # a stray "<" cannot break the page.
        md.preprocessors.deregister("html_block")
        md.inlinePatterns.deregister("html")
        # Images would be loaded from another server by every visitor; the
        # site loads nothing from outside, so "![...](...)" is not an image.
        for name in ("image_link", "image_reference", "short_image_ref"):
            md.inlinePatterns.deregister(name)
        md.treeprocessors.register(_SafeLinksProcessor(md, self.problems), "raizes_safe_links", 0)
        md.inlinePatterns.register(
            _WikiLinkProcessor(_WIKILINK, md, self.targets, self.problems),
            "raizes_wikilink",
            _PRIORITY,
        )
        md.inlinePatterns.register(
            _TimestampProcessor(_TIMESTAMP, md, self.problems),
            "raizes_timestamp",
            _PRIORITY - 1,
        )


class TextRenderer:
    """Converts several texts with the same targets, one after the other.

    Building the converter takes longer than using it. Never share a renderer
    between requests: it keeps the problems of the text being converted.
    """

    def __init__(self, targets: LinkTargets):
        self._targets = targets
        self._problems: list[str] = []

    @cached_property  # most texts are empty and never need it
    def _converter(self) -> markdown.Markdown:
        return markdown.Markdown(
            extensions=["nl2br", "sane_lists", _RaizesExtension(self._targets, self._problems)],
            output_format="html",
        )

    def render(self, text: str, video_id: str | None = None) -> Rendered:
        """Convert a text to HTML and report every link that points nowhere.

        `video_id` is the code of the person's interview; without it, [mm:ss]
        cannot become a link and is reported as a problem.
        """
        if not (text or "").strip():
            return Rendered(mark_safe(""), [])
        self._problems.clear()
        self._converter.reset()
        self._converter.inlinePatterns["raizes_timestamp"].video_id = video_id
        return Rendered(mark_safe(self._converter.convert(text)), list(self._problems))


def render_text(text: str, targets: LinkTargets, video_id: str | None = None) -> Rendered:
    """Convert a single text (see TextRenderer)."""
    return TextRenderer(targets).render(text, video_id)
