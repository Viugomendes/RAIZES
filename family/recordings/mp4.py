"""mp4 and m4a: boxes inside boxes, each with its size and a name of 4 letters.

The hidden boxes are emptied where they are. The picture and the sound are in one
big box (mdat), in pieces; other boxes (stbl, or moof) say where each piece is.
"""
import struct
from bisect import bisect_right

from .common import RecordingError, zero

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


def read_boxes(data, start, end):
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


def _free(data, start, content, stop):
    """Turn a box into an empty one of the same size."""
    data[start + 4 : start + 8] = b"free"
    zero(data, content, stop)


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
    for name, first, content, stop in read_boxes(data, start, end):
        if name not in MP4_KEEP[parent]:
            _free(data, first, content, stop)
        elif name in MP4_KEEP:
            left += _clean_boxes(data, content, stop, name)
        else:
            if name in (b"mvhd", b"tkhd", b"mdhd"):  # when it was created and changed
                zero(data, content + 4, content + (20 if data[content] == 1 else 12))
            elif name == b"hdlr":  # the name of the track
                zero(data, content + 12, stop)
            elif name == b"dref":  # the address of another file
                for _name, _first, entry, entry_stop in read_boxes(data, content + 8, stop):
                    zero(data, entry + 4, entry_stop)
            needed = _size_needed(data, name, content)
            if needed is not None:  # nothing may be written after the numbers
                zero(data, content + needed, stop)
            left.append((name, content, stop))
    return left


def _clean_descriptions(data, content, stop, codecs):
    """Clean the description of a track. False when no browser plays the track."""
    entries = list(read_boxes(data, content + 8, stop))
    names = {name for name, *_rest in entries}
    if names & MP4_UNUSED:
        return False
    if not names or names - codecs:
        raise RecordingError("unknown kind of sound or picture")
    for _name, _first, entry, entry_stop in entries:
        zero(data, entry + 12, entry + 16)  # the maker
        if codecs is MP4_VIDEO:
            zero(data, entry + 42, entry + 74)  # the name of the encoder
            settings = entry + 78
        else:
            (version,) = struct.unpack_from(">H", data, entry + 8)
            settings = entry + 28
            if data[content] == 0:  # QuickTime puts more numbers here
                settings += {1: 16, 2: 36}.get(version, 0)
        if settings > entry_stop:
            raise RecordingError("damaged file")
        if entry_stop - settings < 8:  # QuickTime may end the list with a zero
            zero(data, settings, entry_stop)
            continue
        for name, first, inner, inner_stop in read_boxes(data, settings, entry_stop):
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
    for name, _start, inner, inner_stop in read_boxes(data, content, stop):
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


def clean_mp4(data):
    top = list(read_boxes(data, 0, len(data)))
    if not top or top[0][0] != b"ftyp":
        raise RecordingError("not an mp4 file")
    for name, first, content, stop in top:
        if name not in MP4_KEEP[b"file"]:
            _free(data, first, content, stop)

    tracks, pieces, usual_sizes = set(), [], {}
    for name, _first, content, stop in top:
        if name != b"moov":
            continue
        for kind, *box in list(read_boxes(data, content, stop)):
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
