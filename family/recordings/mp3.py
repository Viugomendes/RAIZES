"""mp3: small frames of sound, with labels (ID3, APE...) before and after them.
Only the frames are copied."""
import re

from .common import RecordingError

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


def clean_mp3(data):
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
