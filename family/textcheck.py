"""Finds links that point nowhere in the texts of the family.

Used by the admin (a warning after saving) and by the export (which stops
instead of publishing a site with broken links). It also finds the texts that
mention a person, for the warning before deleting them.
"""
from collections.abc import Iterable

from django.db import models
from django.utils.translation import gettext as _

from .markup import LinkTargets, linked_people, render_text
from .models import TEXT_SECTIONS, Person, Recipe, Union


def person_problems(person: Person, targets: LinkTargets) -> list[str]:
    """Problems in the texts of one person, each starting with the section title."""
    problems = []
    for field_name, title in TEXT_SECTIONS:
        result = render_text(getattr(person, field_name), targets, video_id=person.youtube_id)
        problems += [f"{title}: {problem}" for problem in result.problems]
    return problems


def union_problems(union: Union, targets: LinkTargets) -> list[str]:
    """Problems in the story of a couple."""
    return render_text(union.story, targets).problems


def all_text_problems() -> list[str]:
    """Every problem in every text, each saying where it is."""
    targets = LinkTargets.from_database()
    problems = []
    for person in Person.objects.all():
        problems += [f"{person.full_name}, {problem}" for problem in person_problems(person, targets)]
    for union in Union.objects.select_related("partner1", "partner2").exclude(story=""):
        story = _("story of the couple")
        problems += [f"{union}, {story}: {problem}" for problem in union_problems(union, targets)]
    for recipe in Recipe.objects.exclude(text=""):
        result = render_text(recipe.text, targets)
        problems += [f"{recipe.title}: {problem}" for problem in result.problems]
    return problems


def texts_mentioning(people: Iterable[Person]) -> list[tuple[models.Model, str]]:
    """The records with a link to any of these people, and where the link is.

    Their own texts do not count: they are deleted together with them.
    """
    people = list(people)
    wanted = {person.identifier for person in people}
    found = []
    for person in Person.objects.exclude(pk__in=[person.pk for person in people]):
        titles = [
            str(title) for field, title in TEXT_SECTIONS if wanted & linked_people(getattr(person, field))
        ]
        if titles:
            found.append((person, ", ".join(titles)))
    for union in Union.objects.select_related("partner1", "partner2").exclude(story=""):
        if wanted & linked_people(union.story):
            found.append((union, _("story of the couple")))
    for recipe in Recipe.objects.exclude(text=""):
        if wanted & linked_people(recipe.text):
            found.append((recipe, _("recipe")))
    return found
