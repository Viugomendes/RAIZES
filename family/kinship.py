"""The kinship rules.

Nobody types who is whose parent, sibling or grandchild: everything is
calculated here from the unions and their children.

This module knows nothing about the database or the pages. It works on plain
identifiers (text), which keeps the rules easy to test and to reuse.
"""
from collections import deque
from collections.abc import Hashable, Iterable
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import NamedTuple

# Kinds of link between a child and a union, from strongest to weakest.
BIOLOGICAL = "biological"
ADOPTIVE = "adoptive"
FOSTER = "foster"
_STRENGTH = {BIOLOGICAL: 0, ADOPTIVE: 1, FOSTER: 2}

# The "side" of people who are not on the side of any single parent: the
# central person, their siblings, partners and descendants.
CENTER = "center"

# How each person of a path is linked to the one before.
PARENT = "parent"
CHILD = "child"
PARTNER = "partner"
_LINK_OF_CHANGE = {-1: PARENT, +1: CHILD, 0: PARTNER}


@dataclass(frozen=True)
class UnionRecord:
    """A union as the rules see it."""

    id: Hashable
    partners: tuple[str, ...]  # one or two people
    children: tuple[tuple[str, str], ...] = ()  # (child, kind of link)


class Relative(NamedTuple):
    """A parent or a child, with the kind of link to them."""

    person: str
    kind: str


class Step(NamedTuple):
    """One person of a path, and what they are to the previous one."""

    person: str
    link: str  # PARENT, CHILD or PARTNER


@dataclass(frozen=True)
class Siblings:
    full: list[str] = field(default_factory=list)  # the same two parents, or the same union
    half: list[str] = field(default_factory=list)  # one parent in common
    step: list[str] = field(default_factory=list)  # linked only by who raised them

    @property
    def all(self) -> list[str]:
        return self.full + self.half + self.step


class FamilyGraph:
    """Everyone in the family and the unions between them.

    Lists are always returned in the order the people and the unions were
    given, so if people arrive ordered by birth, siblings come out oldest first.
    """

    def __init__(self, people: Iterable[str], unions: Iterable[UnionRecord]):
        self.people = list(people)
        self.unions = list(unions)
        self._order = {person: index for index, person in enumerate(self.people)}
        self._unions_as_partner: dict[str, list[UnionRecord]] = {p: [] for p in self.people}
        self._unions_as_child: dict[str, list[tuple[UnionRecord, str]]] = {
            p: [] for p in self.people
        }
        for union in self.unions:
            for partner in union.partners:
                self._unions_as_partner[partner].append(union)
            for child, kind in union.children:
                self._unions_as_child[child].append((union, kind))
        # Kept after the first use: a name may ask for the same ones many times.
        self._climbs: dict[tuple[str, tuple[str, ...]], dict[str, list[str]]] = {}
        self._kin_paths: dict[tuple[str, str], list[list[Step]]] = {}

    # ----- Children raised by their grandparents ------------------------------

    def _ancestors(self, people: Iterable[str]) -> set[str]:
        """Everyone above the given people, however far up."""
        found: set[str] = set()
        pending = list(people)
        while pending:
            for union, _kind in self._unions_as_child[pending.pop()]:
                for partner in union.partners:
                    if partner not in found:
                        found.add(partner)
                        pending.append(partner)
        return found

    def is_ancestor(self, person: str, other: str) -> bool:
        return person in self._ancestors([other])

    def _skips_a_generation(self, union: UnionRecord, child: str, kind: str) -> bool:
        """True when a child was raised or adopted by someone who is already
        an ancestor through the child's other parents (a grandmother, say)."""
        if kind == BIOLOGICAL:
            return False
        other_parents = {
            partner
            for other, _kind in self._unions_as_child[child]
            if other.id != union.id
            for partner in other.partners
        }
        return not self._ancestors(other_parents).isdisjoint(union.partners)

    def _only_links(self, skipping: bool) -> "FamilyGraph":
        """The same family with only one sort of child link: those that skip
        a generation, or all the others."""
        unions = [
            replace(
                union,
                children=tuple(
                    (child, kind)
                    for child, kind in union.children
                    if self._skips_a_generation(union, child, kind) == skipping
                ),
            )
            for union in self.unions
        ]
        return self if unions == self.unions else FamilyGraph(self.people, unions)

    # Kept after the first use: working them out for every person would be slow.
    @cached_property
    def _without_skipping_links(self) -> "FamilyGraph":
        return self._only_links(skipping=False)

    @cached_property
    def _with_only_skipping_links(self) -> "FamilyGraph":
        return self._only_links(skipping=True)

    # ----- Direct relatives --------------------------------------------------

    def unions_of(self, person: str) -> list[UnionRecord]:
        """The unions in which the person is a partner."""
        return list(self._unions_as_partner[person])

    def parent_unions(self, person: str) -> list[UnionRecord]:
        """The unions in which the person is a child."""
        return [union for union, _kind in self._unions_as_child[person]]

    def partners(self, person: str) -> list[str]:
        """The known partners of the person, one per union."""
        found = []
        for union in self._unions_as_partner[person]:
            for partner in union.partners:
                if partner != person and partner not in found:
                    found.append(partner)
        return found

    def _strongest(self, links: Iterable[tuple[str, str]]) -> list[Relative]:
        """One entry per person, keeping the strongest kind of link."""
        best: dict[str, str] = {}
        for person, kind in links:
            if person not in best or _STRENGTH[kind] < _STRENGTH[best[person]]:
                best[person] = kind
        return [Relative(person, kind) for person, kind in best.items()]

    def parents(self, person: str) -> list[Relative]:
        """The parental figures: biological first, then adoptive, then foster."""
        links = [
            (partner, kind)
            for union, kind in self._unions_as_child[person]
            for partner in union.partners
        ]
        parents = self._strongest(links)
        parents.sort(key=lambda parent: (_STRENGTH[parent.kind], self._order[parent.person]))
        return parents

    def children(self, person: str) -> list[Relative]:
        """The children from every union of the person."""
        links = [
            link for union in self._unions_as_partner[person] for link in union.children
        ]
        children = self._strongest(links)
        children.sort(key=lambda child: self._order[child.person])
        return children

    def grandchildren(self, person: str) -> list[str]:
        found = {
            grandchild.person
            for child in self.children(person)
            for grandchild in self.children(child.person)
        }
        return sorted(found, key=self._order.__getitem__)

    def _sibling_group(self, person: str, other: str) -> str | None:
        """ "full", "half", "step", or None when they share no parent."""
        own_parents = {parent.person: parent.kind for parent in self.parents(person)}
        other_parents = {parent.person: parent.kind for parent in self.parents(other)}
        shared = own_parents.keys() & other_parents.keys()
        if not shared:
            return None
        own_unions = {union.id for union, kind in self._unions_as_child[person] if kind != FOSTER}
        other_unions = {union.id for union, kind in self._unions_as_child[other] if kind != FOSTER}
        close = [p for p in shared if own_parents[p] != FOSTER and other_parents[p] != FOSTER]
        # A couple who married again has two unions, with the same two parents.
        if own_unions & other_unions or len(close) > 1:
            return "full"
        return "half" if close else "step"

    def _in_direct_line(self, person: str, other: str) -> bool:
        """True when one of them is an ancestor of the other."""
        return self.is_ancestor(person, other) or self.is_ancestor(other, person)

    def sibling_group(self, person: str, other: str) -> str | None:
        """ "full", "half", "step", or None when they are not siblings.

        See `siblings` for what each group means.
        """
        groups = {self._without_skipping_links._sibling_group(person, other)}
        raised_together = self._with_only_skipping_links._sibling_group(person, other)
        # A mother and her child may both have been raised by her grandparents.
        if raised_together and not self._in_direct_line(person, other):
            groups.add(raised_together)
        # The strongest group comes first.
        return next((group for group in ("full", "half", "step") if group in groups), None)

    def siblings(self, person: str) -> Siblings:
        """Full, half and step siblings. Each sibling is in exactly one group.

        - full: both are children, by blood or adoption, of the same union or
          of the same two parents (a couple who married again has two unions);
        - half: they share only one parent by blood or adoption;
        - step: the only parent they share raised one of them (a stepfather's
          own child, for example).

        A child raised by the grandparents is not a sibling of their children
        (the mother, the uncles). Two cousins both raised by them are siblings.
        So links that skip a generation are only compared with each other.
        """
        found: dict[str, list[str]] = {"full": [], "half": [], "step": []}
        for other in self.people:
            if other == person:
                continue
            group = self.sibling_group(person, other)
            if group:
                found[group].append(other)
        return Siblings(**found)

    # ----- The path between two people ----------------------------------------

    def _climb(self, person: str, kinds: tuple[str, ...]) -> dict[str, list[str]]:
        """Each ancestor through links of these kinds, with the people on the
        way up to them (the ancestor included). The person has an empty way."""
        if (person, kinds) in self._climbs:
            return self._climbs[person, kinds]
        ways: dict[str, list[str]] = {person: []}
        queue = deque([person])
        while queue:
            current = queue.popleft()
            for parent in sorted(self.parents(current)):
                if parent.kind in kinds and parent.person not in ways:
                    ways[parent.person] = [*ways[current], parent.person]
                    queue.append(parent.person)
        self._climbs[person, kinds] = ways
        return ways

    def _up_and_down(self, start: str, end: str, kinds: tuple[str, ...]) -> list[Step] | None:
        """The shortest path up to a shared ancestor and down again.

        Of two equally short, the one with fewer steps up. Then the
        identifiers decide, so that the order of the people never does.
        """
        from_start, from_end = self._climb(start, kinds), self._climb(end, kinds)
        shared = from_start.keys() & from_end.keys()
        if not shared:
            return None
        top = min(
            shared,
            key=lambda ancestor: (
                len(from_start[ancestor]) + len(from_end[ancestor]),
                len(from_start[ancestor]),
                ancestor,
            ),
        )
        way_down = [end, *from_end[top]][-2::-1]  # without the shared ancestor
        return [Step(person, PARENT) for person in from_start[top]] + [
            Step(person, CHILD) for person in way_down
        ]

    def kin_paths(self, start: str, end: str) -> list[list[Step]]:
        """The path by blood and adoption, then the one that also uses the
        links with those who raised someone. Each only if there is one.

        A grandchild raised or adopted by the grandparents reaches them
        through the mother or the father. The links that skip a generation
        only count between siblings, or when there is no other way.
        """
        if (start, end) in self._kin_paths:
            return self._kin_paths[start, end]
        are_siblings = self.sibling_group(start, end) in ("full", "half")
        graphs = [self._without_skipping_links]
        if graphs[0] is not self:
            graphs.append(self)
        found = []
        for kinds in ((BIOLOGICAL, ADOPTIVE), (BIOLOGICAL, ADOPTIVE, FOSTER)):
            paths = [graph._up_and_down(start, end, kinds) for graph in graphs]
            paths = [path for path in paths if path is not None]
            if paths:
                found.append(min(paths, key=len) if are_siblings else paths[0])
        self._kin_paths[start, end] = found
        return found

    def _any_path(self, start: str, end: str) -> list[Step] | None:
        """The shortest path through links of any sort."""
        paths: dict[str, list[Step]] = {start: []}
        queue = deque([start])
        while queue and end not in paths:
            person = queue.popleft()
            # Parents, children, partners; the identifiers decide the rest.
            for neighbour, change in sorted(
                self._steps(person), key=lambda step: (step[1] == 0, step[1], step[0])
            ):
                if neighbour not in paths:
                    paths[neighbour] = [*paths[person], Step(neighbour, _LINK_OF_CHANGE[change])]
                    queue.append(neighbour)
        return paths.get(end)

    def path(self, start: str, end: str) -> list[Step] | None:
        """The people from `start` (left out) to `end`, by the closest kinship.

        Blood and adoption come first, however long the way; then the links
        with those who raised someone; then partners. Empty for the same
        person, None when they are not linked.

        This is not always the path that gives the name: the graph does not
        know which unions ended, so `relationship.describe` may choose another
        one. Pages must show `Relationship.steps`, never this path.
        """
        for path in self.kin_paths(start, end):
            return path
        return self._without_skipping_links._any_path(start, end) or self._any_path(start, end)

    # ----- From a central person outwards ------------------------------------

    def parental_figures(self, central: str) -> list[str]:
        """The parents of the central person: each one starts a "side"."""
        return [parent.person for parent in self.parents(central)]

    def _steps(self, person: str) -> list[tuple[str, int]]:
        """Everyone one step away, with the change of generation.

        Blood links come before partners, so that when two paths have the
        same length the generation follows the blood link.
        """
        steps = [(parent.person, -1) for parent in self.parents(person)]
        steps += [(child.person, +1) for child in self.children(person)]
        steps += [(partner, 0) for partner in self.partners(person)]
        return steps

    def _walk(self, central: str):
        """Visit everyone linked to the central person, nearest first.

        Returns three dictionaries: distance, generation and the set of
        "first steps" (which neighbours of the central person the shortest
        paths go through).
        """
        distance = {central: 0}
        generation = {central: 0}
        first_steps: dict[str, set[str]] = {central: set()}
        queue = deque([central])
        while queue:
            person = queue.popleft()
            for neighbour, change in self._steps(person):
                via = {neighbour} if person == central else first_steps[person]
                if neighbour not in distance:
                    distance[neighbour] = distance[person] + 1
                    generation[neighbour] = generation[person] + change
                    first_steps[neighbour] = set(via)
                    queue.append(neighbour)
                elif distance[neighbour] == distance[person] + 1:
                    first_steps[neighbour] |= via  # another path, equally short
        return distance, generation, first_steps

    def distances(self, central: str) -> dict[str, int]:
        """How many steps separate each person from the central person.

        A step goes from a person to a parent, a child or a partner. People
        with no link to the central person are left out.
        """
        return self._walk(central)[0]

    def generations(self, central: str) -> dict[str, int]:
        """The generation of each person: 0 for the central person, -1 for
        parents and uncles, -2 for grandparents, +1 for children and nephews.

        Partners share a generation, whatever their ages. Grandparents who
        raised a grandchild are still two generations above.
        """
        everyone = self._walk(central)[1]
        counted = self._without_skipping_links._walk(central)[1]
        # In very tangled families someone may be linked only by links that
        # skip a generation: they keep the generation of the plain count.
        return {person: counted.get(person, value) for person, value in everyone.items()}

    def sides(self, central: str) -> dict[str, str]:
        """Through which parental figure each person is linked to the centre.

        The value is the identifier of that parental figure. People whose
        shortest paths go through more than one parent (siblings), or through
        no parent at all (partner, children), get CENTER.
        """
        _distance, _generation, first_steps = self._walk(central)
        parental_figures = set(self.parental_figures(central))
        sides = {}
        for person, steps in first_steps.items():
            if len(steps) == 1 and steps <= parental_figures:
                sides[person] = next(iter(steps))
            else:
                sides[person] = CENTER
        return sides
