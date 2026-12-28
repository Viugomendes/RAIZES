"""Smaller copies of the photos: the originals never go to the site."""
import io
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from family.images import (
    AVATAR,
    LARGE,
    THUMB,
    VariantError,
    make_clean_copy,
    make_variant,
    variant_url,
)
from family.models import (
    AUDIO_EXTENSIONS,
    CLIP_TYPES,
    VIDEO_EXTENSIONS,
    Clip,
    Person,
    Photo,
    Recipe,
)
from family.recordings import CLEANERS

from . import media_samples


def save_image(path: Path, size=(3000, 2000), exif_gps=False, orientation=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", size, (200, 120, 60))
    exif = Image.Exif()
    if exif_gps:
        exif[0x8825] = {1: "S", 2: (23.0, 33.0, 0.0)}  # GPS block
        exif[0x010F] = "Camera Maker"
    if orientation:
        exif[0x0112] = orientation
    image.save(path, format="JPEG", exif=exif.tobytes())


class VariantTestCase(SimpleTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.media = Path(folder.name) / "media"
        self.cache = Path(folder.name) / "cache"
        overrides = override_settings(MEDIA_ROOT=self.media, RAIZES_CACHE_DIR=self.cache)
        overrides.enable()
        self.addCleanup(overrides.disable)


class MakeVariantTests(VariantTestCase):
    def test_large_photo_is_reduced_to_the_width_asked(self):
        save_image(self.media / "photos" / "big.jpg")

        result = Image.open(make_variant("photos/big.jpg", THUMB))

        self.assertEqual(max(result.size), THUMB)
        self.assertEqual(result.format, "JPEG")

    def test_proportions_are_kept(self):
        save_image(self.media / "photos" / "big.jpg", size=(3000, 1500))

        result = Image.open(make_variant("photos/big.jpg", THUMB))

        self.assertEqual(result.size, (THUMB, THUMB // 2))

    def test_small_photo_is_never_enlarged(self):
        save_image(self.media / "photos" / "small.jpg", size=(300, 200))

        result = Image.open(make_variant("photos/small.jpg", LARGE))

        self.assertEqual(result.size, (300, 200))

    def test_hidden_data_of_the_file_is_removed(self):
        save_image(self.media / "photos" / "gps.jpg", exif_gps=True)

        result = Image.open(make_variant("photos/gps.jpg", THUMB))

        self.assertEqual(dict(result.getexif()), {})

    def test_photo_taken_sideways_is_turned_upright(self):
        save_image(self.media / "photos" / "side.jpg", size=(400, 200), orientation=6)

        result = Image.open(make_variant("photos/side.jpg", LARGE))

        self.assertEqual(result.size, (200, 400))

    def test_png_with_transparency_becomes_jpeg_on_white(self):
        path = self.media / "people" / "a.png"
        path.parent.mkdir(parents=True)
        Image.new("RGBA", (50, 50), (0, 0, 0, 0)).save(path)

        result = Image.open(make_variant("people/a.png", AVATAR))

        self.assertEqual(result.mode, "RGB")
        self.assertEqual(result.getpixel((10, 10)), (255, 255, 255))

    def test_second_request_uses_the_copy_already_made(self):
        save_image(self.media / "photos" / "big.jpg")
        first = make_variant("photos/big.jpg", THUMB)
        modified = first.stat().st_mtime_ns

        second = make_variant("photos/big.jpg", THUMB)

        self.assertEqual(first, second)
        self.assertEqual(second.stat().st_mtime_ns, modified)

    def test_replaced_original_gives_a_new_copy(self):
        path = self.media / "photos" / "big.jpg"
        save_image(path, size=(800, 600))
        make_variant("photos/big.jpg", LARGE)
        save_image(path, size=(600, 800))

        result = Image.open(make_variant("photos/big.jpg", LARGE))

        self.assertEqual(result.size, (600, 800))

    def test_unknown_width_is_refused(self):
        save_image(self.media / "photos" / "big.jpg")

        with self.assertRaises(VariantError):
            make_variant("photos/big.jpg", 123)

    def test_path_outside_the_media_folder_is_refused(self):
        for name in ("../secret.jpg", "/etc/passwd", "photos/../../x.jpg"):
            with self.subTest(name=name), self.assertRaises(VariantError):
                make_variant(name, THUMB)

    def test_missing_file_is_refused(self):
        with self.assertRaises(VariantError):
            make_variant("photos/none.jpg", THUMB)

    def test_file_that_is_not_an_image_is_refused(self):
        path = self.media / "photos" / "fake.jpg"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"not an image")

        with self.assertRaises(VariantError):
            make_variant("photos/fake.jpg", THUMB)


class SameCopyAtTheSameTimeTests(VariantTestCase):
    """Several visitors can open a new photo at the same moment."""

    def files_in_the_cache(self):
        return [path for path in self.cache.rglob("*") if path.is_file()]

    def test_every_visitor_gets_the_copy(self):
        visitors = 6
        for number in range(8):
            save_image(self.media / "photos" / f"{number}.jpg", size=(600, 400))
        start = Barrier(visitors)

        def visit(name):
            start.wait()
            try:
                return make_variant(name, THUMB).is_file()
            except VariantError:
                return False

        with ThreadPoolExecutor(visitors) as pool:
            for number in range(8):
                answers = list(pool.map(visit, [f"photos/{number}.jpg"] * visitors))
                self.assertEqual(answers, [True] * visitors)

        self.assertEqual(len(self.files_in_the_cache()), 8)

    def test_the_copy_of_another_visitor_is_used_when_ours_cannot_be_put_in_place(self):
        save_image(self.media / "photos" / "big.jpg")

        def refused(temporary, cached):
            # What Windows does when somebody else has just written the copy.
            Path(cached).write_bytes(Path(temporary).read_bytes())
            raise PermissionError("in use")

        with mock.patch("os.rename", refused):
            copy = make_variant("photos/big.jpg", THUMB)

        self.assertEqual(self.files_in_the_cache(), [copy])

    def test_a_copy_that_fails_leaves_no_temporary_file(self):
        save_image(self.media / "photos" / "big.jpg")

        with mock.patch.object(Image.Image, "save", side_effect=OSError("disk full")):
            with self.assertRaises(VariantError):
                make_variant("photos/big.jpg", THUMB)

        self.assertEqual(self.files_in_the_cache(), [])


class MakeCleanCopyTests(VariantTestCase):
    def setUp(self):
        super().setUp()
        self.original = self.media / "clips" / "a.mp3"
        self.original.parent.mkdir(parents=True)
        self.original.write_bytes(media_samples.mp3())

    def test_the_copy_is_clean_and_the_original_is_untouched(self):
        copy = make_clean_copy("clips/a.mp3")

        self.assertEqual(copy.read_bytes(), media_samples.mp3_sound())
        self.assertEqual(self.original.read_bytes(), media_samples.mp3())

    def test_the_copy_is_made_only_once(self):
        copy = make_clean_copy("clips/a.mp3")

        with mock.patch("family.images.clean_recording", side_effect=AssertionError):
            self.assertEqual(make_clean_copy("clips/a.mp3"), copy)

    def test_a_damaged_or_missing_recording_is_refused(self):
        self.original.write_bytes(b"not a song")

        for name in ("clips/a.mp3", "clips/none.mp3", "../a.mp3"):
            with self.subTest(name=name), self.assertRaises(VariantError):
                make_clean_copy(name)


class VariantUrlTests(SimpleTestCase):
    def test_address_of_a_copy(self):
        self.assertEqual(variant_url("photos/big.png", THUMB), f"/media/v/{THUMB}/photos/big.png.jpg")

    def test_empty_file_has_no_address(self):
        self.assertEqual(variant_url("", THUMB), "")


class VariantViewTests(VariantTestCase, TestCase):
    def test_copy_is_served_while_working_locally(self):
        save_image(self.media / "photos" / "big.jpg")
        Photo.objects.create(image="photos/big.jpg")

        response = self.client.get(f"/media/v/{THUMB}/photos/big.jpg.jpg")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        image = Image.open(io.BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(max(image.size), THUMB)

    def test_unknown_copy_is_a_404(self):
        self.assertEqual(self.client.get(f"/media/v/{THUMB}/photos/none.jpg.jpg").status_code, 404)
        self.assertEqual(self.client.get("/media/v/123/photos/none.jpg.jpg").status_code, 404)

    def test_every_kind_of_photo_is_served(self):
        for name in ("photos/a.jpg", "people/b.jpg", "recipes/c.jpg"):
            save_image(self.media / name, size=(60, 40))
        Photo.objects.create(image="photos/a.jpg")
        Person.objects.create(given_name="Lia", photo="people/b.jpg")
        Recipe.objects.create(slug="bolo", title="Bolo", photo="recipes/c.jpg")

        for name in ("photos/a.jpg", "people/b.jpg", "recipes/c.jpg"):
            with self.subTest(name=name), self.assertNumQueries(1):
                response = self.client.get(f"/media/v/{THUMB}/{name}.jpg")
                response.close()
                self.assertEqual(response.status_code, 200)

    def test_a_deleted_photo_is_no_longer_served(self):
        save_image(self.media / "photos" / "big.jpg", size=(60, 40))
        photo = Photo.objects.create(image="photos/big.jpg")
        address = f"/media/v/{THUMB}/photos/big.jpg.jpg"
        self.client.get(address).close()

        photo.delete()

        self.assertTrue((self.media / "photos" / "big.jpg").is_file())
        self.assertEqual(self.client.get(address).status_code, 404)

    def test_an_image_the_database_does_not_know_is_a_404(self):
        save_image(self.media / "photos" / "stray.jpg", size=(60, 40))

        self.assertEqual(self.client.get(f"/media/v/{THUMB}/photos/stray.jpg.jpg").status_code, 404)

    def test_originals_are_not_served(self):
        save_image(self.media / "photos" / "big.jpg")

        self.assertEqual(self.client.get("/media/photos/big.jpg").status_code, 404)


class ClipViewTests(VariantTestCase, TestCase):
    def setUp(self):
        super().setUp()
        save_image(self.media / "people" / "lia.png", exif_gps=True)
        clip = self.media / "clips" / "conversa.mp3"
        clip.parent.mkdir(parents=True, exist_ok=True)
        clip.write_bytes(media_samples.mp3())
        Clip.objects.create(file="clips/conversa.mp3")

    def test_a_clip_is_served(self):
        response = self.client.get("/media/clips/conversa.mp3")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "audio/mpeg")
        # Without its labels (title, place, phone model): see test_recordings.py.
        self.assertEqual(b"".join(response.streaming_content), media_samples.mp3_sound())

    def test_every_kind_of_recording_accepted_is_cleaned_and_served_with_its_type(self):
        self.assertEqual(set(AUDIO_EXTENSIONS + VIDEO_EXTENSIONS), set(CLIP_TYPES))
        self.assertEqual(set(CLIP_TYPES), set(CLEANERS))

    def test_a_whatsapp_voice_note_is_served(self):
        (self.media / "clips" / "PTT-20260101-WA0001.opus").write_bytes(media_samples.ogg_opus())
        Clip.objects.create(file="clips/PTT-20260101-WA0001.opus")

        response = self.client.get("/media/clips/PTT-20260101-WA0001.opus")

        self.assertEqual(response["Content-Type"], "audio/ogg")
        self.assertNotIn(media_samples.SECRET, b"".join(response))

    def test_a_clip_that_cannot_be_cleaned_is_not_served_and_the_owner_is_told(self):
        (self.media / "clips" / "conversa.mp3").write_bytes(b"not a song")

        with self.assertLogs("family.views", "ERROR") as logs:
            response = self.client.get("/media/clips/conversa.mp3")

        self.assertEqual(response.status_code, 404)
        self.assertIn("clips/conversa.mp3", logs.output[0])

    def test_other_files_of_the_media_folder_are_never_served(self):
        for path in (
            "/media/clips/%2e%2e/people/lia.png",
            "/media/clips/%2E%2E/people/lia.png",
            "/media/clips/../people/lia.png",
            "/media/clips/./conversa.mp3",
            "/media/clips/%2e/conversa.mp3",
            "/media/clips/sub/../conversa.mp3",
            "/media/clips/..%2fpeople/lia.png",
            "/media/clips/..%5cpeople%5clia.png",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_a_file_in_the_clips_folder_unknown_to_the_database_is_a_404(self):
        (self.media / "clips" / "esquecido.mp3").write_bytes(b"x")

        self.assertEqual(self.client.get("/media/clips/esquecido.mp3").status_code, 404)


class ClipRangeTests(VariantTestCase, TestCase):
    """The iPhone asks for a video in parts, and plays nothing without them."""

    def setUp(self):
        super().setUp()
        clip = self.media / "clips" / "conversa.wav"
        clip.parent.mkdir(parents=True)
        self.content = media_samples.wav_sound(seconds=10)
        clip.write_bytes(self.content)
        Clip.objects.create(file="clips/conversa.wav")

    def ask(self, wanted, method="get", **headers):
        headers = {"range": wanted, **headers} if wanted else headers
        response = getattr(self.client, method)("/media/clips/conversa.wav", headers=headers)
        return response, b"".join(response)

    def test_a_part_is_sent_with_its_place(self):
        size = len(self.content)
        self.assertGreater(size, 150_000)  # more than one read of the disk
        for wanted, start, end in (
            ("bytes=0-1", 0, 1),
            ("bytes=100-199", 100, 199),
            ("bytes=5-150000", 5, 150_000),
            ("bytes=100-", 100, size - 1),
            ("bytes=100-99999999", 100, size - 1),
            ("bytes=-50", size - 50, size - 1),
            ("bytes=-99999999", 0, size - 1),
            (f"bytes={size - 1}-", size - 1, size - 1),
        ):
            with self.subTest(wanted=wanted):
                response, body = self.ask(wanted)

                self.assertEqual(response.status_code, 206)
                self.assertEqual(response["Content-Range"], f"bytes {start}-{end}/{size}")
                self.assertEqual(response["Content-Length"], str(end - start + 1))
                self.assertEqual(response["Content-Type"], "audio/wav")
                self.assertEqual(body, self.content[start : end + 1])

    def test_a_part_after_the_end_is_a_416(self):
        for wanted in (f"bytes={len(self.content)}-", "bytes=99999999-", "bytes=-0"):
            with self.subTest(wanted=wanted):
                response, body = self.ask(wanted)

                self.assertEqual(response.status_code, 416)
                self.assertEqual(response["Content-Range"], f"bytes */{len(self.content)}")
                self.assertEqual(body, b"")

    def test_everything_is_sent_when_no_part_is_understood(self):
        # Several parts, another unit and nonsense may be ignored (RFC 9110).
        for wanted in (None, "bytes=0-1,5-9", "lines=0-1", "bytes=-", "bytes=9-5", "bytes=a-b", "bytes=\u0661-", "bytes=" + "9" * 5000 + "-"):
            with self.subTest(wanted=wanted):
                response, body = self.ask(wanted)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Accept-Ranges"], "bytes")
                self.assertEqual(response["Content-Length"], str(len(self.content)))
                self.assertNotIn("Content-Range", response)
                self.assertEqual(body, self.content)

    def test_a_part_of_an_older_version_is_not_mixed_with_this_one(self):
        response, body = self.ask("bytes=0-1", **{"if-range": '"other"'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(body, self.content)

    def test_head_says_the_size_without_sending_anything(self):
        for wanted in (None, "bytes=0-1"):
            with self.subTest(wanted=wanted):
                response, body = self.ask(wanted, method="head")

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Accept-Ranges"], "bytes")
                self.assertEqual(response["Content-Length"], str(len(self.content)))
                self.assertEqual(body, b"")

    def test_a_part_of_an_unknown_file_is_still_a_404(self):
        Clip.objects.all().delete()

        self.assertEqual(self.ask("bytes=0-1")[0].status_code, 404)
