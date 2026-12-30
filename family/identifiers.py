"""The identifier of a person: `name-surname-year`.

It is the address of the person's page and the name used in [[links]], so it
never changes after it is created.
"""
import hashlib
import re
import unicodedata
from collections.abc import Callable

_IDENTIFIER = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

MAX_LENGTH = 80  # the room for an identifier in the database

# Small words that are part of a surname but say little: "da Silva" -> "silva".
_PARTICLES = {"da", "de", "do", "das", "dos", "del", "la", "las", "los", "e", "y", "di", "van", "von"}


def is_valid_identifier(identifier: str) -> bool:
    """Lowercase letters and digits, in groups separated by single hyphens."""
    return bool(_IDENTIFIER.match(identifier or ""))


def digest_of(identifier: str) -> str:
    """What is kept of the identifier of a deleted person: not the name in it."""
    return hashlib.sha256(identifier.encode()).hexdigest()


def _plain_words(text: str) -> list[str]:
    """Lowercase words without accents: "Araçá Figueira" -> ["araca", "figueira"]."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii").lower()
    return re.findall(r"[a-z0-9]+", ascii_text)


def suggest_identifier(
    given_name: str,
    surname: str,
    year: int | None,
    is_taken: Callable[[str], bool],
) -> str:
    """Build a free identifier from the first name, first surname and birth year.

    With an unknown year a number takes its place: `maria-silva-1`. When the
    identifier already exists, a number is added at the end:
    `alvaro-figueira-1962-2`. A very long name is cut; the year and the number stay.
    """
    parts = _plain_words(given_name)[:1]
    surname_words = _plain_words(surname)
    meaningful = [word for word in surname_words if word not in _PARTICLES]
    parts += (meaningful or surname_words)[:1]
    base = "-".join(parts) or "person"

    def with_ending(ending: str) -> str:
        return base[: MAX_LENGTH - len(ending)].rstrip("-") + ending

    if year is None:
        number = 1
        while is_taken(with_ending(f"-{number}")):
            number += 1
        return with_ending(f"-{number}")

    candidate = with_ending(f"-{year}")
    number = 2
    while is_taken(candidate):
        candidate = with_ending(f"-{year}-{number}")
        number += 1
    return candidate
