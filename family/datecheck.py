"""Finds dates that are possible to write but unlikely in a family.

Used by the panel: a warning after saving, never an error, because old
records are odd. A date may be only a year or approximate, so a warning is
given only when it is true for every day the date may mean.

Only biological children are compared with their parents.
"""
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from .dates import PartialDate
from .models import ChildLink, Person, Union

# The texts of the warnings repeat these numbers.
YOUNGEST_PARENT = 12
OLDEST_MOTHER = 60
LONGEST_LIFE = 120

YEAR = 12 * 31  # days in a year where every month has 31: enough to compare dates
APPROXIMATE_ROOM = 5 * YEAR  # "c. 1930" may be 1925 or 1935


def _range(date: PartialDate, approximate: bool = False) -> tuple[int, int]:
    """The first and the last day the date may mean."""
    first = date.year * YEAR + ((date.month or 1) - 1) * 31 + (date.day or 1)
    last = first if date.is_complete else first + YEAR - 1
    room = APPROXIMATE_ROOM if approximate else 0
    return first - room, last + room


def _time_between(start: tuple[int, int], end: tuple[int, int]) -> tuple[int, int]:
    """The shortest and the longest time from one date to the other."""
    return end[0] - start[1], end[1] - start[0]


def _parent_warnings(parent: Person, child: Person) -> list[str]:
    if child.birth is None:
        return []
    warnings = []
    names = {"parent": parent.full_name, "child": child.full_name}
    birth = _range(child.birth, child.birth_date_approximate)
    is_mother = parent.sex == Person.Sex.FEMALE

    if parent.birth:
        shortest, longest = _time_between(_range(parent.birth, parent.birth_date_approximate), birth)
        if longest < 0:
            warnings.append(_("Check the dates: %(parent)s was born after %(child)s, their child.") % names)
        elif longest < YOUNGEST_PARENT * YEAR:
            warnings.append(
                _("Check the dates: %(parent)s was less than 12 years old when %(child)s was born.") % names
            )
        elif is_mother and shortest >= (OLDEST_MOTHER + 1) * YEAR:
            warnings.append(
                _("Check the dates: %(parent)s was more than 60 years old when %(child)s was born.") % names
            )

    if parent.death:
        shortest, _longest = _time_between(_range(parent.death, parent.death_date_approximate), birth)
        if is_mother and shortest > 0:
            warnings.append(_("Check the dates: %(parent)s died before %(child)s was born.") % names)
        elif shortest > YEAR:
            warnings.append(
                _("Check the dates: %(parent)s died more than a year before %(child)s was born.") % names
            )
    return warnings


def _life_warnings(person: Person) -> list[str]:
    if person.birth is None or (person.is_deceased and person.death is None):
        return []
    if person.death:
        end = _range(person.death, person.death_date_approximate)
        warning = _("Check the dates: %(name)s lived more than 120 years.")
    else:
        today = timezone.localdate()
        end = _range(PartialDate(today.year, today.month, today.day))
        warning = _(
            'Check the dates: %(name)s would be more than 120 years old. If they have died, tick "deceased".'
        )
    shortest, _longest = _time_between(_range(person.birth, person.birth_date_approximate), end)
    return [warning % {"name": person.full_name}] if shortest >= (LONGEST_LIFE + 1) * YEAR else []


def _link_warnings(links, about: Person | None = None) -> list[str]:
    """Warnings of these links; only those with the person `about`, if given."""
    links = links.filter(kind=ChildLink.Kind.BIOLOGICAL).select_related(
        "child", "union__partner1", "union__partner2"
    )
    found = [
        warning
        for link in links
        for parent in link.union.partners
        if about is None or about in (parent, link.child)
        for warning in _parent_warnings(parent, link.child)
    ]
    return list(dict.fromkeys(found))  # a couple may have two unions


def person_date_warnings(person: Person) -> list[str]:
    """Unlikely dates of a person, as a child and as a parent."""
    own_links = ChildLink.objects.filter(
        Q(child=person) | Q(union__partner1=person) | Q(union__partner2=person)
    )
    return _life_warnings(person) + _link_warnings(own_links, about=person)


def union_date_warnings(union: Union) -> list[str]:
    """Unlikely ages of the partners when their children were born."""
    return _link_warnings(union.child_links.all())
