"""wav: chunks with a name and a size. Only the format and the sound are copied."""
import struct

from .common import RecordingError


def clean_wav(data):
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
