"""Small invented recordings, with invented hidden data, for the tests."""
import io
import struct
import wave

from family.recordings.ogg import ogg_checksum

# Written in every place where a real recording could carry hidden data.
SECRET = b"-23.0101-045.0202 FonePhone 9"
DATE = 3_900_000_000


def mp3_sound(frames=10) -> bytes:
    """Silence: MPEG 1 layer III, 128 kbit/s, 44100 Hz, stereo."""
    return (b"\xff\xfb\x90\x00" + bytes(413)) * frames


def mp3_sound_48(frames=10) -> bytes:
    """The same at 48000 Hz."""
    return (b"\xff\xfb\x94\x00" + bytes(380)) * frames


def mp3() -> bytes:
    text = b"TXXX" + struct.pack(">I", len(SECRET)) + b"\0\0" + SECRET
    # The size is written with 7 bits in each byte.
    before = b"ID3\x03\0\0" + bytes([0, 0, len(text) >> 7, len(text) & 0x7F]) + text
    return before + mp3_sound() + ape_label() + id3v1_label()


def ape_label() -> bytes:
    return b"APETAGEX" + struct.pack("<4I", 2000, len(SECRET) + 32, 1, 0) + bytes(8) + SECRET


def id3v1_label() -> bytes:
    return (b"TAG" + SECRET).ljust(128, b"\0")


def chunk(name, content) -> bytes:
    return name + struct.pack("<I", len(content)) + content + bytes(len(content) % 2)


def wav_sound(seconds=0.1) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as sound:
        sound.setparams((1, 2, 8000, 0, "NONE", ""))
        sound.writeframes(bytes(range(200)) * int(80 * seconds))
    return output.getvalue()


def wav() -> bytes:
    clean = wav_sound()
    content = (
        b"WAVE" + chunk(b"bext", SECRET) + clean[12:]
        + chunk(b"LIST", b"INFO" + chunk(b"ISFT", SECRET)) + chunk(b"id3 ", SECRET)
    )
    return b"RIFF" + struct.pack("<I", len(content)) + content


def ogg_page(number, packets, flags=0, granule=0, open_end=False, serial=7) -> bytes:
    sizes = b""
    for index, packet in enumerate(packets):
        sizes += b"\xff" * (len(packet) // 255)
        if not (open_end and index == len(packets) - 1):
            sizes += bytes([len(packet) % 255])
    page = struct.pack("<4sBBqIIIB", b"OggS", 0, flags, granule, serial, number, 0, len(sizes))
    page += sizes + b"".join(packets)
    return page[:22] + ogg_checksum(page) + page[26:]


def ogg_comments(start, end=b"") -> bytes:
    comment = b"LOCATION=" + SECRET + b"x" * 300
    return start + struct.pack("<I", 4) + b"Fone" + struct.pack("<II", 1, len(comment)) + comment + end


def ogg_opus(sounds=(b"\xf8\xff\xfe",) * 5) -> bytes:
    head = b"OpusHead" + struct.pack("<BBHIhB", 1, 1, 312, 48000, 0, 0)
    comments = ogg_comments(b"OpusTags")
    # The comments fill two pages, as they do with a cover picture.
    pages = ogg_page(0, [head], flags=2)
    pages += ogg_page(1, [comments[:255]], granule=-1, open_end=True) + ogg_page(2, [comments[255:]], flags=1)
    for index, sound in enumerate(sounds, 1):
        pages += ogg_page(index + 2, [sound], flags=4 * (index == len(sounds)), granule=960 * index)
    return pages


def ogg_vorbis() -> bytes:
    comments = ogg_comments(b"\x03vorbis", b"\x01")
    return (
        ogg_page(0, [b"\x01vorbis" + bytes(23)], flags=2)
        + ogg_page(1, [comments, b"\x05vorbis setup"])
        + ogg_page(2, [b"sound"], flags=4, granule=100)
    )


def box(name, *contents) -> bytes:
    content = b"".join(contents)
    return struct.pack(">I", len(content) + 8) + name + content


def numbers(*values) -> bytes:
    return struct.pack(f">{len(values)}I", *values)


def visual_entry(codec=b"avc1", settings=b"", size=(64, 48)) -> bytes:
    name = bytes([len(SECRET)]) + SECRET
    return box(
        codec, struct.pack(">6xH2x2x4s8xHH", 1, b"Fone", *size),
        numbers(0x480000, 0x480000, 0), struct.pack(">H", 1), name.ljust(32, b"\0"),
        struct.pack(">Hh", 24, -1), settings, box(b"udta", SECRET),
    )


def quicktime_sound_entry(version) -> bytes:
    """The sound of old QuickTime files, with more numbers before the settings."""
    more = {1: 16, 2: 36}[version]
    start = struct.pack(">6xHHH4sHHhHI", 1, version, 0, b"Fone", 2, 16, -2, 0, 44100 << 16)
    return box(b"mp4a", start, b"n" * more, box(b"esds", b"settings"), box(b"udta", SECRET), bytes(4))


def long_box(name, content) -> bytes:
    """A box whose size is written with 64 bits."""
    return struct.pack(">I4sQ", 1, name, len(content) + 16) + content


def sound_entry(codec=b"mp4a", settings=b"", channels=2, rate=44100) -> bytes:
    return box(codec, struct.pack(">6xH8xHH4xI", 1, channels, 16, rate << 16), settings)


def mp4_track(number, handler, entry, samples, first, duration, scale=1000) -> bytes:
    """`first`: where each sample is in the file (one per piece)."""
    size = (64 << 16, 48 << 16) if handler == b"vide" else (0, 0)
    matrix = numbers(0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
    length = duration * len(samples)
    media_header = {b"vide": box(b"vmhd", numbers(1, 0, 0)), b"soun": box(b"smhd", numbers(0, 0))}
    table = box(
        b"stbl",
        box(b"stsd", numbers(0, 1), entry),
        box(b"stts", numbers(0, 1, len(samples), duration)),
        box(b"stsc", numbers(0, 1, 1, 1, 1)),
        box(b"stsz", numbers(0, 0, len(samples), *map(len, samples))),
        box(b"stco", numbers(0, len(first), *first)),
    )
    return box(
        b"trak",
        box(b"tkhd", numbers(3, DATE, DATE, number, 0, length * 1000 // scale, 0, 0, 0, 0), matrix, numbers(*size)),
        box(b"tref", box(b"cdsc", numbers(1))),
        box(
            b"mdia",
            box(b"mdhd", numbers(0, DATE, DATE, scale, length, 0x55C40000)),
            box(b"hdlr", numbers(0, 0), handler, bytes(12), SECRET + b"\0"),
            box(
                b"minf",
                media_header.get(handler, box(b"nmhd", numbers(0))),
                box(b"dinf", box(b"dref", numbers(0, 1), box(b"url ", numbers(1)))),
                table,
            ),
        ),
        box(b"udta", box(b"name", SECRET)),
        box(b"meta", numbers(0), SECRET),
    )


def mp4(tracks=None) -> bytes:
    """A phone video: sound, picture and the GPS track, one after the other.

    `tracks`: (handler, entry, samples, duration of a sample, units in a second).
    """
    tracks = tracks or [
        (b"vide", visual_entry(), [b"picture 1", b"picture 2"], 500, 1000),
        (b"soun", sound_entry(), [b"sound 1", b"sound 2", b"sound 3"], 300, 1000),
    ]
    tracks = [*tracks, (b"meta", box(b"mebx", bytes(6), b"\0\1", SECRET), [SECRET] * 2, 500, 1000)]
    start = box(b"ftyp", b"isom", numbers(512), b"isommp42") + box(b"uuid", bytes(16), SECRET)

    media, places = b"", [[] for _track in tracks]
    for turn in range(max(len(samples) for _handler, _entry, samples, *_rest in tracks)):
        for index, (_handler, _entry, samples, *_rest) in enumerate(tracks):
            if turn < len(samples):
                places[index].append(len(start) + 8 + len(media))
                media += samples[turn]
    longest = max(len(samples) * duration * 1000 // scale for _h, _e, samples, duration, scale in tracks)
    header = box(
        b"moov",
        box(b"mvhd", numbers(0, DATE, DATE, 1000, longest, 0x10000, 0x1000000, 0, 0,
                             0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000, *[0] * 6, 9)),
        *(
            mp4_track(number, handler, entry, samples, first, duration, scale)
            for number, ((handler, entry, samples, duration, scale), first) in enumerate(zip(tracks, places), 1)
        ),
        box(b"udta", box(b"\xa9xyz", struct.pack(">HH", len(SECRET), 0x15C7), SECRET)),
        box(b"meta", box(b"hdlr", bytes(24)), box(b"ilst", SECRET)),
    )
    # A phone also writes after the media.
    return start + box(b"mdat", media + SECRET) + header + box(b"sefd", SECRET) + box(b"free", SECRET)


def mp4_in_fragments() -> bytes:
    """As a browser records it: the sizes are beside each piece."""
    def track(number, handler, entry):
        return mp4_track(number, handler, entry, [], [], 0)

    def fragment(number, samples, before):
        sizes = [value for sample in samples for value in (100, len(sample))]
        for _again in range(2):  # the second time, with the right place
            moof = box(
                b"moof", box(b"mfhd", numbers(0, 1)),
                box(b"traf", box(b"tfhd", numbers(0x20000, number)),
                    box(b"trun", numbers(0x301, len(samples), before, *sizes)), box(b"uuid", bytes(16), SECRET)),
            )
            before = len(moof) + 8
        return moof + box(b"mdat", b"".join(samples) + SECRET)

    mebx = box(b"mebx", bytes(6), b"\0\1", SECRET)
    return (
        box(b"ftyp", b"iso5", numbers(512))
        + box(b"moov", box(b"mvhd", numbers(0, DATE, DATE, *[0] * 22)), track(1, b"soun", sound_entry()),
              track(2, b"meta", mebx), box(b"mvex", box(b"trex", numbers(0, 1, 1, 0, 0, 0))))
        + fragment(1, [b"sound 1", b"sound 2"], 0) + fragment(2, [SECRET], 0)
    )


def element(number, *contents, unknown_size=False) -> bytes:
    content = b"".join(contents)
    size = (1 << 56) - 1 if unknown_size else len(content)
    return number.to_bytes((number.bit_length() + 7) // 8) + (1 << 56 | size).to_bytes(8) + content


def webm(live=False) -> bytes:
    """`live`: as a browser records it, without knowing the sizes yet."""
    comments = ogg_comments(b"\x03vorbis", b"\x01")
    vorbis = b"\x02\x07" + b"\xff" * (len(comments) // 255) + bytes([len(comments) % 255])
    vorbis += b"id head" + comments + b"setup"

    def track(number, kind, codec, *more):
        return element(
            0xAE, element(0xD7, bytes([number])), element(0x73C5, bytes([number])), element(0x83, bytes([kind])),
            element(0x86, codec), element(0x536E, SECRET), *more,
        )

    tracks = element(
        0x1654AE6B,
        track(1, 1, b"V_VP8", element(0xE0, element(0xB0, b"\x40"), element(0xBA, b"\x30"))),
        track(2, 2, b"A_VORBIS", element(0x63A2, vorbis)),
        track(3, 0x21, b"D_WEBVTT/METADATA"),
    )
    info = element(
        0x1549A966, element(0x2AD7B1, b"\x0f\x42\x40"), element(0x4461, SECRET), element(0x7BA9, SECRET),
        element(0x4D80, SECRET), element(0x5741, SECRET),
    )
    clusters = b"".join(
        element(
            0x1F43B675, element(0xE7, bytes([time])), element(0xA3, b"\x81\0\0\x80picture"),
            element(0xA3, b"\x83\0\0\x80" + SECRET),
            element(0xA0, element(0xA1, b"\x82\0\0\0sound"), element(0x75A1, SECRET)),
            element(0xA0, element(0xA1, b"\x83\0\0\0" + SECRET)), unknown_size=live,
        )
        for time in (0, 100)
    )
    tags = element(0x1254C367, element(0x7373, SECRET))
    return element(0x1A45DFA3, element(0x4282, b"webm"), element(0xEC, SECRET)) + element(
        0x18538067, info, tracks, clusters, tags, element(0x1941A469, SECRET), unknown_size=live
    )
