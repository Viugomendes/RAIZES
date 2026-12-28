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
"""
import re
import struct
import zlib
from bisect import bisect_right


class RecordingError(ValueError):
    """The recording cannot be cleaned, so it must not be published."""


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


# --- mp4 and m4a: boxes inside boxes, each with its size and a name of 4 letters

# The boxes that stay, for each box that holds others.
MP4_KEEP = {
    b"file": {b"ftyp", b"styp", b"moov", b"moof", b"mdat", b"sidx", b"mfra"},
    b"moov": {b"mvhd", b"trak", b"mvex"},
    b"trak": {b"tkhd", b"edts", b"mdia"},
    b"edts": {b"elst"},
    b"mdia": {b"mdhd", b"hdlr", b"minf"},
    b"minf": {b"vmhd", b"smhd", b"dinf", b"stbl"},
    b"dinf": {b"dref"},
    b"stbl": {
        b"stsd", b"stts", b"ctts", b"cslg", b"stss", b"stps", b"stsc", b"stsz",
        b"stz2", b"stco", b"co64", b"sdtp", b"sbgp", b"sgpd",
    },
    b"mvex": {b"mehd", b"trex"},
    b"moof": {b"mfhd", b"traf"},
    b"traf": {b"tfhd", b"tfdt", b"trun", b"sdtp", b"sbgp", b"sgpd"},
    # The settings of the decoder, inside the description of each track.
    b"codec": {
        b"avcC", b"hvcC", b"av1C", b"vpcC", b"dvcC", b"dvvC", b"d263", b"esds", b"dOps",
        b"dfLa", b"alac", b"dac3", b"dec3", b"damr", b"wave", b"chan", b"colr", b"pasp",
        b"clap", b"btrt", b"fiel", b"mdcv", b"clli", b"st3d", b"sv3d", b"vexu", b"hfov",
    },
}
MP4_VIDEO = {b"avc1", b"avc3", b"hvc1", b"hev1", b"dvh1", b"dvhe", b"av01", b"vp08", b"vp09", b"mp4v", b"s263"}
MP4_AUDIO = {b"mp4a", b"Opus", b"fLaC", b"alac", b"ac-3", b"ec-3", b"samr", b"sawb", b".mp3"}
# Extra tracks no browser plays (cover pictures, the iPhone's spatial sound).
MP4_UNUSED = {b"jpeg", b"mjpa", b"mjpb", b"png ", b"apac"}


def _boxes(data, start, end):
    """(name, start, start of the content, end) of each box."""
    while start < end:
        if end - start < 8 and not any(data[start:end]):
            return  # QuickTime may end a list with zeros
        size, name = struct.unpack_from(">I4s", data, start)
        content = start + 8
        if size == 1:
            (size,) = struct.unpack_from(">Q", data, content)
            content += 8
        elif size == 0:  # until the end
            size = end - start
        stop = start + size
        if not content <= stop <= end:
            raise RecordingError("damaged file")
        yield name, start, content, stop
        start = stop


def _zero(data, start, stop):
    if not start <= stop <= len(data):
        raise RecordingError("damaged file")
    data[start:stop] = bytes(stop - start)


def _free(data, start, content, stop):
    """Turn a box into an empty one of the same size."""
    data[start + 4 : start + 8] = b"free"
    _zero(data, content, stop)


def _size_needed(data, name, content):
    """How long the numbers of a box are, or None for the boxes not listed here."""
    newer = data[content] == 1  # version 1 has longer dates
    fixed = {
        b"mvhd": (100, 112), b"tkhd": (84, 96), b"mdhd": (24, 36),
        b"vmhd": (12, 12), b"smhd": (8, 8), b"trex": (24, 24),
    }
    if name in fixed:
        return fixed[name][newer]
    if name == b"stsz":
        same_size, count = _numbers(data, content, 4, 4, 2)
        return 12 if same_size else 12 + 4 * count
    # Lists: how many bytes each line has.
    lines = {
        b"stts": 8, b"ctts": 8, b"stsc": 12, b"stss": 4, b"stps": 4, b"stco": 4, b"co64": 8,
        b"elst": 20 if newer else 12,
    }
    if name in lines:
        return 8 + lines[name] * _numbers(data, content, 4, 4, 1)[0]
    return None


def _clean_boxes(data, start, end, parent):
    """Empty what is not on the list; give (name, content, end) of what is left."""
    left = []
    for name, first, content, stop in _boxes(data, start, end):
        if name not in MP4_KEEP[parent]:
            _free(data, first, content, stop)
        elif name in MP4_KEEP:
            left += _clean_boxes(data, content, stop, name)
        else:
            if name in (b"mvhd", b"tkhd", b"mdhd"):  # when it was created and changed
                _zero(data, content + 4, content + (20 if data[content] == 1 else 12))
            elif name == b"hdlr":  # the name of the track
                _zero(data, content + 12, stop)
            elif name == b"dref":  # the address of another file
                for _name, _first, entry, entry_stop in _boxes(data, content + 8, stop):
                    _zero(data, entry + 4, entry_stop)
            needed = _size_needed(data, name, content)
            if needed is not None:  # nothing may be written after the numbers
                _zero(data, content + needed, stop)
            left.append((name, content, stop))
    return left


def _clean_descriptions(data, content, stop, codecs):
    """Clean the description of a track. False when no browser plays the track."""
    entries = list(_boxes(data, content + 8, stop))
    names = {name for name, *_rest in entries}
    if names & MP4_UNUSED:
        return False
    if not names or names - codecs:
        raise RecordingError("unknown kind of sound or picture")
    for _name, _first, entry, entry_stop in entries:
        _zero(data, entry + 12, entry + 16)  # the maker
        if codecs is MP4_VIDEO:
            _zero(data, entry + 42, entry + 74)  # the name of the encoder
            settings = entry + 78
        else:
            (version,) = struct.unpack_from(">H", data, entry + 8)
            settings = entry + 28
            if data[content] == 0:  # QuickTime puts more numbers here
                settings += {1: 16, 2: 36}.get(version, 0)
        if settings > entry_stop:
            raise RecordingError("damaged file")
        if entry_stop - settings < 8:  # QuickTime may end the list with a zero
            _zero(data, settings, entry_stop)
            continue
        for name, first, inner, inner_stop in _boxes(data, settings, entry_stop):
            if name not in MP4_KEEP[b"codec"]:
                _free(data, first, inner, inner_stop)
    return True


def _numbers(data, content, start, size, count):
    """`count` numbers of `size` bytes, `start` bytes after the content begins."""
    letter = {1: "B", 2: "H", 4: "I", 8: "Q"}[size]
    return struct.unpack_from(f">{count}{letter}", data, content + start)


def _track_pieces(data, tables):
    """Where the sound or picture of a track is: (start, end) of each piece."""
    if b"stsz" in tables:
        same_size, count = _numbers(data, tables[b"stsz"], 4, 4, 2)
        if same_size == 1:  # old QuickTime sound, whose real size is elsewhere
            raise RecordingError("unknown kind of sound")
        sizes = () if same_size else _numbers(data, tables[b"stsz"], 12, 4, count)
    elif b"stz2" in tables:
        same_size = 0
        bits, count = _numbers(data, tables[b"stz2"], 4, 4, 2)
        if bits not in (8, 16):
            raise RecordingError("unknown table of sizes")
        sizes = _numbers(data, tables[b"stz2"], 12, bits // 8, count)
    else:
        raise RecordingError("damaged file")
    width, table = (8, b"co64") if b"co64" in tables else (4, b"stco")
    if table not in tables or b"stsc" not in tables:
        raise RecordingError("damaged file")
    total = count
    (count,) = _numbers(data, tables[table], 4, 4, 1)
    starts = _numbers(data, tables[table], 8, width, count)
    (count,) = _numbers(data, tables[b"stsc"], 4, 4, 1)
    runs = _numbers(data, tables[b"stsc"], 8, 4, count * 3)
    per_piece = dict(zip(runs[0::3], runs[1::3]))  # from this piece on: samples in each

    pieces, sample, samples = [], 0, 0
    for number, start in enumerate(starts, 1):
        samples = per_piece.get(number, samples)
        # The last piece may promise more samples than there are.
        samples_here = min(samples, total - sample)
        length = same_size * samples_here or sum(sizes[sample : sample + samples_here])
        sample += samples_here
        pieces.append((start, start + length))
    return pieces


def _clean_track(data, first, content, stop):
    """Clean one track. (number, pieces), or None when it is not sound or picture.

    A phone writes the GPS position along the video in a track of its own.
    """
    left = _clean_boxes(data, content, stop, b"trak")
    tables = {name: start for name, start, _end in left}
    ends = {name: end for name, _start, end in left}
    if not {b"tkhd", b"hdlr", b"stsd"} <= tables.keys():
        raise RecordingError("damaged file")
    handler = bytes(data[tables[b"hdlr"] + 8 : tables[b"hdlr"] + 12])
    codecs = {b"vide": MP4_VIDEO, b"soun": MP4_AUDIO}.get(handler)
    if codecs is None or not _clean_descriptions(data, tables[b"stsd"], ends[b"stsd"], codecs):
        _free(data, first, content, stop)
        return None
    header = tables[b"tkhd"]
    (number,) = _numbers(data, header, 20 if data[header] == 1 else 12, 4, 1)
    return number, _track_pieces(data, tables)


def _fragment_pieces(data, first, content, stop, tracks, usual_sizes):
    """The same as _track_pieces, for a video written in fragments (moof)."""
    pieces = []
    end = first
    for name, _start, inner, inner_stop in _boxes(data, content, stop):
        if name != b"traf":
            continue
        boxes = _clean_boxes(data, inner, inner_stop, b"traf")
        head = next((start for kind, start, _end in boxes if kind == b"tfhd"), None)
        if head is None:
            raise RecordingError("damaged file")
        flags, number = _numbers(data, head, 0, 4, 2)
        flags &= 0xFFFFFF
        position = head + 8
        base = first if flags & 0x20000 else end
        if flags & 0x1:
            (base,) = struct.unpack_from(">Q", data, position)
            position += 8
        position += 4 * bool(flags & 0x2) + 4 * bool(flags & 0x8)
        usual_size = usual_sizes.get(number, 0)
        if flags & 0x10:
            (usual_size,) = struct.unpack_from(">I", data, position)
        end = base
        for kind, run, run_end in boxes:
            if kind != b"trun":
                continue
            flags, count = _numbers(data, run, 0, 4, 2)
            flags &= 0xFFFFFF
            position = run + 8
            if flags & 0x1:
                end = base + struct.unpack_from(">i", data, position)[0]
                position += 4
            position += 4 * bool(flags & 0x4)
            start = end
            fields = [flag for flag in (0x100, 0x200, 0x400, 0x800) if flags & flag]
            if position + 4 * count * len(fields) > run_end:
                raise RecordingError("damaged file")
            if 0x200 in fields:
                table = struct.unpack_from(f">{count * len(fields)}I", data, position)
                end += sum(table[fields.index(0x200) :: len(fields)])
            else:
                end += count * usual_size
            if number in tracks:
                pieces.append((start, end))
    return pieces


def _clean_mp4(data):
    top = list(_boxes(data, 0, len(data)))
    if not top or top[0][0] != b"ftyp":
        raise RecordingError("not an mp4 file")
    for name, first, content, stop in top:
        if name not in MP4_KEEP[b"file"]:
            _free(data, first, content, stop)

    tracks, pieces, usual_sizes = set(), [], {}
    for name, _first, content, stop in top:
        if name != b"moov":
            continue
        for kind, *box in list(_boxes(data, content, stop)):
            if kind == b"trak" and (track := _clean_track(data, *box)):
                tracks.add(track[0])
                pieces += track[1]
        for kind, start, _end in _clean_boxes(data, content, stop, b"moov"):
            if kind == b"trex":
                number, _description, _duration, size = _numbers(data, start, 4, 4, 4)
                usual_sizes[number] = size
    if not tracks:
        raise RecordingError("no sound and no picture")
    for name, first, content, stop in top:
        if name == b"moof":
            _clean_boxes(data, content, stop, b"moof")
            pieces += _fragment_pieces(data, first, content, stop, tracks, usual_sizes)

    # Only the pieces of the tracks that stay are kept in the media itself:
    # the positions of a GPS track, for example, are written among them.
    media = [(content, stop) for name, _first, content, stop in top if name == b"mdat"]
    starts = [content for content, _stop in media]
    if sum(stop - start for start, stop in pieces) > len(data):
        raise RecordingError("damaged file")  # the same bytes many times
    kept = bytearray(len(data))
    for start, stop in pieces:
        if start == stop:
            continue
        place = bisect_right(starts, start) - 1
        if place < 0 or stop > media[place][1]:
            raise RecordingError("damaged file")
        kept[start:stop] = data[start:stop]
    if not any(start < stop for start, stop in pieces):
        raise RecordingError("no sound and no picture")
    for content, stop in media:
        data[content:stop] = kept[content:stop]
    return data


# --- webm: elements inside elements, each with a number and a size

EBML, SEGMENT, CLUSTER, TRACKS, INFO = 0x1A45DFA3, 0x18538067, 0x1F43B675, 0x1654AE6B, 0x1549A966
SEEK_HEAD, CUES, TAGS, CHAPTERS, ATTACHMENTS = 0x114D9B74, 0x1C53BB6B, 0x1254C367, 0x1043A770, 0x1941A469
TRACK, BLOCK_GROUP, BLOCK, SIMPLE_BLOCK = 0xAE, 0xA0, 0xA1, 0xA3
MUXER, WRITER = 0x4D80, 0x5741  # required, so they stay but empty
TRACK_NUMBER, TRACK_TYPE, CODEC, CODEC_DATA = 0xD7, 0x83, 0x86, 0x63A2
WEBM_KEEP = {
    EBML: {0x4286, 0x42F7, 0x42F2, 0x42F3, 0x4282, 0x4287, 0x4285},
    SEGMENT: {SEEK_HEAD, INFO, TRACKS, CLUSTER, CUES},
    INFO: {0x2AD7B1, 0x4489, MUXER, WRITER},
    TRACKS: {TRACK},
    # Number, UID, type, flags, durations, language, codec, delays, video, audio.
    TRACK: {
        TRACK_NUMBER, 0x73C5, TRACK_TYPE, 0xB9, 0x88, 0x55AA, 0x9C, 0x23E383, 0x22B59C,
        CODEC, CODEC_DATA, 0x56AA, 0x56BB, 0xE0, 0xE1,
    },
    CLUSTER: {0xE7, 0xA7, 0xAB, SIMPLE_BLOCK, BLOCK_GROUP},
    BLOCK_GROUP: {BLOCK, 0x9B, 0xFA, 0xFB, 0x75A2},
}
WEBM_CODECS = {b"V_VP8", b"V_VP9", b"V_AV1", b"V_MPEG4/ISO/AVC", b"A_OPUS", b"A_VORBIS"}


def _vint(data, position, longest):
    """A number of variable length: (bytes used, with the length mark, without it)."""
    length = 9 - data[position].bit_length()
    if length > longest:
        raise RecordingError("damaged file")
    raw = data[position : position + length]
    if len(raw) < length:
        raise RecordingError("damaged file")
    value = int.from_bytes(raw)
    return length, value, value & ((1 << 7 * length) - 1)


def _elements(data, start, end):
    """(number, start, start of the content, end) of each element."""
    while start < end:
        used, number, _value = _vint(data, start, 4)
        length, _marked, size = _vint(data, start + used, 8)
        content = start + used + length
        if size == (1 << 7 * length) - 1:  # unknown: written live, while recording
            stop = _open_end(data, number, content, end)
        else:
            stop = content + size
        if not content <= stop <= end:
            raise RecordingError("damaged file")
        yield number, start, content, stop
        start = stop


def _open_end(data, number, content, end):
    if number == SEGMENT:
        return end
    if number != CLUSTER:
        raise RecordingError("damaged file")
    others = WEBM_KEEP[SEGMENT] | {TAGS, CHAPTERS, ATTACHMENTS}
    while content < end and _vint(data, content, 4)[1] not in others:
        *_rest, content = next(_elements(data, content, end))
    return content


def _void(data, start, stop):
    """Turn an element into an empty one ("Void") of the same size."""
    length = stop - start
    _zero(data, start, stop)
    data[start] = 0xEC
    if length < 129:
        data[start + 1] = 0x80 | (length - 2)
    else:
        data[start + 1 : start + 9] = (1 << 56 | (length - 9)).to_bytes(8)


def _clean_elements(data, start, stop, parent):
    """Empty what is not on the list; give (number, start, content, end) of the rest."""
    left = []
    for element in list(_elements(data, start, stop)):
        number, first, content, end = element
        if number not in WEBM_KEEP[parent]:
            _void(data, first, end)
            continue
        if number in (MUXER, WRITER):
            _zero(data, content, end)
        left.append(element)
    return left


def _clean_webm_track(data, content, stop):
    """The number of the track, or None when it is not sound or picture."""
    parts = {number: (start, end) for number, _first, start, end in _clean_elements(data, content, stop, TRACK)}
    if not {TRACK_NUMBER, TRACK_TYPE, CODEC} <= parts.keys():
        raise RecordingError("damaged file")
    values = {number: bytes(data[start:end]) for number, (start, end) in parts.items()}
    if int.from_bytes(values[TRACK_TYPE]) not in (1, 2):
        return None
    codec = values[CODEC].rstrip(b"\0")
    if codec not in WEBM_CODECS:
        raise RecordingError("unknown kind of sound or picture")
    if codec == b"A_VORBIS":
        # Three packets together: how many (less one), the two first sizes, the packets.
        start, end = parts.get(CODEC_DATA, (0, 0))
        packed = data[start:end]
        if packed[:1] != b"\x02":
            raise RecordingError("damaged file")
        sizes, position = [], 1
        for _packet in range(2):
            size = 0
            while packed[position] == 255:
                size, position = size + 255, position + 1
            sizes.append(size + packed[position])
            position += 1
        comments = start + position + sizes[0]
        if comments + sizes[1] > end:
            raise RecordingError("damaged file")
        data[comments : comments + sizes[1]] = _empty_comments(data[comments : comments + sizes[1]])
    return int.from_bytes(values[TRACK_NUMBER])


def _clean_webm(data):
    top = list(_elements(data, 0, len(data)))
    if [number for number, *_rest in top[:2]] != [EBML, SEGMENT]:
        raise RecordingError("not a webm file")
    for _number, first, _content, stop in top[2:]:
        _void(data, first, stop)
    _clean_elements(data, *top[0][2:], EBML)
    parts = _clean_elements(data, *top[1][2:], SEGMENT)

    tracks = set()
    for number, _first, content, stop in parts:
        if number == INFO:
            _clean_elements(data, content, stop, INFO)
        elif number == TRACKS:
            for _number, first, start, end in _clean_elements(data, content, stop, TRACKS):
                track = _clean_webm_track(data, start, end)
                if track is None:
                    _void(data, first, end)
                else:
                    tracks.add(track)
    if not tracks:
        raise RecordingError("no sound and no picture")

    blocks = 0
    for number, _first, content, stop in parts:
        if number != CLUSTER:
            continue
        for kind, first, start, end in _clean_elements(data, content, stop, CLUSTER):
            if kind == BLOCK_GROUP:
                inside = _clean_elements(data, start, end, BLOCK_GROUP)
                found = [start for name, _first, start, _end in inside if name == BLOCK]
                if len(found) != 1:
                    raise RecordingError("damaged file")
                start = found[0]
            elif kind != SIMPLE_BLOCK:
                continue
            if _vint(data, start, 8)[2] in tracks:
                blocks += 1
            else:
                _void(data, first, end)
    if not blocks:
        raise RecordingError("no sound and no picture")
    return data


# --- ogg: pages, each with a checksum; the second packet holds the comments

_REVERSED = bytes(int(f"{number:08b}"[::-1], 2) for number in range(256))


def _ogg_checksum(page) -> bytes:
    """The checksum of a page (its own 4 bytes count as zero).

    It is the one of zlib with every byte written backwards.
    """
    page = bytes(page[:22]) + bytes(4) + bytes(page[26:])
    value = zlib.crc32(page.translate(_REVERSED), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return value.to_bytes(4).translate(_REVERSED)


def _empty_comments(packet) -> bytes:
    """A packet of comments of the same size, with only spaces inside."""
    for start, end in ((b"\x03vorbis", b"\x01"), (b"OpusTags", b"")):
        spaces = len(packet) - len(start) - 8 - len(end)
        if packet.startswith(start) and spaces >= 0:
            return start + struct.pack("<I", spaces) + b" " * spaces + bytes(4) + end
    raise RecordingError("unknown kind of sound")


def _clean_ogg(data):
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
        if stop > len(data) or _ogg_checksum(data[position:stop]) != data[position + 22 : position + 26]:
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
    packet = _empty_comments(packet)
    ends = {start: stop for start, _content, stop in pages}
    done = 0
    for start, content, length in touched:
        data[content : content + length] = packet[done : done + length]
        done += length
        data[start + 22 : start + 26] = _ogg_checksum(data[start : ends[start]])
    return data


# --- mp3: small frames of sound, with labels (ID3, APE...) before and after them

MP3_RATES = (44100, 48000, 32000)
MP3_KBITS = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
MP3_KBITS_2 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
# How a frame can start: the only places worth looking at.
MP3_START = re.compile(rb"\xff[\xe2\xe3\xf2\xf3\xfa\xfb][\x10-\xef]")
MP3_MAX_TRIES = 100_000  # noise has a few thousand false starts, never so many
MP3_LABEL = re.compile(rb"TAG|APETAGEX|LYRICSBEGIN|ID3")


def _mp3_frame(data, start):
    """(end, kind) of the frame that starts here, or None. A frame that was cut
    says the end it should have."""
    if start + 4 > len(data) or data[start] != 0xFF or data[start + 1] & 0xE6 != 0xE2:
        return None
    version = data[start + 1] >> 3 & 3  # 3: MPEG 1; 2: MPEG 2; 0: MPEG 2.5
    bits, rate = data[start + 2] >> 4, data[start + 2] >> 2 & 3
    if version == 1 or bits in (0, 15) or rate == 3:
        return None
    kbits = (MP3_KBITS if version == 3 else MP3_KBITS_2)[bits]
    hertz = MP3_RATES[rate] // {3: 1, 2: 2, 0: 4}[version]
    length = (144 if version == 3 else 72) * kbits * 1000 // hertz + (data[start + 2] >> 1 & 1)
    return start + length, (version, rate)


def _mp3_is_whole(data, start, end, kind, zeros):
    """False for a frame that was cut: its length would reach into what follows,
    for example a label with the title and the place. `zeros`: from where on the
    file has only zeros, which some programs leave at the end."""
    if (following := _mp3_frame(data, end)) and following[1] == kind:
        return True
    if not zeros <= end <= len(data) and not MP3_LABEL.match(data, end):
        return False
    label = MP3_LABEL.search(data, start, end + 10)  # it can begin on the last bytes
    return label is None or label.start() >= end


def _mp3_run(data, start, kind):
    """True when three frames of the same kind start here: it is sound, not chance."""
    for _frame in range(3):
        frame = _mp3_frame(data, start)
        if frame is None or frame[0] > len(data) or kind not in (None, frame[1]):
            return False
        start, kind = frame
    return True


def _clean_mp3(data):
    position = 0
    while data[position : position + 3] == b"ID3":
        size = 0
        for byte in data[position + 6 : position + 10]:
            size = size << 7 | byte & 0x7F
        position += 10 + size + (10 if data[position + 5] & 0x10 else 0)
    zeros = len(data.rstrip(b"\0"))
    sound, kind, tries = bytearray(), None, 0
    while start := MP3_START.search(data, position):
        position = start.start()
        if not _mp3_run(data, position, kind):
            if _mp3_run(data, position, None):
                raise RecordingError("two recordings of different kinds joined")
            position += 1
            tries += 1
            if tries > MP3_MAX_TRIES:
                raise RecordingError("not an mp3 file")
            continue
        while (frame := _mp3_frame(data, position)) and kind in (None, frame[1]):
            if not _mp3_is_whole(data, position, *frame, zeros):
                position += 1
                break
            sound += data[position : frame[0]]
            position, kind = frame
    if not sound:
        raise RecordingError("not an mp3 file")
    return sound


# --- wav: chunks with a name and a size


def _clean_wav(data):
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise RecordingError("not a wav file")
    chunks, position = {}, 12
    while b"data" not in chunks:
        name, size = struct.unpack_from("<4sI", data, position)
        stop = position + 8 + size
        if stop > len(data):
            raise RecordingError("damaged file")
        content = data[position + 8 : stop]
        if name == b"fmt ":
            kind, *_rest, more = struct.unpack_from("<HHIIHHH", content + bytes(2))
            content = content[: 16 if kind == 1 else 18 + more]  # 1: plain sound (PCM)
        elif name == b"fact":
            content = content[:4]
        if name in (b"fmt ", b"fact", b"data"):
            chunks[name] = name + struct.pack("<I", len(content)) + content + bytes(len(content) % 2)
        position = stop + size % 2
    if b"fmt " not in chunks or len(chunks[b"data"]) == 8:
        raise RecordingError("no sound")
    content = b"WAVE" + b"".join(chunks.values())
    return b"RIFF" + struct.pack("<I", len(content)) + content


CLEANERS = {
    "mp4": _clean_mp4,
    "m4a": _clean_mp4,
    "webm": _clean_webm,
    "ogg": _clean_ogg,
    "oga": _clean_ogg,
    "opus": _clean_ogg,  # the voice notes of WhatsApp
    "mp3": _clean_mp3,
    "wav": _clean_wav,
}
