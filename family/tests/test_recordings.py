"""Recordings: what the family receives has no hidden data (GPS, phone model)."""
import struct
import time

from django.test import SimpleTestCase

from family.recordings import RecordingError, clean_recording
from family.recordings.mp4 import read_boxes
from family.recordings.webm import read_elements

from . import media_samples as samples
from .media_samples import SECRET

SAMPLES = {
    "mp3": ("mp3", samples.mp3),
    "wav": ("wav", samples.wav),
    "ogg opus": ("ogg", samples.ogg_opus),
    "WhatsApp voice note": ("opus", samples.ogg_opus),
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

    def test_mp3_with_a_broken_last_frame_does_not_take_the_labels_with_it(self):
        ape, id3v1 = samples.ape_label(), samples.id3v1_label()
        for name, labels in (("ID3v1", id3v1), ("APE", ape), ("both", ape + id3v1), ("other", SECRET * 20)):
            # Every place where the last frame can be cut, so its declared end falls
            # inside a label, exactly between two, or at the end of the file.
            for cut in range(1, 414):
                with self.subTest(name, cut=cut):
                    recording = samples.mp3_sound()[:-cut] + labels

                    clean = clean_recording(recording, "mp3")

                    self.assertEqual(clean, samples.mp3_sound(9))

    def test_mp3_cut_in_a_frame_loses_only_that_frame(self):
        self.assertEqual(clean_recording(samples.mp3_sound()[:-100], "mp3"), samples.mp3_sound(9))

    def test_wav_whose_sound_reaches_into_the_labels_is_refused(self):
        recording = samples.wav()
        place = recording.index(b"data") + 4
        size = len(recording) - place - 4
        for wrong in (size, size - 20):
            with self.subTest(size=wrong), self.assertRaises(RecordingError):
                clean_recording(recording[:place] + struct.pack("<I", wrong) + recording[place + 4 :], "wav")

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


    def test_mp3_with_zeros_at_the_end_keeps_the_last_frame(self):
        self.assertEqual(clean_recording(samples.mp3_sound() + bytes(3000), "mp3"), samples.mp3_sound())
        # But zeros do not make a cut frame good when a label is in its way.
        cut = samples.mp3_sound()[:-200] + samples.id3v1_label() + bytes(3000)
        self.assertEqual(clean_recording(cut, "mp3"), samples.mp3_sound(9))

    def test_a_long_silly_file_is_refused_quickly(self):
        for content in (b"\xff" * 4_000_000, b"\xff\xfb\x90\xff" * 1_000_000, b"\xff\xfb\x94\x00\x00" * 800_000):
            with self.subTest(content=content[:5]):
                start = time.perf_counter()
                with self.assertRaises(RecordingError):
                    clean_recording(content, "mp3")
                self.assertLess(time.perf_counter() - start, 2)

    def test_two_kinds_of_sound_joined_in_one_mp3_are_refused(self):
        # A player would stop, or change speed, in the second: it is not lost in silence.
        for labels in (b"", samples.id3v1_label(), samples.mp3()[: -len(samples.mp3_sound())]):
            for first, second in ((samples.mp3_sound(), samples.mp3_sound_48()), (samples.mp3_sound_48(), samples.mp3_sound())):
                with self.subTest(labels=len(labels)), self.assertRaises(RecordingError):
                    clean_recording(first + labels[:200] + second, "mp3")

    def test_two_ogg_recordings_in_one_file_are_refused(self):
        with self.assertRaises(RecordingError):
            clean_recording(samples.ogg_opus() + samples.ogg_opus(), "ogg")
        other = samples.ogg_page(9, [b"sound"], serial=8)
        with self.assertRaises(RecordingError):
            clean_recording(samples.ogg_opus() + other, "ogg")

    def test_ogg_with_zeros_at_the_end_is_accepted(self):
        clean = clean_recording(samples.ogg_opus(), "ogg")

        for zeros in (1, 4, 100):
            with self.subTest(zeros=zeros):
                self.assertEqual(clean_recording(samples.ogg_opus() + bytes(zeros), "ogg"), clean)
        with self.assertRaises(RecordingError):
            clean_recording(samples.ogg_opus() + bytes(4) + SECRET, "ogg")

    def test_text_after_the_header_of_an_ogg_is_refused(self):
        original = samples.ogg_opus()
        header = samples.ogg_page(0, [b"OpusHead" + bytes(11) + SECRET], flags=2)

        with self.assertRaises(RecordingError):
            clean_recording(header + original[original.index(b"OggS", 4) :], "ogg")

    def test_text_after_the_numbers_of_a_wav_is_taken_out(self):
        original = samples.wav_sound()
        numbers = original[20:36]
        for content in (numbers + SECRET, numbers + b"\0\0" + SECRET):
            with self.subTest(size=len(content)):
                body = b"WAVE" + samples.chunk(b"fmt ", content) + samples.chunk(b"fact", bytes(4) + SECRET) + original[36:]
                clean = clean_recording(b"RIFF" + struct.pack("<I", len(body)) + body, "wav")

                self.assertNotIn(SECRET[:8], clean)
                self.assertIn(samples.chunk(b"fmt ", numbers), clean)


class Mp4Tests(SimpleTestCase):
    def sound(self, entry=None, samples_=(b"sound 1", b"sound 2")):
        return [(b"soun", entry or samples.sound_entry(), list(samples_), 300, 1000)]

    def test_zeros_at_the_end_of_a_file_or_a_box_are_accepted(self):
        for zeros in (1, 4, 7, 8, 100):
            with self.subTest(zeros=zeros):
                self.assertIn(b"sound 1", clean_recording(samples.mp4() + bytes(zeros), "mp4"))
        self.assertIn(b"esds", clean_recording(samples.mp4(self.sound(samples.quicktime_sound_entry(1))), "mp4"))
        with self.assertRaises(RecordingError):
            clean_recording(samples.mp4() + b"FonePh", "mp4")

    def test_the_sound_of_old_quicktime_files_keeps_its_settings(self):
        for version in (1, 2):
            with self.subTest(version=version):
                clean = clean_recording(samples.mp4(self.sound(samples.quicktime_sound_entry(version))), "mp4")

                self.assertIn(samples.box(b"esds", b"settings"), clean)
                self.assertNotIn(b"Fone", clean)

    def test_sound_whose_real_size_is_elsewhere_is_refused(self):
        original = samples.mp4(self.sound())
        sizes = original.index(b"stsz") + 8

        with self.assertRaises(RecordingError):
            clean_recording(original[:sizes] + samples.numbers(1) + original[sizes + 4 :], "mp4")

    def test_boxes_with_a_long_size(self):
        original = samples.mp4()

        clean = clean_recording(original + samples.long_box(b"uuid", SECRET), "mp4")

        self.assertEqual(clean[len(original) :], samples.long_box(b"free", bytes(len(SECRET))))
        for size in (8, 2**64 - 1):
            broken = struct.pack(">I4sQ", 1, b"uuid", size) + SECRET
            with self.subTest(size=size), self.assertRaises(RecordingError):
                clean_recording(original + broken, "mp4")

    def test_a_cover_picture_is_taken_out(self):
        cover = (b"vide", samples.visual_entry(b"jpeg"), [b"cover picture"], 100, 1000)

        clean = clean_recording(samples.mp4([*self.sound(), cover]), "mp4")

        self.assertIn(b"sound 1", clean)
        self.assertNotIn(b"cover picture", clean)

    def test_pieces_that_add_up_to_more_than_the_file_are_refused(self):
        original = samples.mp4(self.sound(samples_=[b"s" * 3000, b"t"]))
        place = struct.pack(">I", original.index(b"t" + SECRET))
        first = struct.pack(">I", original.index(b"s" * 3000))
        # Both pieces say they are the same 3000 bytes.
        doubled = original.replace(place, first).replace(samples.numbers(3000, 1), samples.numbers(3000, 3000))
        self.assertNotEqual(doubled, original)

        with self.assertRaises(RecordingError):
            clean_recording(doubled, "mp4")

    def test_a_piece_with_more_samples_than_there_are_stops_at_the_last(self):
        original = samples.mp4(self.sound(samples.sound_entry(b"samr"), [b"soundsound"]))
        sizes = original.index(b"stsz") + 8
        runs = original.index(b"stsc") + 16
        # One piece that promises 5 samples of 5 bytes each, when there are 2.
        lying = original[:sizes] + samples.numbers(5, 2) + original[sizes + 8 :]
        lying = lying[:runs] + samples.numbers(5) + lying[runs + 4 :]

        clean = clean_recording(lying, "mp4")

        self.assertIn(b"soundsound\0", clean)
        self.assertNotIn(SECRET[:4], clean)

    def test_text_after_the_numbers_of_a_box_is_taken_out(self):
        original = samples.mp4()
        for name in (b"mvhd", b"tkhd", b"mdhd", b"vmhd", b"smhd", b"stts", b"stsc", b"stsz", b"stco"):
            with self.subTest(name=name):
                padded = self.padded(original, name)
                self.assertGreater(len(padded), len(original))

                self.assertNotIn(b"hidden!!", clean_recording(padded, "mp4"))

    def padded(self, data, wanted):
        """The boxes again, with a text at the end of those called `wanted`."""
        result = b""
        for name, _first, content, stop in read_boxes(data, 0, len(data)):
            inside = data[content:stop]
            if name in (b"moov", b"trak", b"mdia", b"minf", b"stbl"):
                inside = self.padded(inside, wanted)
            result += samples.box(name, inside + (b"hidden!!" if name == wanted else b""))
        return result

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

        (moov,) = [box for box in read_boxes(clean, 0, len(clean)) if box[0] == b"moov"]
        names = [bytes(box[0]) for box in read_boxes(clean, *moov[2:])]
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

    def test_a_broken_last_block_that_reaches_into_the_tags_is_refused(self):
        original = samples.webm(live=True)
        tags = original.index(b"\x12\x54\xc3\x67")
        block = original.rindex(b"\xa0", 0, original.rindex(b"\xa1\x01"))
        whole = original[:block] + samples.element(0xA3, b"\x81\0\0\x80pict" + original[tags:])

        with self.assertRaises(RecordingError):
            clean_recording(whole, "webm")

    def test_a_group_with_two_blocks_is_refused(self):
        block = samples.element(0xA1, b"\x82\0\0\0sound")
        original = samples.webm(live=True)
        self.assertIn(block, original)

        with self.assertRaises(RecordingError):
            # The rest of each group is as long as before, with the second block in it.
            clean_recording(original + samples.element(
                0x1F43B675, samples.element(0xE7, b"\0"), samples.element(0xA0, block, samples.element(0xA1, b"\x83\0\0\0" + SECRET)),
            ), "webm")

    def test_the_result_is_still_well_formed(self):
        clean = clean_recording(samples.webm(), "webm")

        _head, segment = read_elements(clean, 0, len(clean))
        names = [number for number, *_rest in read_elements(clean, *segment[2:])]
        self.assertEqual(names, [0x1549A966, 0x1654AE6B, 0x1F43B675, 0x1F43B675, 0xEC, 0xEC])
