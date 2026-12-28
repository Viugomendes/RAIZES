"""The family's data as the browser sees it (the file data/family.js).

The search, the mural and the maps run in the browser, without a server, so they read everything from this file. Only
what the pages already show goes into it: never notes for the owner, never
the original photos.

"New on the site" (`news`) has two sources. A site served by Django uses the
day each item was created. A static export uses the history of publications,
because the family only sees an item from the export that first had it.

It is a JavaScript file (not JSON) so that it also works when the exported
site is opened straight from the disk, where browsers refuse to "fetch" files.
"""
import datetime
import html
import json
import re
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from django.utils.html import strip_tags

from access.config import central_person_identifier

from .dates import PartialDate
from .graph import load_family_graph
from .images import AVATAR, LARGE, THUMB, variant_url
from .markup import LinkTargets, TextRenderer
from .models import TEXT_SECTIONS, Person, Photo, Place, Recipe, Union

NEWS_DAYS = 30  # "new on the site" shows what was first published in these days
_QUOTE_LINE = re.compile(r"^\s*>\s?(.*)$")
_LIST_NUMBER = re.compile(r"^\s*(\d+)\.")


def _date(value: PartialDate | None) -> list[int] | None:
    """[year] or [year, month, day]; None when unknown."""
    if value is None:
        return None
    if value.is_complete:
        return [value.year, value.month, value.day]
    return [value.year]


def _url(name: str, width: int) -> str:
    """Address of a photo copy, relative to the root of the site."""
    return variant_url(name, width).lstrip("/")


def _plain_text(text: str, renderer: TextRenderer, video_id: str | None) -> str:
    """The text as it reads on the page, without marks: links keep their words."""
    # "1962. ..." would become the first item of a list and lose its number.
    text = _LIST_NUMBER.sub(r"\1\\.", text)
    return " ".join(html.unescape(strip_tags(renderer.render(text, video_id).html)).split())


def _phrases(person: Person, renderer: TextRenderer) -> list[str]:
    """Quotes ("> ...") written in the texts of a person, as plain text."""
    found = []
    for key, _title in TEXT_SECTIONS:
        if key in settings.RAIZES_HIDDEN_SECTIONS:
            continue
        lines = []
        for line in getattr(person, key).splitlines() + [""]:
            match = _QUOTE_LINE.match(line)
            if match:
                lines.append(match[1].strip())
            elif lines:
                text = _plain_text(" ".join(lines), renderer, person.youtube_id)
                if text:
                    found.append(text)
                lines = []
    return found


# Items present in the first publication: they are the starting point, not news.
INITIAL = "initial"


def read_history() -> dict:
    """{"first_seen": {"person:lia-carvalho-1996": "2026-11-17" or "initial"},
    "publications": ["2026-11-17", ...]}"""
    path = Path(settings.RAIZES_HISTORY_FILE)
    try:
        stored = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (ValueError, OSError):
        stored = {}
    if "first_seen" not in stored:  # older format: a plain {key: date}
        stored = {"first_seen": stored, "publications": sorted(set(stored.values()))[:1]}
    stored.setdefault("publications", [])
    return stored


def _items() -> list[tuple[str, datetime.datetime]]:
    """(key, moment of creation) of every item that can be "new on the site"."""
    kinds = [
        ("person", Person, "identifier"),
        ("photo", Photo, "pk"),
        ("recipe", Recipe, "slug"),
    ]
    items = []
    for kind, model, field in kinds:
        items += [(f"{kind}:{ident}", created) for ident, created in model.objects.values_list(field, "created_at")]
    return items


def item_keys() -> list[str]:
    return [key for key, _created in _items()]


def update_history(today: datetime.date | None = None) -> None:
    """Record a publication: items never published before get today's date.

    In the very first publication everything is the starting point, so
    nothing is marked as new.
    """
    history = read_history()
    stamp = (today or datetime.date.today()).isoformat()
    first = not history["publications"]
    for key in item_keys():
        history["first_seen"].setdefault(key, INITIAL if first else stamp)
    history["publications"].append(stamp)
    path = Path(settings.RAIZES_HISTORY_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(history, indent=1, sort_keys=True), encoding="utf-8")


def _served_dates() -> dict[str, str]:
    """{key: day it was created}, for a site that Django serves.

    The day of the oldest item is left out: it is the starting point (the first
    day of filling in must not flood the board).
    """
    # The local day (TIME_ZONE): the database keeps the moment in UTC.
    days = {key: timezone.localtime(created).date() for key, created in _items()}
    start = min(days.values(), default=None)
    return {key: day.isoformat() for key, day in days.items() if day != start}


def _published_dates(today: datetime.date) -> dict[str, str]:
    """{key: day it was first exported}, for the static export."""
    history = read_history()
    dates = {}
    for key in item_keys():
        # Not published yet: new, unless nothing was ever published (then the
        # next publication is the starting point).
        unpublished = today.isoformat() if history["publications"] else INITIAL
        first = history["first_seen"].get(key, unpublished)
        if first != INITIAL:
            dates[key] = first
    return dates


def _places_to_hide(people, people_data: list[dict], photos: list[dict]) -> set[str]:
    """Hidden birth places that nothing else on the site uses: a city alone in
    the list, with nobody linked to it, would tell whose it is."""
    hidden = {person.birth_place.slug for person in people if person.hide_birth_details and person.birth_place}
    shown = {photo["place"] for photo in photos}
    for person in people_data:
        shown |= {person["birthPlace"], person["deathPlace"], person["restingPlace"], person["livesIn"]}
        shown |= set(person["livedIn"])
    return hidden - shown


def build_site_data(today: datetime.date | None = None, served: bool = False) -> dict:
    """`served`: asked from a site that Django serves, not written by an export."""
    today = today or (timezone.localdate() if served else datetime.date.today())
    graph = load_family_graph()
    # The places come with the people: one query each would make a big family slow.
    with_places = Person.objects.select_related("birth_place", "death_place", "resting_place", "lives_in")
    people = {person.identifier: person for person in with_places.prefetch_related("lived_in")}
    wanted_central = central_person_identifier()
    central = wanted_central if wanted_central in people else None

    photo_counts: dict[str, int] = {}
    photos = []
    for photo in Photo.objects.prefetch_related("people").select_related("place"):
        tagged = [person.identifier for person in photo.people.all()]
        for identifier in tagged:
            photo_counts[identifier] = photo_counts.get(identifier, 0) + 1
        photos.append(
            {
                "id": photo.pk,
                "thumb": _url(photo.image.name, THUMB),
                "large": _url(photo.image.name, LARGE),
                "date": _date(photo.taken),
                "caption": photo.caption,
                "people": tagged,
                "unknown": photo.has_unidentified_people,
                "place": photo.place.slug if photo.place else None,
            }
        )

    recipes = []
    recipe_counts: dict[str, int] = {}
    for recipe in Recipe.objects.select_related("author"):
        author = recipe.author.identifier if recipe.author else None
        if author:
            recipe_counts[author] = recipe_counts.get(author, 0) + 1
        recipes.append(
            {
                "slug": recipe.slug,
                "title": recipe.title,
                "author": author,
                "thumb": _url(recipe.photo.name, THUMB) if recipe.photo else "",
            }
        )

    places = {
        place.slug: {"name": place.name, "lat": place.latitude, "lon": place.longitude}
        for place in Place.objects.all()
    }

    targets = LinkTargets(
        people={identifier: person.full_name for identifier, person in people.items()},
        places={slug: place["name"] for slug, place in places.items()},
        recipes={recipe["slug"]: recipe["title"] for recipe in recipes},
    )
    renderer = TextRenderer(targets)
    people_data = []
    phrases = []
    for identifier in graph.people:  # ordered by birth, like the kinship rules
        person = people[identifier]
        people_data.append(
            {
                "id": identifier,
                "name": person.full_name,
                "given": person.given_name,
                "surname": person.surname,
                "nickname": person.nickname,
                "otherNames": person.other_names,
                "initials": person.initials,
                "years": person.years_display,
                "birth": _date(person.visible_birth),
                "birthApprox": person.birth_date_approximate,
                "death": _date(person.death),
                "deathApprox": person.death_date_approximate,
                "deceased": person.is_deceased,
                "occupation": person.occupation,
                "tags": person.tag_list,
                "birthPlace": person.visible_birth_place.slug if person.visible_birth_place else None,
                "deathPlace": person.death_place.slug if person.death_place_id else None,
                "restingPlace": person.resting_place.slug if person.resting_place_id else None,
                "livesIn": person.lives_in.slug if person.lives_in_id and not person.is_deceased else None,
                "livedIn": [place.slug for place in person.lived_in.all()],
                "avatar": _url(person.photo.name, AVATAR) if person.photo else "",
                "interview": bool(person.youtube_id),
                "photos": photo_counts.get(identifier, 0),
                "recipes": recipe_counts.get(identifier, 0),
            }
        )
        phrases += [{"text": text, "person": identifier} for text in _phrases(person, renderer)]

    for slug in _places_to_hide(people.values(), people_data, photos):
        del places[slug]

    stored_unions = {union.pk: union for union in Union.objects.all()}
    unions = []
    for record in graph.unions:
        union = stored_unions[record.id]
        unions.append(
            {
                "id": record.id,
                "partners": list(record.partners),
                "kind": union.kind,
                "start": _date(union.start),
                "end": _date(union.end),
                "ended": union.is_ended,
                "children": [list(child) for child in record.children],
            }
        )

    dates = _served_dates() if served else _published_dates(today)
    oldest = (today - datetime.timedelta(days=NEWS_DAYS)).isoformat()
    news = []
    for key, first in dates.items():
        if first >= oldest:
            kind, _colon, ident = key.partition(":")
            news.append({"type": kind, "key": ident, "date": first})
    news.sort(key=lambda item: (item["date"], item["type"], item["key"]), reverse=True)

    return {
        "central": central,
        "people": people_data,
        "unions": unions,
        "places": places,
        "photos": photos,
        "recipes": recipes,
        "phrases": phrases,
        "news": news,
        "newsDays": NEWS_DAYS,
    }


def site_data_script(today: datetime.date | None = None, served: bool = False) -> str:
    payload = json.dumps(build_site_data(today, served), ensure_ascii=False, separators=(",", ":"))
    # "</" cannot end a <script> early, and the file stays valid JavaScript.
    payload = payload.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return f"window.RAIZES_DATA = {payload};\n"
