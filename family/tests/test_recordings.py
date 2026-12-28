"""Recordings: what the family receives has no hidden data (GPS, phone model)."""
import struct

from django.test import SimpleTestCase

from family.recordings import RecordingError, _boxes, _elements, clean_recording

from . import media_samples as samples
from .media_samples import SECRET

SAMPLES = {
    "mp3": ("mp3", samples.mp3),
    "wav": ("wav", samples.wav),
    "ogg opus": ("ogg", samples.ogg_opus),
    "ogg vorbis": ("oga", samples.ogg_vorbis),
    "mp4": ("mp4", samples.mp4),
    "m4a": ("m4a", samples.mp4),
    "mp4 in fragments": ("mp4", samples.mp4_in_fragments),
    "webm": ("webm", samples.webm),
    "webm recorded live": ("webm", lambda: samples.webm(live=True)),
}


class HiddenDataTests(SimpleTestCase):
    def test_nothing_hidden_is_left(self):
        for name, (extension, make) in SAMPLES.items():
            with self.subTest(name):
                recording = make()
                self.assertIn(SECRET, recording)

                clean = clean_recording(recording, extension)

                for part in (SECRET, SECRET[:8], SECRET[-8:], b"Fone"):
                    self.assertNotIn(part, clean)

    def test_cleaning_again_changes_nothing(self):
        for name, (extension, make) in SAMPLES.items():
            with self.subTest(name):
                clean = clean_recording(make(), extension)

                self.assertEqual(clean_recording(clean, extension), clean)

    def test_a_recording_cut_in_the_middle_is_refused(self):
        for name, (extension, make) in SAMPLES.items():
            if extension == "mp3":
                continue  # any run of frames is a good mp3: the broken last one is left out
            with self.subTest(name), self.assertRaises(RecordingError):
                recording = make()
                clean_recording(recording[: len(recording) // 2], extension)

    def test_a_file_that_is_not_what_it_says_is_refused(self):
        for name, (extension, _make) in SAMPLES.items():
            for content in (b"", b"ID3 not really a song", b"\x89PNG\r\n\x1a\n" + bytes(200), SECRET * 50):
                with self.subTest(name, content=content[:8]), self.assertRaises(RecordingError):
                    clean_recording(content, extension)
        with self.assertRaises(RecordingError):
            clean_recording(samples.webm(), "mp4")
        with self.assertRaises(RecordingError):
            clean_recording(samples.mp3(), "exe")

    def test_a_damaged_file_never_gives_another_kind_of_error(self):
        for name, (extension, make) in SAMPLES.items():
            recording = make()
            for place in range(0, min(len(recording), 3000), 3):
                damaged = bytearray(recording)
                damaged[place] ^= 0xFF
                with self.subTest(name, place=place):
                    try:
                        clean_recording(bytes(damaged), extension)
                    except RecordingError:
                        pass


class SoundTests(SimpleTestCase):
    def test_mp3_keeps_only_the_sound(self):
        self.assertEqual(clean_recording(samples.mp3(), "mp3"), samples.mp3_sound())

    def test_wav_keeps_only_the_sound(self):
        self.assertEqual(clean_recording(samples.wav(), "wav"), samples.wav_sound())

    def test_ogg_changes_only_the_comments(self):
        original = samples.ogg_opus()

        clean = clean_recording(original, "ogg")

        self.assertEqual(len(clean), len(original))
        sound = samples.ogg_page(3, [b"\xf8\xff\xfe"], granule=960)
        self.assertEqual(clean[clean.index(sound) :], original[original.index(sound) :])

    def test_ogg_with_a_wrong_checksum_is_refused(self):
        damaged = bytearray(samples.ogg_opus())
        damaged[-1] ^= 1

        with self.assertRaises(RecordingError):
            clean_recording(bytes(damaged), "ogg")


class Mp4Tests(SimpleTestCase):
    def test_sound_and_picture_stay_where_they_were(self):
        original = samples.mp4()

        clean = clean_recording(original, "mp4")

        self.assertEqual(len(clean), len(original))
        for sample in (b"picture 1", b"picture 2", b"sound 1", b"sound 2", b"sound 3"):
            self.assertEqual(clean.index(sample), original.index(sample))

    def test_dates_are_erased(self):
        date = struct.pack(">I", samples.DATE)
        self.assertIn(date, samples.mp4())

        self.assertNotIn(date, clean_recording(samples.mp4(), "mp4"))

    def test_the_gps_track_becomes_an_empty_box(self):
        clean = clean_recording(samples.mp4(), "mp4")

        (moov,) = [box for box in _boxes(clean, 0, len(clean)) if box[0] == b"moov"]
        names = [bytes(box[0]) for box in _boxes(clean, *moov[2:])]
        self.assertEqual(names, [b"mvhd", b"trak", b"trak", b"free", b"free", b"free"])

    def test_a_video_with_an_unknown_codec_is_refused(self):
        unknown = [(b"vide", samples.visual_entry(b"zzzz"), [b"picture"], 100, 1000)]

        with self.assertRaises(RecordingError):
            clean_recording(samples.mp4(unknown), "mp4")

    def test_a_sample_outside_the_media_is_refused(self):
        original = samples.mp4()
        place = struct.pack(">I", original.index(b"picture 1"))

        with self.assertRaises(RecordingError):
            clean_recording(original.replace(place, struct.pack(">I", 4)), "mp4")


class WebmTests(SimpleTestCase):
    def test_sound_and_picture_stay_where_they_were(self):
        for live in (False, True):
            with self.subTest(live=live):
                original = samples.webm(live)

                clean = clean_recording(original, "webm")

                self.assertEqual(len(clean), len(original))
                for sample in (b"picture", b"sound"):
                    self.assertEqual(clean.count(sample), 2)
                    self.assertEqual(clean.index(sample), original.index(sample))

    def test_the_result_is_still_well_formed(self):
        clean = clean_recording(samples.webm(), "webm")

        _head, segment = _elements(clean, 0, len(clean))
        names = [number for number, *_rest in _elements(clean, *segment[2:])]
        self.assertEqual(names, [0x1549A966, 0x1654AE6B, 0x1F43B675, 0x1F43B675, 0xEC, 0xEC])
