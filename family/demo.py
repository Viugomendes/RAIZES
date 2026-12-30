"""Loads the invented family of demo/family.toml into the database.

The invented family is used for tests, examples and screenshots, so that the
real family's data is never needed to work on the site.
"""
import io
import math
import struct
import tomllib
import wave
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction

from access.models import Member

from . import demo_art
from .models import ChildLink, Clip, Person, Photo, Place, Recipe, RetiredIdentifier, Union

DEMO_FILE = Path(settings.BASE_DIR) / "demo" / "family.toml"

DEMO_YEAR = 2026  # the age of the living in their portraits
OLD_PHOTO_YEAR = 1970  # photos from before are drawn in sepia

# Fields of a person that point to a place (written as the place's slug).
PLACE_FIELDS = ("birth_place", "death_place", "resting_place", "lives_in")

# Keys of a union that list children, and the kind of link each one means.
CHILDREN_KEYS = {
    "children": ChildLink.Kind.BIOLOGICAL,
    "adoptive_children": ChildLink.Kind.ADOPTIVE,
    "foster_children": ChildLink.Kind.FOSTER,
}


def read_demo_file(path: Path = DEMO_FILE) -> dict:
    with open(path, "rb") as file:
        return tomllib.load(file)


def _save_valid(record, label: str):
    """Validate a record exactly like the admin does, then save it."""
    try:
        record.full_clean()
    except ValidationError as error:
        raise ValueError(f"{label}: {error}") from error
    record.save()
    return record


def _delete_family_data() -> None:
    """Erase every record and every media file of the database in use."""
    for person in Person.objects.exclude(photo=""):
        person.photo.delete(save=False)
    for photo in Photo.objects.all():
        photo.image.delete(save=False)
    for clip in Clip.objects.all():
        clip.file.delete(save=False)
    for recipe in Recipe.objects.exclude(photo=""):
        recipe.photo.delete(save=False)
    Union.objects.all().delete()  # also deletes the child links
    Recipe.objects.all().delete()
    Photo.objects.all().delete()
    Clip.objects.all().delete()
    Member.objects.all().delete()  # it protects its person
    Person.objects.all().delete()
    RetiredIdentifier.objects.all().delete()  # the invented family comes back the same
    Place.objects.all().delete()


def _look(person: Person, year: int | None = None) -> demo_art.Look:
    """How a person looks in a given year (without one: today, or at the end of their life)."""
    if year is None:
        year = int(person.death_date[:4]) if person.death_date else DEMO_YEAR
    born = int(person.birth_date[:4]) if person.birth_date else year - 40
    return demo_art.look_of(person.identifier, person.sex, year - born)


def draw_portrait(person: Person) -> bytes:
    return demo_art.portrait(_look(person))


def draw_scene(name: str, people: list[Person] = (), date: str = "") -> bytes:
    """An invented "photo" with those people, as they were on that date."""
    year = int(date[:4]) if date else None
    looks = tuple(_look(person, year) for person in people)
    return demo_art.scene(name, looks, old=year is not None and year < OLD_PHOTO_YEAR)


def make_tone(seconds: float = 2.0) -> bytes:
    """A short invented recording: a few soft notes (WAV)."""
    rate = 22050
    notes = [392.0, 440.0, 523.25, 440.0]
    frames = bytearray()
    total = int(rate * seconds)
    for index in range(total):
        note = notes[int(index / total * len(notes)) % len(notes)]
        envelope = min(1.0, index / 400, (total - index) / 400)
        value = int(9000 * envelope * math.sin(2 * math.pi * note * index / rate))
        frames += struct.pack("<h", value)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(bytes(frames))
    return buffer.getvalue()


@transaction.atomic
def load_demo_family(path: Path = DEMO_FILE) -> dict[str, int]:
    """Replace everything in the database with the invented family.

    The pictures and the recording are drawn on the spot, into the media
    folder in use. Returns how many records of each kind were created.
    """
    data = read_demo_file(path)
    _delete_family_data()

    places = {}
    for entry in data.get("places", []):
        places[entry["slug"]] = _save_valid(Place(**entry), f"place {entry['slug']}")

    people = {}
    for entry in data.get("people", []):
        entry = dict(entry)
        identifier = entry["identifier"]
        lived_in = entry.pop("lived_in", [])
        wants_portrait = entry.pop("portrait", False)
        for field in PLACE_FIELDS:
            if field in entry:
                entry[field] = places[entry[field]]
        person = _save_valid(Person(**entry), f"person {identifier}")
        person.lived_in.set([places[slug] for slug in lived_in])
        if wants_portrait:
            person.photo.save(f"{identifier}.png", ContentFile(draw_portrait(person)), save=True)
        people[identifier] = person

    unions = 0
    for entry in data.get("unions", []):
        entry = dict(entry)
        partner_ids = entry.pop("partners")
        children = {kind: entry.pop(key, []) for key, kind in CHILDREN_KEYS.items()}
        label = "union " + " + ".join(partner_ids)
        partners = [people[identifier] for identifier in partner_ids]
        union = _save_valid(
            Union(partner1=partners[0], partner2=partners[1] if len(partners) > 1 else None, **entry),
            label,
        )
        for kind, child_ids in children.items():
            for child_id in child_ids:
                _save_valid(ChildLink(union=union, child=people[child_id], kind=kind), f"{label}, child {child_id}")
        unions += 1

    photos = 0
    for entry in data.get("photos", []):
        entry = dict(entry)
        name = entry.pop("name")
        tagged = entry.pop("people", [])
        if "place" in entry:
            entry["place"] = places[entry["place"]]
        photo = Photo(**entry)
        picture = draw_scene(name, [people[identifier] for identifier in tagged], entry.get("date", ""))
        photo.image.save(f"{name}.png", ContentFile(picture), save=False)
        _save_valid(photo, f"photo {name}")
        photo.people.set([people[identifier] for identifier in tagged])
        photos += 1

    clips = 0
    for entry in data.get("clips", []):
        entry = dict(entry)
        name = entry.pop("name")
        tagged = entry.pop("people", [])
        clip = Clip(**entry)
        clip.file.save(f"{name}.wav", ContentFile(make_tone()), save=False)
        _save_valid(clip, f"clip {name}")
        clip.people.set([people[identifier] for identifier in tagged])
        clips += 1

    recipes = 0
    for entry in data.get("recipes", []):
        entry = dict(entry)
        author = entry.pop("author", None)
        recipe = Recipe(author=people[author] if author else None, **entry)
        recipe.photo.save(f"{entry['slug']}.png", ContentFile(draw_scene(entry["slug"])), save=False)
        _save_valid(recipe, f"recipe {entry['slug']}")
        recipes += 1

    return {
        "places": len(places),
        "people": len(people),
        "unions": unions,
        "photos": photos,
        "clips": clips,
        "recipes": recipes,
    }