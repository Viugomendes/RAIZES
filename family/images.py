"""Clean copies of the photos and recordings, the only ones that reach the site.

The original files stay in the media folder. Recordings are copied without
their hidden data (see recordings/). For the photos, the site uses JPEG
copies of a few fixed widths, made with Pillow:

- turned upright when the camera stored the photo sideways;
- without the hidden data of the file (camera model, date, GPS position);
- never larger than the original.

Copies are kept in a cache folder, so each one is made only once, and are
made again when the original changes.
"""
import hashlib
import os
import tempfile
from pathlib import Path, PurePosixPath

from django.apps import apps
from django.conf import settings
from django.db.models import FileField, ImageField
from PIL import Image, ImageOps, UnidentifiedImageError

from .recordings import RecordingError, clean_recording

TREE = 128  # round photo inside the circles of the tree
AVATAR = 320  # main photo of a person
THUMB = 480  # gallery thumbnails, search results
LARGE = 1600  # a photo opened on its own
WIDTHS = (TREE, AVATAR, THUMB, LARGE)

URL_PREFIX = "v"  # /media/v/<width>/<original name>.jpg
QUALITY = 82
CACHE_VERSION = 2  # 2: JPEG comments are removed too
CLEAN_FOLDER = "clips"  # of the cache, beside one folder for each width
RECORDING_VERSION = 3  # raised whenever a copy could come out different


class VariantError(Exception):
    """The copy cannot be made (unknown width, missing file, not an image...)."""


def variant_url(name: str, width: int) -> str:
    """Address of the copy of a media file, or "" when there is no file."""
    if not name:
        return ""
    return f"{settings.MEDIA_URL}{URL_PREFIX}/{width}/{name}.jpg"


def media_fields(kind=FileField) -> list:
    """(model, field name) of every field of the family that holds a file."""
    return [
        (model, field.name)
        for model in apps.get_app_config("family").get_models()
        for field in model._meta.get_fields()
        if isinstance(field, kind)
    ]


def is_known_image(name: str) -> bool:
    """True when the database uses this image (one query for all the fields)."""
    first, *others = (
        model.objects.filter(**{field: name}).order_by().values("pk")
        for model, field in media_fields(ImageField)
    )
    return first.union(*others).exists()


def _original(name: str) -> Path:
    relative = PurePosixPath(name)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise VariantError(f"invalid file name: {name!r}")
    root = Path(settings.MEDIA_ROOT).resolve()
    path = (root / relative).resolve()
    if root not in path.parents or not path.is_file():
        raise VariantError(f"no such file: {name!r}")
    return path


def _key(version: int, name: str, original: Path) -> str:
    """The name of a copy. It changes when the original changes, so a stale copy
    is never used, and with the version, when the way copies are made changes."""
    stat = original.stat()
    return hashlib.sha256(
        f"{version}|{name}|{stat.st_size}|{stat.st_mtime_ns}".encode()
    ).hexdigest()[:20]


def _variant_file(name: str, original: Path, width: int) -> Path:
    return Path(f"{width}") / f"{_key(CACHE_VERSION, name, original)}.jpg"


def _clean_file(name: str, original: Path) -> Path:
    return Path(CLEAN_FOLDER) / f"{_key(RECORDING_VERSION, name, original)}{original.suffix.lower()}"


def copies_of(name: str) -> set[Path]:
    """Every copy of this file that may be in the cache folder, relative to it.

    Empty when the original is missing: the copies are named after it.
    """
    try:
        original = _original(name)
    except VariantError:
        return set()
    return {_clean_file(name, original), *(_variant_file(name, original, width) for width in WIDTHS)}


def _put_in_cache(cached: Path, write) -> None:
    """Write a copy with `write(temporary_path)` and give it its final name.

    Each request writes its own temporary file: two visitors can ask for the
    same new copy at the same moment.
    """
    cached.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(suffix=".tmp", dir=cached.parent)
    os.close(handle)
    temporary = Path(name)
    try:
        write(temporary)
        try:
            os.rename(temporary, cached)
        except OSError:
            # Windows refuses when the copy is already there: it is the same one.
            if not cached.is_file():
                raise
    finally:
        temporary.unlink(missing_ok=True)


def make_variant(name: str, width: int) -> Path:
    """Make (or reuse) the copy of `name` at `width` and return its path."""
    if width not in WIDTHS:
        raise VariantError(f"unknown width: {width}")
    original = _original(name)
    cached = Path(settings.RAIZES_CACHE_DIR) / _variant_file(name, original, width)
    if cached.is_file():
        return cached

    try:
        with Image.open(original) as image:
            image = ImageOps.exif_transpose(image)
            if image.mode in ("RGBA", "LA", "P"):
                image = image.convert("RGBA")
                background = Image.new("RGB", image.size, (255, 255, 255))
                background.paste(image, mask=image.getchannel("A"))
                image = background
            else:
                image = image.convert("RGB")
            image.thumbnail((width, width), Image.Resampling.LANCZOS)
            # Nothing of the original file goes with the copy: no EXIF, no XMP,
            # no comments (Pillow would copy a JPEG comment otherwise).
            image.info = {}
            # No "exif" argument: the copy carries none of the original's data.
            _put_in_cache(
                cached,
                lambda temporary: image.save(
                    temporary, format="JPEG", quality=QUALITY, optimize=True, progressive=True
                ),
            )
    except (UnidentifiedImageError, OSError) as error:
        raise VariantError(f"not an image: {name!r}") from error
    return cached


def make_clean_copy(name: str) -> Path:
    """Make (or reuse) the copy of a recording without its hidden data."""
    original = _original(name)
    extension = original.suffix.lower()
    cached = Path(settings.RAIZES_CACHE_DIR) / _clean_file(name, original)
    if cached.is_file():
        return cached
    try:
        content = clean_recording(original.read_bytes(), extension[1:])
        _put_in_cache(cached, lambda temporary: temporary.write_bytes(content))
    except (RecordingError, OSError) as error:
        raise VariantError(f"the recording cannot be cleaned: {name!r}") from error
    return cached


def parse_variant_path(path: str) -> tuple[int, str] | None:
    """Read "<width>/<name>.jpg" (the end of a copy's address)."""
    width, _slash, rest = path.partition("/")
    if not width.isdigit() or not rest.endswith(".jpg"):
        return None
    return int(width), rest[: -len(".jpg")]
