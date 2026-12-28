"""Removes the hidden data of the recordings (GPS, phone model, dates, titles).

It works on the container (the "box" that holds the sound and the picture), and
never decodes or changes the sound and the picture themselves. The rule is
always the same: keep only the parts that are needed to play, by name, and empty
or drop everything else, known or not. A file that is damaged, or is not what
its extension says, is refused: nothing doubtful is ever published.

The limit: data that a camera writes inside the picture itself (the SEI messages
of H.264 and HEVC) or inside the sound stays there.

- mp4, m4a and webm: the hidden parts are filled with zeros where they are, so
  every address inside the file stays right;
- ogg, oga, opus (Vorbis and Opus): the same, for the comments;
- mp3: only the sound frames are copied; wav: only the format and the sound.

There is one file for each format, and `common.py` with what they share.
"""
import re
import struct

from .common import RecordingError
from .mp3 import clean_mp3
from .mp4 import clean_mp4
from .ogg import clean_ogg
from .wav import clean_wav
from .webm import clean_webm


def clean_recording(data: bytes, extension: str) -> bytes:
    """The same recording without its hidden data."""
    cleaner = CLEANERS.get(extension.lower())
    if cleaner is None:
        raise RecordingError(f"unknown format: {extension!r}")
    try:
        clean = bytes(cleaner(bytearray(data)))
    except (struct.error, IndexError) as error:
        raise RecordingError("damaged file") from error
    # In a damaged file, a wrong length can reach into the hidden data.
    if LEFTOVERS.search(clean):
        raise RecordingError("hidden data inside the sound or the picture")
    return clean


# How the hidden parts of each format begin. Long enough never to be there by chance.
LEFTOVERS = re.compile(
    rb"APETAGEX|LYRICSBEGIN|ID3[\x02-\x04]\0"  # mp3
    rb"|LIST.{4}INFO|bext..\0\0|<BWFXML|<\?xpacket"  # wav
    rb"|udta.{4}(?:\xa9|meta)|meta.{4,8}hdlr"  # mp4
    # webm: Tags, Attachments and Chapters, their size and their first element
    rb"|\x12\x54\xc3\x67.{1,8}\x73\x73|\x19\x41\xa4\x69.{1,8}\x61\xa7|\x10\x43\xa7\x70.{1,8}\x45\xb9",
    re.DOTALL,
)


CLEANERS = {
    "mp4": clean_mp4,
    "m4a": clean_mp4,
    "webm": clean_webm,
    "ogg": clean_ogg,
    "oga": clean_ogg,
    "opus": clean_ogg,  # the voice notes of WhatsApp
    "mp3": clean_mp3,
    "wav": clean_wav,
}
