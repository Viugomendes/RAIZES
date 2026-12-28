"""Gathers everything the page of a person shows.

The page has 10 sections. Section 1 (basic data) and section 10 (gallery and
places) are built by the site; sections 2 to 9 are the texts typed in the
admin. A section appears only when it has something to show.
"""
from dataclasses import dataclass, field

from django.conf import settings
from django.utils.safestring import SafeString
from django.utils.translation import gettext as _

from .graph import load_family_graph
from .kinship import ADOPTIVE, FOSTER, FamilyGraph
from .markup import LinkTargets, render_text
from .models import TEXT_SECTIONS, Person, Union
from .relationship import Relationship, describe
from .youtube import embed_url, watch_url


@dataclass
class RelativeView:
    """A relative in a list, with a note when the link is not biological."""

    person: Person
    note: str = ""


@dataclass
class UnionView:
    partner: Person | None
    kind: str
    period: str
    is_ended: bool
    children: list[RelativeView]
    story: SafeString


@dataclass
class SectionView:
    key: str
    title: str
    html: SafeString
    stories: list[UnionView] = field(default_factory=list)


def link_note(kind: str) -> str:
    """Short note shown next to an adoptive or foster relative."""
    if kind == ADOPTIVE:
        return _("by adoption")
    if kind == FOSTER:
        return _("raised as family")
    return ""


def union_period(union: Union) -> str:
    """ "1992–2003", "since 2005", "until 2003" or nothing.

    A union that was never marked as ended still stops when one of the
    partners dies, so the year of the first death closes the period. With the
    other partner unknown and no date written, that would be only the death of
    this person: nothing is shown.
    """
    start_year = union.start.year if union.start else None
    end_year = union.end.year if union.end else None
    is_over = union.is_ended

    if end_year is None and not union.is_ended and (start_year or len(union.partners) == 2):
        deceased = [partner for partner in union.partners if partner.is_deceased]
        death_years = [partner.death.year for partner in deceased if partner.death]
        if deceased:
            is_over = True
            # An unknown death date may be the earliest one, so it wins.
            if len(death_years) == len(deceased):
                end_year = min(death_years)

    if start_year and end_year:
        return f"{start_year}–{end_year}"
    if start_year and is_over:
        return f"{start_year}–?"
    if start_year:
        return _("since %(year)s") % {"year": start_year}
    if end_year:
        return _("until %(year)s") % {"year": end_year}
    return ""


def relationship_between(graph: FamilyGraph, viewer: Person, person: Person) -> Relationship | None:
    """What the person is to the relative who is looking."""
    sexes = dict(Person.objects.values_list("identifier", "sex"))
    # Only what `is_ended` reads: the stories can be long.
    records = Union.objects.only("kind", "ended", "end_date")
    unions = {union.pk: (union.kind, union.is_ended) for union in records}
    return describe(graph, viewer.identifier, person.identifier, sexes, unions)


def build_person_page(person: Person, viewer: Person | None = None) -> dict:
    """The values used by the template family/person_detail.html.

    `viewer` is the relative who is looking, or None for a visitor.
    """
    graph = load_family_graph()
    me = person.identifier
    targets = LinkTargets.from_database()

    parents = graph.parents(me)
    siblings = graph.siblings(me)
    grandchildren = graph.grandchildren(me)
    union_records = graph.unions_of(me)
    is_me = viewer == person
    relationship = relationship_between(graph, viewer, person) if viewer and not is_me else None

    needed = {relative.person for relative in parents}
    needed |= set(siblings.all) | set(grandchildren)
    needed |= {child for record in union_records for child, _kind in record.children}
    if relationship:
        needed |= {identifier for identifier, _label in relationship.steps}
    people = {
        relative.identifier: relative
        for relative in Person.objects.filter(identifier__in=needed)
    }

    stored_unions = {
        union.pk: union
        for union in Union.objects.filter(
            pk__in=[record.id for record in union_records]
        ).select_related("partner1", "partner2")
    }
    unions = []
    for record in union_records:
        union = stored_unions[record.id]
        unions.append(
            UnionView(
                partner=union.partner_of(person),
                kind=union.get_kind_display(),
                period=union_period(union),
                is_ended=union.is_ended,
                children=[
                    RelativeView(people[child], link_note(kind))
                    for child, kind in record.children
                ],
                story=render_text(union.story, targets).html,
            )
        )

    hidden = settings.RAIZES_HIDDEN_SECTIONS
    sections = []
    for key, title in TEXT_SECTIONS:
        if key in hidden:
            continue
        html = render_text(getattr(person, key), targets, video_id=person.youtube_id).html
        stories = [union for union in unions if union.story] if key == "love" else []
        if html or stories:
            sections.append(SectionView(key, title, html, stories))

    photos = list(person.photos.prefetch_related("people").select_related("place"))
    for photo in photos:
        photo.others = [someone for someone in photo.people.all() if someone != person]
    clips = list(person.clips.prefetch_related("people"))
    recipes = list(person.recipes.all())
    personal_places = places_of(person, photos)

    video_id = person.youtube_id
    return {
        "person": person,
        "is_me": is_me,
        "relationship": relationship
        and {
            "phrase": relationship.phrase,
            "steps": [
                {"person": people[identifier], "label": label}
                for identifier, label in relationship.steps
            ],
        },
        "parents": [
            RelativeView(people[relative.person], link_note(relative.kind))
            for relative in parents
        ],
        "full_siblings": [people[identifier] for identifier in siblings.full],
        "half_siblings": [people[identifier] for identifier in siblings.half],
        "step_siblings": [people[identifier] for identifier in siblings.step],
        "unions": unions,
        "grandchildren": [people[identifier] for identifier in grandchildren],
        "sections": sections,
        "interview_embed_url": embed_url(video_id) if video_id else "",
        "interview_watch_url": watch_url(video_id) if video_id else "",
        "lived_in": list(person.lived_in.all()),
        "photos": photos,
        "clips": clips,
        "recipes": recipes,
        "personal_places": personal_places,
        "map_places": [entry for entry in personal_places if entry["lat"] is not None],
        "has_gallery": "gallery" not in hidden
        and bool(video_id or photos or clips or recipes or personal_places),
    }


def places_of(person: Person, photos: list) -> list[dict]:
    """Every place in the life of a person, with what happened there.

    Used by the list of places and the personal map of section 10.
    """
    roles: dict[str, dict] = {}

    def add(place, role):
        if place is None:
            return
        entry = roles.setdefault(
            place.slug,
            {"slug": place.slug, "name": place.name, "lat": place.latitude, "lon": place.longitude, "roles": []},
        )
        if role not in entry["roles"]:
            entry["roles"].append(role)

    add(person.visible_birth_place, _("born"))
    for place in person.lived_in.all():
        add(place, _("lived"))
    if not person.is_deceased:
        add(person.lives_in, _("lives"))
    add(person.death_place, _("died"))
    add(person.resting_place, _("rests"))
    for photo in photos:
        add(photo.place, _("photos"))
    return list(roles.values())
