"""What more than one format needs."""
import struct


class RecordingError(ValueError):
    """The recording cannot be cleaned, so it must not be published."""


def zero(data, start, stop):
    if not start <= stop <= len(data):
        raise RecordingError("damaged file")
    data[start:stop] = bytes(stop - start)


def empty_comments(packet) -> bytes:
    """A packet of comments of the same size, with only spaces inside."""
    for start, end in ((b"\x03vorbis", b"\x01"), (b"OpusTags", b"")):
        spaces = len(packet) - len(start) - 8 - len(end)
        if packet.startswith(start) and spaces >= 0:
            return start + struct.pack("<I", spaces) + b" " * spaces + bytes(4) + end
    raise RecordingError("unknown kind of sound")
