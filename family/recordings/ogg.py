"""ogg, oga and opus: pages, each with a checksum. The second packet of data holds
the comments: they are filled with spaces, and the checksum is made again."""
import zlib

from .common import RecordingError, empty_comments

_REVERSED = bytes(int(f"{number:08b}"[::-1], 2) for number in range(256))


def ogg_checksum(page) -> bytes:
    """The checksum of a page (its own 4 bytes count as zero).

    It is the one of zlib with every byte written backwards.
    """
    page = bytes(page[:22]) + bytes(4) + bytes(page[26:])
    value = zlib.crc32(page.translate(_REVERSED), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return value.to_bytes(4).translate(_REVERSED)


def clean_ogg(data):
    pages = []  # (start, start of the content, end)
    position = 0
    while position < len(data):
        if data[position : position + 5] != b"OggS\0":
            if pages and not any(data[position:]):
                del data[position:]  # only zeros until the end
                break
            raise RecordingError("not an ogg file")
        content = position + 27 + data[position + 26]
        stop = content + sum(data[position + 27 : content])
        if stop > len(data) or ogg_checksum(data[position:stop]) != data[position + 22 : position + 26]:
            raise RecordingError("damaged file")
        # Byte 5 says if a recording starts here: only one can be in the file.
        if data[position + 14 : position + 18] != data[14:18] or (pages and data[position + 5] & 2):
            raise RecordingError("more than one recording")
        pages.append((position, content, stop))
        position = stop
    if len(pages) < 3 or not data[pages[0][1] :].startswith((b"\x01vorbis", b"OpusHead")):
        raise RecordingError("unknown kind of sound")

    _start, content, stop = pages[0]
    length = 30  # Vorbis
    if data[content : content + 8] == b"OpusHead":
        # Byte 18: zero for one or two channels; otherwise a list with one byte for each.
        length = 21 + data[content + 9] if data[content + 18] else 19
    if stop - content != length:
        raise RecordingError("damaged file")

    # The comments start on the second page and may fill several (a cover picture).
    packet, touched = bytearray(), []
    for start, content, _stop in pages[1:]:
        length, size = 0, 255
        for size in data[start + 27 : content]:
            length += size
            if size < 255:
                break
        packet += data[content : content + length]
        touched.append((start, content, length))
        if size < 255:
            break
    else:
        raise RecordingError("damaged file")
    packet = empty_comments(packet)
    ends = {start: stop for start, _content, stop in pages}
    done = 0
    for start, content, length in touched:
        data[content : content + length] = packet[done : done + length]
        done += length
        data[start + 22 : start + 26] = ogg_checksum(data[start : ends[start]])
    return data
