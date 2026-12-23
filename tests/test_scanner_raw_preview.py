from __future__ import annotations

from tests.scanner_fixtures import *
import struct
from types import SimpleNamespace
import numpy as np
from backend.app.domains.assets.asset_listing_query import AssetListQuery
from backend.app.domains.thumbnails.derivatives import (
    EMBEDDED_FULL_PREVIEW_METHOD,
    PILLOW_FULL_PREVIEW_METHOD,
    RAW_EMBEDDED_JPEG_SEGMENT_THUMBNAIL_METHOD,
    RAW_EMBEDDED_THUMBNAIL_METHOD,
    RAW_FULL_DECODE_PREVIEW_METHOD,
    RAW_MATCHED_PREVIEW_METHOD,
    apply_luminance_curve,
    fit_distribution_curve,
    full_preview_from_raw_with_method,
    full_preview_result,
    jpeg_thumbnail_from_image,
    match_raw_preview_to_camera_jpeg,
    raw_postprocess_image,
    thumbnail_from_raw_with_method,
)
from backend.app.preview_service import (
    cached_full_preview_matches_mode,
    public_preview_generation_method,
    thumbnail_artifact_is_readable,
)


class ScannerRawPreviewTest(unittest.TestCase):
    def test_raw_full_decode_mode_generates_matched_preview_when_embedded_jpeg_exists(self) -> None:
        class FakeThumbFormat:
            JPEG = "jpeg"

        class FakeThumb:
            format = FakeThumbFormat.JPEG
            data = jpeg_bytes((40, 30), (30, 40, 50))

        class FakeRaw:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def extract_thumb(self):
                return FakeThumb()

            def postprocess(self, **kwargs):
                self.postprocess_kwargs = kwargs
                return Image.new("RGB", (120, 80), (20, 30, 40))

        class FakeRawpy:
            ThumbFormat = FakeThumbFormat

            def imread(self, path):
                return FakeRaw()

        raw_path = Path("sample.ARW")
        embedded = full_preview_from_raw_with_method(
            raw_path,
            force_raw_full_decode=False,
            rawpy_loader=lambda: FakeRawpy(),
        )
        decoded = full_preview_from_raw_with_method(
            raw_path,
            force_raw_full_decode=True,
            rawpy_loader=lambda: FakeRawpy(),
        )

        self.assertIsNotNone(embedded)
        self.assertIsNotNone(decoded)
        self.assertEqual(EMBEDDED_FULL_PREVIEW_METHOD, embedded.generation_method)
        self.assertEqual((40, 30), (embedded.width, embedded.height))
        self.assertEqual(RAW_MATCHED_PREVIEW_METHOD, decoded.generation_method)
        self.assertEqual((40, 30), (decoded.width, decoded.height))

    def test_raw_embedded_jpeg_preview_applies_exif_orientation_for_portrait_images(self) -> None:
        output = io.BytesIO()
        image = Image.new("RGB", (120, 80), (30, 40, 50))
        exif = Image.Exif()
        exif[274] = 6
        image.save(output, format="JPEG", exif=exif)
        embedded_jpeg = output.getvalue()

        class FakeThumbFormat:
            JPEG = 1
            BITMAP = 2

        class FakeThumb:
            format = FakeThumbFormat.JPEG
            data = embedded_jpeg

        class FakeRaw:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def extract_thumb(self):
                return FakeThumb()

        class FakeRawpy:
            ThumbFormat = FakeThumbFormat

            def imread(self, path):
                return FakeRaw()

        thumbnail, method = thumbnail_from_raw_with_method(Path("portrait.ARW"), rawpy_loader=lambda: FakeRawpy())
        preview = full_preview_from_raw_with_method(Path("portrait.ARW"), rawpy_loader=lambda: FakeRawpy())

        self.assertEqual(RAW_EMBEDDED_THUMBNAIL_METHOD, method)
        self.assertIsNotNone(thumbnail)
        self.assertIsNotNone(preview)
        self.assertEqual(EMBEDDED_FULL_PREVIEW_METHOD, preview.generation_method)
        self.assertEqual((80, 120), (preview.width, preview.height))
        with Image.open(io.BytesIO(thumbnail)) as thumbnail_image:
            self.assertEqual((80, 120), thumbnail_image.size)
            self.assertIsNone(thumbnail_image.getexif().get(274))
        with Image.open(io.BytesIO(preview.data)) as preview_image:
            self.assertEqual((80, 120), preview_image.size)
            self.assertIsNone(preview_image.getexif().get(274))

    def test_raw_matched_preview_moves_neutral_decode_toward_embedded_jpeg(self) -> None:
        source = Image.new("RGB", (80, 60), (35, 45, 55))
        target = Image.new("RGB", (160, 120), (120, 95, 80))

        matched = match_raw_preview_to_camera_jpeg(source, target)

        self.assertEqual(source.size, matched.size)
        source_error = sum(abs(source.getpixel((0, 0))[i] - target.getpixel((0, 0))[i]) for i in range(3))
        matched_error = sum(abs(matched.getpixel((0, 0))[i] - target.getpixel((0, 0))[i]) for i in range(3))
        self.assertLess(matched_error, source_error)

    def test_raw_match_curve_uses_shadow_and_highlight_tails(self) -> None:
        source = np.concatenate(
            [
                np.zeros(256, dtype=np.float32),
                np.linspace(8, 247, 4096, dtype=np.float32),
                np.full(256, 255, dtype=np.float32),
            ]
        )
        target = np.concatenate(
            [
                np.full(256, 12, dtype=np.float32),
                np.linspace(24, 232, 4096, dtype=np.float32),
                np.full(256, 242, dtype=np.float32),
            ]
        )

        curve = fit_distribution_curve(source, target)
        mapped = curve[np.clip(np.rint(source), 0, 255).astype(np.uint8)]

        self.assertGreater(curve[0], 5)
        self.assertLess(curve[-1], 250)
        self.assertLess(abs(float(np.percentile(mapped, 0.02)) - float(np.percentile(target, 0.02))), 4)
        self.assertLess(abs(float(np.percentile(mapped, 99.98)) - float(np.percentile(target, 99.98))), 4)

    def test_raw_luminance_curve_can_lift_shadows_and_roll_highlights(self) -> None:
        curve = np.arange(256, dtype=np.float32)
        curve[0] = 12
        curve[1] = 16
        curve[254] = 240
        curve[255] = 242
        source = np.array([[[0, 0, 0], [255, 255, 255]]], dtype=np.float32)

        matched = apply_luminance_curve(source, curve)

        self.assertGreater(matched[0, 0, 0], 5)
        self.assertLess(matched[0, 1, 0], 250)

    def test_raw_matched_preview_crops_decode_border_before_matching(self) -> None:
        source = Image.new("RGB", (100, 80), (35, 45, 55))
        target = Image.new("RGB", (100, 80), (120, 105, 90))
        for x in range(source.width):
            for y in range(8):
                source.putpixel((x, y), (0, 0, 0))
        for x in range(92, source.width):
            for y in range(source.height):
                source.putpixel((x, y), (0, 0, 0))

        matched = match_raw_preview_to_camera_jpeg(source, target)

        self.assertLess(matched.width, source.width)
        self.assertLess(matched.height, source.height)
        top_left = matched.getpixel((0, 0))
        self.assertGreater(sum(top_left), 40)

    def test_raw_matched_preview_can_write_debug_intermediates(self) -> None:
        source = Image.new("RGB", (80, 60), (35, 45, 55))
        target = Image.new("RGB", (80, 60), (120, 95, 80))

        with temporary_directory() as tmp:
            debug_dir = Path(tmp) / "raw-match"
            matched = match_raw_preview_to_camera_jpeg(source, target, debug_dir=debug_dir)

            self.assertEqual(source.size, matched.size)
            self.assertTrue((debug_dir / "01_raw_half_decode.jpg").exists())
            self.assertTrue((debug_dir / "04_embedded_jpeg_target.jpg").exists())
            self.assertTrue((debug_dir / "08_final_distribution_match.jpg").exists())
            self.assertTrue((debug_dir / "debug.json").exists())

    def test_raw_embedded_jpeg_preview_can_use_rawpy_flip_for_portrait_images(self) -> None:
        output = io.BytesIO()
        Image.new("RGB", (120, 80), (30, 40, 50)).save(output, format="JPEG")
        embedded_jpeg = output.getvalue()

        class FakeThumbFormat:
            JPEG = 1
            BITMAP = 2

        class FakeThumb:
            format = FakeThumbFormat.JPEG
            data = embedded_jpeg

        class FakeRaw:
            class Sizes:
                flip = 5

            sizes = Sizes()

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def extract_thumb(self):
                return FakeThumb()

        class FakeRawpy:
            ThumbFormat = FakeThumbFormat

            def imread(self, path):
                return FakeRaw()

        thumbnail, method = thumbnail_from_raw_with_method(Path("portrait.ARW"), rawpy_loader=lambda: FakeRawpy())
        preview = full_preview_from_raw_with_method(Path("portrait.ARW"), rawpy_loader=lambda: FakeRawpy())

        self.assertEqual(RAW_EMBEDDED_THUMBNAIL_METHOD, method)
        self.assertIsNotNone(thumbnail)
        self.assertIsNotNone(preview)
        with Image.open(io.BytesIO(thumbnail)) as thumbnail_image:
            self.assertEqual((80, 120), thumbnail_image.size)
        with Image.open(io.BytesIO(preview.data)) as preview_image:
            self.assertEqual((80, 120), preview_image.size)

    def test_raw_jpeg_segment_preview_applies_tiff_orientation_for_portrait_images(self) -> None:
        def tiff_entry(tag: int, field_type: int, count: int, value: int) -> bytes:
            if field_type == 3 and count == 1:
                raw_value = struct.pack("<H", value) + b"\x00\x00"
            else:
                raw_value = struct.pack("<I", value)
            return struct.pack("<HHI4s", tag, field_type, count, raw_value)

        embedded_jpeg = jpeg_bytes((120, 80), (30, 40, 50))
        entry_count = 3
        ifd_offset = 8
        jpeg_offset = ifd_offset + 2 + entry_count * 12 + 4
        tiff_bytes = b"".join(
            [
                b"II",
                struct.pack("<HI", 42, ifd_offset),
                struct.pack("<H", entry_count),
                tiff_entry(274, 3, 1, 6),
                tiff_entry(513, 4, 1, jpeg_offset),
                tiff_entry(514, 4, 1, len(embedded_jpeg)),
                struct.pack("<I", 0),
                embedded_jpeg,
            ]
        )

        with temporary_directory() as temp_dir:
            raw_path = Path(temp_dir) / "portrait.DNG"
            raw_path.write_bytes(tiff_bytes)
            thumbnail, method = thumbnail_from_raw_with_method(raw_path, rawpy_loader=lambda: None)

        self.assertEqual(RAW_EMBEDDED_JPEG_SEGMENT_THUMBNAIL_METHOD, method)
        self.assertIsNotNone(thumbnail)
        with Image.open(io.BytesIO(thumbnail)) as thumbnail_image:
            self.assertEqual((80, 120), thumbnail_image.size)
            self.assertIsNone(thumbnail_image.getexif().get(274))

    def test_sony_arw_raw_is_indexed_as_image_without_thumbnail_requirement(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            raw_file = root / "A003.ARW"
            raw_file.write_bytes(b"SYNTHETIC-SONY-RAW-FIXTURE")

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            conn = service.require_conn()
            asset = conn.execute("SELECT * FROM assets").fetchone()
            embedding = conn.execute("SELECT * FROM embeddings").fetchone()
            artifacts = conn.execute("SELECT COUNT(*) AS count FROM derived_artifacts").fetchone()["count"]
            public_asset = service.list_assets(AssetListQuery(page_size=10))["items"][0]

            self.assertEqual("A003.ARW", asset["relative_path"])
            self.assertEqual("arw", asset["file_format"])
            self.assertEqual("image", asset["media_type"])
            self.assertIsNotNone(embedding)
            self.assertTrue(public_asset["is_raw"])
            self.assertEqual({embedding["embedding_id"]}, vector_store.point_ids("image_embeddings_v1"))
            self.assertEqual(0, artifacts)

    def test_sony_arw_raw_writes_thumbnail_when_rawpy_is_available(self) -> None:
        class FakeRaw:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def extract_thumb(self):
                raise RuntimeError("no embedded thumbnail")

            def postprocess(self, **kwargs):
                return Image.new("RGB", (160, 120), (12, 34, 56))

        class FakeRawpy:
            class ThumbFormat:
                JPEG = 1
                BITMAP = 2

            @staticmethod
            def imread(path: str):
                return FakeRaw()

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            raw_file = root / "A004.ARW"
            raw_file.write_bytes(b"SYNTHETIC-SONY-RAW-FIXTURE")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            with patch("backend.app.domains.scanner.scanner._load_rawpy", return_value=FakeRawpy):
                service.scan_root(library_root["root_id"])
                service.backfill_thumbnails(library_root["root_id"])

            conn = service.require_conn()
            artifact = conn.execute("SELECT * FROM derived_artifacts").fetchone()
            asset = conn.execute("SELECT asset_id FROM assets").fetchone()
            thumbnail = service.read_thumbnail(asset["asset_id"])

            self.assertIsNotNone(artifact)
            self.assertEqual("thumbnail", artifact["artifact_type"])
            self.assertFalse(artifact["encrypted"])
            self.assertTrue(str(artifact["artifact_path"]).startswith("thumbnails/asset_"))
            self.assertTrue(derived_artifact_path(service, artifact).exists())
            self.assertFalse((root / ".archivesystem").exists())
            self.assertIsNotNone(thumbnail)
            with Image.open(io.BytesIO(thumbnail)) as image:
                self.assertLessEqual(image.width, 512)
                self.assertLessEqual(image.height, 512)

    def test_raw_embedding_uses_generated_preview_file(self) -> None:
        class RecordingEmbedder(DeterministicLocalEmbedder):
            def __init__(self):
                super().__init__("local_deterministic_image_v1", 32)
                self.paths: list[Path] = []

            def embed_files_batch(self, items):
                self.paths.extend(path for path, _signature in items)
                return super().embed_files_batch(items)

        class FakeRaw:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def extract_thumb(self):
                raise RuntimeError("no embedded thumbnail")

            def postprocess(self, **kwargs):
                return Image.new("RGB", (160, 120), (12, 34, 56))

        class FakeRawpy:
            class ThumbFormat:
                JPEG = 1
                BITMAP = 2

            @staticmethod
            def imread(path: str):
                return FakeRaw()

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            raw_file = root / "A004B.ARW"
            raw_file.write_bytes(b"SYNTHETIC-SONY-RAW-FIXTURE")

            embedder = RecordingEmbedder()
            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.embedder = embedder
            service.unlock()
            library_root = service.add_root(str(root))
            with patch("backend.app.domains.scanner.scanner._load_rawpy", return_value=FakeRawpy):
                service.scan_root(library_root["root_id"])
                service.backfill_embeddings(library_root["root_id"])

            self.assertEqual(1, len(embedder.paths))
            self.assertIn("derived", embedder.paths[0].parts)
            self.assertEqual("A004B.ARW", raw_file.name)

    def test_preview_file_streams_browser_images_without_exposing_paths_in_asset_payload(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            photo = root / "A005.jpg"
            write_synthetic_jpeg(photo, (90, 110, 120))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            asset = service.list_assets(AssetListQuery(page_size=10))["items"][0]
            preview = service.preview_file(asset["asset_id"])

            self.assertIsNotNone(preview)
            preview_path, media_type = preview
            self.assertEqual(photo.resolve(), preview_path)
            self.assertEqual("image/jpeg", media_type)
            self.assertNotIn("root_path", asset)
            self.assertNotIn(str(root), str(asset))

    def test_full_preview_is_generated_and_reused_before_preview_route(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            photo = root / "preview.jpg"
            write_synthetic_jpeg(photo, (120, 80, 40))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            asset = service.list_assets(AssetListQuery(page_size=10))["items"][0]
            self.assertEqual("indexed", asset["embedding_status"])

            result = service.ensure_full_preview(asset["asset_id"])
            self.assertEqual("ready", result["status"])
            self.assertFalse(result["cached"])
            self.assertEqual("pillow", result["generation_method"])
            self.assertGreater(result["width"], 0)
            self.assertGreater(result["height"], 0)
            conn = service.require_conn()
            artifact = conn.execute(
                "SELECT artifact_type, relative_path, artifact_path, generation_method, width, height FROM derived_artifacts WHERE artifact_type='full_preview'"
            ).fetchone()
            self.assertEqual("full_preview", artifact["artifact_type"])
            self.assertEqual(PILLOW_FULL_PREVIEW_METHOD, artifact["generation_method"])
            self.assertEqual(result["width"], artifact["width"])
            self.assertEqual(result["height"], artifact["height"])
            self.assertTrue(str(artifact["artifact_path"]).startswith("previews/asset_"))
            self.assertTrue(derived_artifact_path(service, artifact).exists())
            self.assertFalse((root / ".archivesystem").exists())

            preview_path, media_type = service.preview_file(asset["asset_id"])
            self.assertEqual("image/jpeg", media_type)
            self.assertEqual(service.settings.derived_dir, preview_path.parent.parent)

            cached = service.ensure_full_preview(asset["asset_id"])
            self.assertTrue(cached["cached"])

            conn.execute("UPDATE derived_artifacts SET generation_method='pillow' WHERE artifact_type='full_preview'")
            conn.commit()
            refreshed = service.ensure_full_preview(asset["asset_id"])
            self.assertFalse(refreshed["cached"])
            self.assertEqual("pillow", refreshed["generation_method"])
            refreshed_artifact = conn.execute("SELECT generation_method FROM derived_artifacts WHERE artifact_type='full_preview'").fetchone()
            self.assertEqual(PILLOW_FULL_PREVIEW_METHOD, refreshed_artifact["generation_method"])

            with self.assertRaises(ValueError):
                service.ensure_full_preview(asset["asset_id"], mode="unsupported")

    def test_pillow_full_preview_applies_exif_orientation_for_portrait_images(self) -> None:
        with temporary_directory() as temp_dir:
            photo = Path(temp_dir) / "portrait-orientation.jpg"
            image = Image.new("RGB", (120, 80), (80, 120, 160))
            exif = Image.Exif()
            exif[274] = 6
            image.save(photo, format="JPEG", exif=exif)

            result = full_preview_result(photo)

            self.assertIsNotNone(result)
            self.assertEqual(PILLOW_FULL_PREVIEW_METHOD, result.generation_method)
            self.assertEqual((80, 120), (result.width, result.height))
            with Image.open(io.BytesIO(result.data)) as preview:
                self.assertEqual((80, 120), preview.size)
            with Image.open(photo) as source:
                thumbnail_bytes = jpeg_thumbnail_from_image(source)
            with Image.open(io.BytesIO(thumbnail_bytes)) as thumbnail:
                self.assertEqual((80, 120), thumbnail.size)

    def test_raw_full_decode_uses_rawpy_orientation_for_portrait_images(self) -> None:
        postprocess_calls: list[dict] = []

        class FakeRaw:
            class Sizes:
                flip = 6

            sizes = Sizes()
            postprocess_kwargs = None

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def extract_thumb(self):
                raise RuntimeError("force full decode")

            def postprocess(self, **kwargs):
                self.postprocess_kwargs = kwargs
                postprocess_calls.append(kwargs)
                return Image.new("RGB", (80, 120), (100, 120, 140))

        class FakeRawpy:
            class ThumbFormat:
                JPEG = 1
                BITMAP = 2

            def imread(self, path):
                return FakeRaw()

        result = full_preview_from_raw_with_method(
            Path("portrait.ARW"),
            force_raw_full_decode=True,
            rawpy_loader=lambda: FakeRawpy(),
        )

        self.assertIsNotNone(result)
        self.assertEqual(RAW_FULL_DECODE_PREVIEW_METHOD, result.generation_method)
        self.assertNotIn("user_flip", postprocess_calls[0])
        self.assertEqual((80, 120), (result.width, result.height))
        with Image.open(io.BytesIO(result.data)) as preview:
            self.assertEqual((80, 120), preview.size)

    def test_raw_full_decode_does_not_rotate_rawpy_oriented_output_again(self) -> None:
        class FakeRaw:
            class Sizes:
                flip = 3

            sizes = Sizes()

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def extract_thumb(self):
                raise RuntimeError("force full decode")

            def postprocess(self, **kwargs):
                image = Image.new("RGB", (12, 8), (20, 20, 20))
                image.putpixel((0, 0), (250, 0, 0))
                image.putpixel((11, 7), (0, 0, 250))
                return image

        class FakeRawpy:
            class ThumbFormat:
                JPEG = 1
                BITMAP = 2

            def imread(self, path):
                return FakeRaw()

        result = full_preview_from_raw_with_method(
            Path("landscape.ARW"),
            force_raw_full_decode=True,
            rawpy_loader=lambda: FakeRawpy(),
        )

        self.assertIsNotNone(result)
        with Image.open(io.BytesIO(result.data)) as preview:
            top_left = preview.getpixel((0, 0))
            bottom_right = preview.getpixel((preview.width - 1, preview.height - 1))
        self.assertGreater(top_left[0], top_left[2])
        self.assertGreater(bottom_right[2], bottom_right[0])

    def test_raw_postprocess_skips_amaze_when_libraw_lacks_it(self) -> None:
        class FakeRaw:
            def postprocess(self, **kwargs):
                self.kwargs = kwargs
                return Image.new("RGB", (4, 4))

        def decode_kwargs(supported: bool | None) -> dict:
            raw = FakeRaw()
            rawpy = SimpleNamespace(DemosaicAlgorithm=SimpleNamespace(AMAZE=SimpleNamespace(isSupported=supported)))
            raw_postprocess_image(raw, half_size=False, rawpy=rawpy)
            return raw.kwargs

        self.assertNotIn("demosaic_algorithm", decode_kwargs(False))
        self.assertIn("demosaic_algorithm", decode_kwargs(True))
        self.assertIn("demosaic_algorithm", decode_kwargs(None))

    def test_raw_full_decode_cache_method_is_versioned_without_changing_public_method(self) -> None:
        self.assertFalse(cached_full_preview_matches_mode("embedded_preview_exif_oriented", "best"))
        self.assertTrue(cached_full_preview_matches_mode(EMBEDDED_FULL_PREVIEW_METHOD, "best"))
        self.assertEqual("embedded_preview", public_preview_generation_method(EMBEDDED_FULL_PREVIEW_METHOD))
        self.assertFalse(cached_full_preview_matches_mode("raw_full_decode", "raw_full_decode"))
        self.assertFalse(cached_full_preview_matches_mode("raw_full_decode_oriented", "raw_full_decode"))
        self.assertFalse(cached_full_preview_matches_mode("raw_full_decode_camera_oriented_v2", "raw_full_decode"))
        self.assertFalse(cached_full_preview_matches_mode("raw_full_decode_explicit_orientation_v3", "raw_full_decode"))
        self.assertFalse(cached_full_preview_matches_mode("raw_full_decode_rawpy_orientation_v4", "raw_full_decode"))
        self.assertFalse(cached_full_preview_matches_mode("raw_full_decode_rawpy_orientation_v5", "raw_full_decode"))
        self.assertFalse(cached_full_preview_matches_mode("raw_jpeg_matched_preview_v1", "raw_full_decode"))
        self.assertFalse(cached_full_preview_matches_mode("raw_jpeg_matched_preview_v2", "raw_full_decode"))
        self.assertTrue(cached_full_preview_matches_mode(RAW_FULL_DECODE_PREVIEW_METHOD, "raw_full_decode"))
        self.assertTrue(cached_full_preview_matches_mode(RAW_MATCHED_PREVIEW_METHOD, "raw_full_decode"))
        self.assertEqual("raw_full_decode", public_preview_generation_method(RAW_FULL_DECODE_PREVIEW_METHOD))
        self.assertEqual("raw_matched_preview", public_preview_generation_method(RAW_MATCHED_PREVIEW_METHOD))

    def test_legacy_raw_embedded_thumbnail_cache_is_not_served(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            settings = make_settings(base / "app_data")
            settings.derived_dir.mkdir(parents=True, exist_ok=True)
            thumbnail_path = Path("thumbnails") / "legacy.jpg"
            target = settings.derived_dir / thumbnail_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(jpeg_bytes((512, 342), (20, 30, 40)))

            legacy_row = {
                "thumbnail_path": str(thumbnail_path),
                "artifact_path": str(thumbnail_path),
                "generation_method": "raw_embedded_preview",
                "sidecar_path": str(settings.derived_dir),
            }
            current_row = dict(legacy_row)
            current_row["generation_method"] = RAW_EMBEDDED_THUMBNAIL_METHOD

            self.assertFalse(thumbnail_artifact_is_readable(settings, legacy_row))
            self.assertTrue(thumbnail_artifact_is_readable(settings, current_row))


if __name__ == "__main__":
    unittest.main()
