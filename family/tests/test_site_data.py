"""The data of the browser (data/family.js): how it is read from the database."""
from django.db import connection
from django.test.utils import CaptureQueriesContext

from access.models import SiteSettings
from family.models import ChildLink, Person, Photo, Place, Recipe, Union
from family.site_data import build_site_data

from .base import DemoFamilyTestCase


class QueryCountTests(DemoFamilyTestCase):
    def setUp(self):
        super().setUp()
        SiteSettings.get()  # the first call creates the row, with queries of its own

    def queries(self) -> int:
        with CaptureQueriesContext(connection) as captured:
            build_site_data()
        return len(captured)

    def add_family(self, number: int) -> None:
        """Two people with every kind of place, their union, a child, a photo and a recipe."""
        place = Place.objects.create(slug=f"place-{number}", name=f"Place {number}")
        parent, child = [
            Person.objects.create(
                given_name=f"{role}{number}",
                birth_place=place,
                death_place=place,
                resting_place=place,
                lives_in=place,
            )
            for role in ("Parent", "Child")
        ]
        parent.lived_in.set([place])
        child.lived_in.set([place])
        union = Union.objects.create(partner1=parent)
        ChildLink.objects.create(union=union, child=child)
        photo = Photo.objects.create(image=f"photos/{number}.png", place=place)
        photo.people.set([parent, child])
        Recipe.objects.create(slug=f"recipe-{number}", title=f"Recipe {number}", author=parent)

    def test_queries_do_not_grow_with_the_family(self):
        self.add_family(1)
        small = self.queries()

        for number in range(2, 12):
            self.add_family(number)

        self.assertEqual(self.queries(), small)
