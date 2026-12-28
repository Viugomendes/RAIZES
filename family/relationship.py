"""The name of what one person of the family is to another.

`describe` says what `end` is to `start`: "your aunt" means that `end` is an
aunt of `start`. The path between them comes from the kinship rules; here it
only gets a name, in the active language.

This module knows nothing about the database or the pages.
"""
from collections.abc import Iterator
from dataclasses import dataclass
from typing import NamedTuple

from django.utils.translation import gettext

# The names below are only marked for translation: they are translated when used.
from django.utils.translation import gettext_noop as _

from .kinship import CHILD, FOSTER, PARENT, PARTNER, FamilyGraph, Step


class Name(NamedTuple):
    """The name of a relationship, for a woman and for a man."""

    f: str
    m: str
    # When the sex is not known, both words are said, unless this name suits better.
    unknown: "Name | None" = None


# By steps up to the shared ancestor and steps down from there.
_BLOOD = {
    (1, 0): Name(_("mother"), _("father")),
    (2, 0): Name(_("grandmother"), _("grandfather")),
    (3, 0): Name(_("great-grandmother"), _("great-grandfather")),
    (4, 0): Name(_("great-great-grandmother"), _("great-great-grandfather")),
    (0, 1): Name(_("daughter"), _("son")),
    (0, 2): Name(_("granddaughter"), _("grandson")),
    (0, 3): Name(_("great-granddaughter"), _("great-grandson")),
    (0, 4): Name(_("great-great-granddaughter"), _("great-great-grandson")),
    (2, 1): Name(_("aunt"), _("uncle")),
    (3, 1): Name(_("great-aunt"), _("great-uncle")),
    (4, 1): Name(_("great-great-aunt"), _("great-great-uncle")),
    (1, 2): Name(_("niece"), _("nephew")),
    (1, 3): Name(_("great-niece"), _("great-nephew")),
    (1, 4): Name(_("great-great-niece"), _("great-great-nephew")),
    (2, 2): Name(_("cousin (woman)"), _("cousin (man)")),
    (3, 3): Name(_("second cousin (woman)"), _("second cousin (man)")),
    (4, 4): Name(_("third cousin (woman)"), _("third cousin (man)")),
}
_FOSTER_NAMES = {
    (1, 0): Name(_("foster mother"), _("foster father")),
    (0, 1): Name(_("foster daughter"), _("foster son")),
}
_SIBLINGS = {
    "full": Name(_("sister"), _("brother")),
    "half": Name(_("half-sister"), _("half-brother")),
    "step": Name(_("foster sister"), _("foster brother")),
}
_SPOUSE = Name(_("spouse"), _("spouse"))
_FORMER_SPOUSE = Name(_("ex-spouse"), _("ex-spouse"))
_UNKNOWN_KIND = Name(_("partner (woman)"), _("partner (man)"))
_FORMER_UNKNOWN_KIND = Name(_("ex-partner (woman)"), _("ex-partner (man)"))
_PARTNERS = {
    "marriage": Name(_("wife"), _("husband"), _SPOUSE),
    "partnership": Name(_("companion (woman)"), _("companion (man)"), _UNKNOWN_KIND),
    "dating": Name(_("girlfriend"), _("boyfriend")),
}
_FORMER_PARTNERS = {
    "marriage": Name(_("ex-wife"), _("ex-husband"), _FORMER_SPOUSE),
    "partnership": Name(
        _("ex-companion (woman)"), _("ex-companion (man)"), _FORMER_UNKNOWN_KIND
    ),
    "dating": Name(_("ex-girlfriend"), _("ex-boyfriend")),
}
_SIBLING_IN_LAW = Name(_("sister-in-law"), _("brother-in-law"))
_IN_LAWS = {
    (PARTNER, PARENT): Name(_("mother-in-law"), _("father-in-law")),
    (PARTNER, PARENT, CHILD): _SIBLING_IN_LAW,
    (PARENT, CHILD, PARTNER): _SIBLING_IN_LAW,
    (CHILD, PARTNER): Name(_("daughter-in-law"), _("son-in-law")),
}
_RELATIVE = Name(
    _("a relative of yours (woman)"),
    _("a relative of yours (man)"),
    Name(_("someone in your family"), _("someone in your family")),
)


@dataclass(frozen=True)
class Relationship:
    phrase: str  # complete, such as "your great-aunt"
    steps: list[tuple[str, str]]  # each person, and what they are to the one before


@dataclass(frozen=True)
class _Words:
    """A translated name: one word, or both when the sex is not known."""

    f: str = ""
    m: str = ""

    def __str__(self) -> str:
        if self.f and self.m:
            return gettext("%(m)s or %(f)s") % {"m": self.m, "f": self.f}
        return self.f or self.m


def _words(name: Name, sex: str | None) -> _Words:
    if sex == "f":
        return _Words(f=gettext(name.f))
    if sex == "m":
        return _Words(m=gettext(name.m))
    if name.unknown:
        return _words(name.unknown, sex)
    f, m = gettext(name.f), gettext(name.m)
    if f == m:
        return _Words(m=m)
    # What both share at the end is said once: "pai ou mãe de criação".
    first, _space, ending = m.partition(" ")
    if ending and f.endswith(f" {ending}"):
        m = first
    return _Words(f=f, m=m)


def _yours(words: _Words) -> str:
    if words.f and words.m:
        return gettext("your %(m)s or %(f)s") % {"m": words.m, "f": words.f}
    if words.f:
        return gettext("your %(f)s") % {"f": words.f}
    return gettext("your %(m)s") % {"m": words.m}


def _of_yours(words: _Words, middle: _Words) -> str:
    """Two names joined: "husband of your aunt"."""
    values = {"name": str(words), "m": middle.m, "f": middle.f}
    if middle.f and middle.m:
        return gettext("%(name)s of your %(m)s or %(f)s") % values
    if middle.f:
        return gettext("%(name)s of your %(f)s") % values
    return gettext("%(name)s of your %(m)s") % values


def _union_of(
    graph: FamilyGraph, unions: dict[int, tuple[str, bool]], person: str, other: str
) -> tuple[str, bool] | None:
    """Kind of the union of these two people, and whether it ended.

    The latest one decides, but one that goes on wins over any that ended:
    unions without a date come last in the graph. None without a union.
    """
    shared = [
        unions.get(union.id, ("", False))
        for union in graph.unions_of(person)
        if other in union.partners
    ]
    current = [union for union in shared if not union[1]]
    return (current or shared or [None])[-1]


@dataclass(frozen=True)
class _Namer:
    """Gives names to the pieces of one path."""

    graph: FamilyGraph
    people: list[str]  # the first person and everyone on the path
    links: list[str]  # links[n] goes from people[n] to people[n + 1]
    unions: dict[int, tuple[str, bool]]

    def _is_foster(self, position: int) -> bool:
        person, other = self.people[position], self.people[position + 1]
        if self.links[position] == CHILD:
            person, other = other, person
        return any(
            parent.person == other and parent.kind == FOSTER
            for parent in self.graph.parents(person)
        )

    def _union(self, position: int) -> tuple[str, bool]:
        """The union that links the person at this position to the next one."""
        return _union_of(
            self.graph, self.unions, self.people[position], self.people[position + 1]
        )

    def _counts_for_in_laws(self, start: int, end: int) -> bool:
        """True when the union goes on and the parent, child or sibling
        next to it is so by blood or adoption."""
        links = self.links[start:end]
        if self._union(start + links.index(PARTNER))[1]:
            return False
        if PARENT in links and CHILD in links:
            up = start + links.index(PARENT)
            return self.graph.sibling_group(self.people[up], self.people[up + 2]) in ("full", "half")
        return not any(
            self._is_foster(position)
            for position in range(start, end)
            if self.links[position] != PARTNER
        )

    def name(self, start: int, end: int) -> Name | None:
        """What people[end] is to people[start], or None without a short name."""
        links = self.links[start:end]
        if links == [PARTNER]:
            kind, ended = self._union(start)
            if ended:
                return _FORMER_PARTNERS.get(kind, _FORMER_UNKNOWN_KIND)
            return _PARTNERS.get(kind, _UNKNOWN_KIND)
        if links == [PARENT, CHILD]:
            group = self.graph.sibling_group(self.people[start], self.people[end])
            return _SIBLINGS.get(group)
        if PARTNER in links:
            in_law = _IN_LAWS.get(tuple(links))
            return in_law if in_law and self._counts_for_in_laws(start, end) else None
        up = links.count(PARENT)
        if links != [PARENT] * up + [CHILD] * (len(links) - up):
            return None  # down and up again: the other parent of a child
        names = _BLOOD
        if any(self._is_foster(position) for position in range(start, end)):
            names = _FOSTER_NAMES
        return names.get((up, len(links) - up))

    def splits(self) -> Iterator[int]:
        """Where to cut the path in two names, the best place first."""
        total = len(self.links)
        up, down = self.links.count(PARENT), self.links.count(CHILD)
        # "Cousin of your mother", not "daughter of your great-aunt".
        if up + down == total and up > down >= 2:
            if not any(self._is_foster(position) for position in range(total)):
                yield up - down
        # "Uncle of your husband", not "brother of your father-in-law".
        if self.links[0] == PARTNER:
            yield 1
        # The longest name goes next to "your": "daughter of your cousin".
        yield from range(total - 1, 0, -1)


def describe(
    graph: FamilyGraph,
    start: str,
    end: str,
    sexes: dict[str, str],
    unions: dict[int, tuple[str, bool]],
) -> Relationship | None:
    """What `end` is to `start`, in the active language.

    `sexes` gives "f" or "m" for each person; anything else counts as not
    known. `unions` gives the kind of each union and whether it ended.
    None for the same person, or when the two are not linked.

    A current partner is named as such, even one who is also a cousin.
    """
    if start == end:
        return None
    union = _union_of(graph, unions, start, end)
    if union and not union[1]:
        path = [Step(end, PARTNER)]
    else:
        path = graph.path(start, end)
    if not path:
        return None
    people = [start, *(step.person for step in path)]
    namer = _Namer(graph, people, [step.link for step in path], unions)
    total = len(path)

    def words(first: int, last: int) -> _Words | None:
        name = namer.name(first, last)
        return name and _words(name, sexes.get(people[last]))

    def phrase() -> str:
        whole = words(0, total)
        if whole:
            return _yours(whole)
        for cut in namer.splits():
            middle, last = words(0, cut), words(cut, total)
            if middle and last:
                return _of_yours(last, middle)
        return str(_words(_RELATIVE, sexes.get(end)))

    steps = [(people[n + 1], str(words(n, n + 1))) for n in range(total)]
    return Relationship(phrase(), steps)
