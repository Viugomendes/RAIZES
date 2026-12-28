"""webm: elements inside elements, each with a number (its kind) and a size.

The hidden elements are emptied where they are. The picture and the sound are in
blocks, grouped in clusters.
"""
from .common import RecordingError, empty_comments, zero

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


def read_elements(data, start, end):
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
        *_rest, content = next(read_elements(data, content, end))
    return content


def _void(data, start, stop):
    """Turn an element into an empty one ("Void") of the same size."""
    length = stop - start
    zero(data, start, stop)
    data[start] = 0xEC
    if length < 129:
        data[start + 1] = 0x80 | (length - 2)
    else:
        data[start + 1 : start + 9] = (1 << 56 | (length - 9)).to_bytes(8)


def _clean_elements(data, start, stop, parent):
    """Empty what is not on the list; give (number, start, content, end) of the rest."""
    left = []
    for element in list(read_elements(data, start, stop)):
        number, first, content, end = element
        if number not in WEBM_KEEP[parent]:
            _void(data, first, end)
            continue
        if number in (MUXER, WRITER):
            zero(data, content, end)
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
        data[comments : comments + sizes[1]] = empty_comments(data[comments : comments + sizes[1]])
    return int.from_bytes(values[TRACK_NUMBER])


def clean_webm(data):
    top = list(read_elements(data, 0, len(data)))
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
