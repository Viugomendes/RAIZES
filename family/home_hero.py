"""The top of the News page: the name of the family beside a drawn tree whose
leaves are portraits of the family."""
from access.config import central_person_identifier

from .models import Person, Photo, Recipe

# Centre and radius of each leaf that holds a portrait, in the drawing of
# _home_tree.html. The first one, in the middle, is for the
# central person, if there is a photo of them.
LEAVES = [
    (210, 118, 44),
    (118, 142, 34),
    (302, 142, 34),
    (150, 62, 30),
    (270, 60, 30),
    (64, 206, 27),
    (356, 206, 27),
]


def build_home_hero() -> dict:
    people = Person.objects.exclude(photo="").order_by("birth_date", "identifier")
    with_photo = dict(people.values_list("identifier", "photo"))
    central = with_photo.pop(central_person_identifier(), None)
    others = list(with_photo.values())
    # Spread over the generations, from the oldest to the youngest.
    room = len(LEAVES) - bool(central)
    chosen = [others[index * (len(others) - 1) // (room - 1)] for index in range(room)] if len(others) > room else others
    portraits = ([central] if central else []) + chosen
    leaves = [
        {"x": x, "y": y, "r": r, "left": x - r, "top": y - r, "size": 2 * r, "photo": photo}
        for (x, y, r), photo in zip(LEAVES, portraits + [None] * len(LEAVES))
    ]
    return {
        "leaves": leaves,
        "people": Person.objects.count(),
        "photos": Photo.objects.count(),
        "recipes": Recipe.objects.count(),
    }
