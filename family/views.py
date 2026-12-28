"""The pages: each function gathers the data and fills a template."""
import logging
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, render

from access.middleware import is_exporting

from .home_hero import build_home_hero
from .images import VariantError, is_known_image, make_clean_copy, make_variant, parse_variant_path
from .markup import LinkTargets, render_text
from .models import CLIP_TYPES, Clip, Person, Photo, Recipe
from .person_page import build_person_page
from .ranges import file_response
from .site_data import site_data_script
from .strings import map_strings, mural_strings, search_strings, tree_strings
from .tree_page import build_tree_page

logger = logging.getLogger(__name__)


def home(request):
    """1 · News: the automatic mural, calculated in the browser every day."""
    return render(
        request,
        "family/home.html",
        {
            "nav": "home",
            "strings": mural_strings(),
            "has_people": Person.objects.exists(),
            "hero": build_home_hero(),
            "who_count": Photo.objects.filter(has_unidentified_people=True).count(),
        },
    )


def tree(request):
    context = build_tree_page()
    context["nav"] = "tree"
    context["mode"] = "tree"
    context["strings"] = tree_strings()
    return render(request, "family/tree.html", context)


def family_map(request):
    return render(
        request,
        "family/map.html",
        {"nav": "tree", "mode": "map", "strings": map_strings()},
    )


def search(request):
    return render(request, "family/search.html", {"nav": "search", "strings": search_strings()})


def person_detail(request, identifier):
    person = get_object_or_404(
        Person.objects.select_related("birth_place", "death_place", "resting_place", "lives_in"),
        identifier=identifier,
    )
    member = getattr(request, "member", None)
    context = build_person_page(person, viewer=member.person if member else None)
    return render(request, "family/person_detail.html", context)


def recipe_detail(request, slug):
    recipe = get_object_or_404(Recipe.objects.select_related("author"), slug=slug)
    text = render_text(recipe.text, LinkTargets.from_database()).html
    return render(request, "family/recipe_detail.html", {"recipe": recipe, "text": text})


def who_is_this(request):
    photos = Photo.objects.filter(has_unidentified_people=True).prefetch_related("people")
    return render(request, "family/who.html", {"photos": photos})


def family_data(request):
    # The same view writes the export and serves the site; "new" differs.
    script = site_data_script(served=not is_exporting())
    return HttpResponse(script, content_type="text/javascript; charset=utf-8")


def media_variant(request, path):
    """A smaller copy of a photo, made on request: only of photos the database
    uses, so a deleted one is no longer seen at its old address."""
    parsed = parse_variant_path(path)
    if parsed is None or not is_known_image(parsed[1]):
        raise Http404
    try:
        file = make_variant(parsed[1], parsed[0])
    except VariantError:
        raise Http404 from None
    return FileResponse(open(file, "rb"), content_type="image/jpeg")


def media_clip(request, path):
    """A clip without its hidden data: only a file of the clips folder that the
    database knows.

    Never django.views.static.serve: it would turn "clips/../people/x.png" into
    the original photo, with its hidden data.
    """
    if any(part in ("", ".", "..") or "\\" in part for part in path.split("/")):
        raise Http404
    if not Clip.objects.filter(file=path).exists():
        raise Http404
    media_root = Path(settings.MEDIA_ROOT)
    file = (media_root / path).resolve()
    if (media_root / "clips").resolve() not in file.parents or not file.is_file():
        raise Http404
    try:
        copy = make_clean_copy(path)
    except VariantError as error:
        # The visitor sees nothing; the owner sees it here and in the panel.
        logger.error("Recording not served: %s", error)
        raise Http404 from None
    return file_response(request, copy, CLIP_TYPES[copy.suffix[1:]])
