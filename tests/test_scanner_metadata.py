from __future__ import annotations

import subprocess
import time

from tests.scanner_fixtures import *
from backend.app.domains.assets.asset_listing_query import AssetFilterQuery, AssetListQuery
from backend.app.infrastructure.exiftool.metadata import ExifToolStayOpenSession


class ScannerMetadataTest(unittest.TestCase):
    def test_exiftool_stay_open_session_extracts_batch_without_restart(self) -> None:
        class FakeStdin:
            def __init__(self) -> None:
                self.writes: list[str] = []

            def write(self, text: str) -> None:
                self.writes.append(text)

            def flush(self) -> None:
                pass

            def close(self) -> None:
                pass

        class FakeStdout:
            def __init__(self, lines: list[str]) -> None:
                self.lines = iter(lines)

            def readline(self) -> str:
                return next(self.lines, "")

        class FakeProcess:
            def __init__(self, stdout_lines: list[str]) -> None:
                self.stdin = FakeStdin()
                self.stdout = FakeStdout(stdout_lines)
                self.stderr = None

            def wait(self, timeout: float | None = None) -> int:
                return 0

            def terminate(self) -> None:
                pass

            def kill(self) -> None:
                pass

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            exiftool = base / "exiftool.exe"
            exiftool.write_text("", encoding="utf-8")
            raw_path = base / "raw.ARW"
            raw_path.write_text("raw", encoding="utf-8")
            stdout_lines = [
                json.dumps([{"SourceFile": str(raw_path), "EXIF:Make": "SONY", "File:FileTypeExtension": "ARW"}]) + "\n",
                "{ready}\n",
            ]
            fake_process = FakeProcess(stdout_lines)

            with patch("backend.app.infrastructure.exiftool.metadata.subprocess.Popen", return_value=fake_process) as popen:
                with ExifToolStayOpenSession(exiftool) as session:
                    result = session.extract_batch([raw_path])

            self.assertEqual(1, popen.call_count)
            self.assertIs(popen.call_args.kwargs["stderr"], subprocess.DEVNULL)
            self.assertEqual("SONY", result[raw_path][0]["camera_make"])
            self.assertEqual("arw", result[raw_path][0]["file_format"])
            stdin_text = "".join(fake_process.stdin.writes)
            self.assertIn("-execute", stdin_text)
            self.assertIn("-stay_open\nFalse", stdin_text)

    def test_exiftool_stay_open_timeout_marks_batch_failed(self) -> None:
        class FakeStdin:
            def write(self, text: str) -> None:
                pass

            def flush(self) -> None:
                pass

            def close(self) -> None:
                pass

        class SlowStdout:
            def readline(self) -> str:
                time.sleep(0.1)
                return ""

        class FakeProcess:
            def __init__(self) -> None:
                self.stdin = FakeStdin()
                self.stdout = SlowStdout()
                self.terminated = False

            def wait(self, timeout: float | None = None) -> int:
                return 0

            def terminate(self) -> None:
                self.terminated = True

            def kill(self) -> None:
                self.terminated = True

        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            exiftool = base / "exiftool.exe"
            exiftool.write_text("", encoding="utf-8")
            raw_path = base / "raw.ARW"
            raw_path.write_text("raw", encoding="utf-8")
            fake_process = FakeProcess()

            with patch("backend.app.infrastructure.exiftool.metadata.subprocess.Popen", return_value=fake_process):
                with ExifToolStayOpenSession(exiftool, batch_timeout_seconds=0.01) as session:
                    result = session.extract_batch([raw_path])

            self.assertTrue(fake_process.terminated)
            self.assertIn("timed out", result[raw_path][1] or "")

    def test_exiftool_metadata_is_normalized_for_raw_photo_fields(self) -> None:
        metadata = normalize_exiftool_record(
            {
                "Make": "SONY",
                "Model": "ILCE-7RM5",
                "LensModel": "FE 24-70mm F2.8 GM II",
                "DateTimeOriginal": "2026:05:04 10:11:12",
                "FileTypeExtension": "ARW",
                "ISO": 400,
                "FNumber": 2.8,
                "ExposureTime": 0.004,
                "FocalLength": 35,
                "ImageWidth": 9504,
                "ImageHeight": 6336,
            }
        )

        self.assertEqual("SONY", metadata["camera_make"])
        self.assertEqual("ILCE-7RM5", metadata["camera_model"])
        self.assertEqual("FE 24-70mm F2.8 GM II", metadata["lens_model"])
        self.assertEqual("2026-05-04 10:11:12", metadata["shot_at"])
        self.assertEqual("arw", metadata["file_format"])
        self.assertEqual("400", metadata["iso"])

    def test_shutter_speed_uses_exposure_time_not_exposure_compensation(self) -> None:
        metadata = normalize_exiftool_record(
            {
                "ExposureCompensation": -0.7,
                "ShutterSpeed": 0,
                "FocalLength": 0.2,
            }
        )

        self.assertNotIn("shutter_speed", metadata)
        self.assertEqual("20", metadata["focal_length"])

    def test_grouped_exiftool_fields_prefer_standard_exif_over_sony_makernotes(self) -> None:
        metadata = normalize_exiftool_record(
            {
                "IFD0:Make": "SONY",
                "IFD0:Model": "ILCE-7M5",
                "ExifIFD:ExposureTime": 0.00625,
                "Sony:ExposureTime": 10.94927,
                "ExifIFD:FocalLength": 70,
                "Sony:FocalLength": 0.3,
                "File:FileTypeExtension": "ARW",
            }
        )

        self.assertEqual("0.00625", metadata["shutter_speed"])
        self.assertEqual("70", metadata["focal_length"])
        self.assertEqual("arw", metadata["file_format"])

    def test_exif_grouped_raw_fields_are_normalized_for_status_panel(self) -> None:
        metadata = normalize_exiftool_record(
            {
                "EXIF:Make": "SONY",
                "EXIF:Model": "ILCE-7RM5",
                "EXIF:LensModel": "FE 35mm F1.4 GM",
                "EXIF:DateTimeOriginal": "2026:05:04 10:11:12",
                "EXIF:ISO": 800,
                "EXIF:FNumber": 1.4,
                "EXIF:ExposureTime": 0.002,
                "EXIF:FocalLength": "35 mm",
            }
        )

        self.assertEqual("SONY", metadata["camera_make"])
        self.assertEqual("ILCE-7RM5", metadata["camera_model"])
        self.assertEqual("FE 35mm F1.4 GM", metadata["lens_model"])
        self.assertEqual("2026-05-04 10:11:12", metadata["shot_at"])
        self.assertEqual("800", metadata["iso"])
        self.assertEqual("1.4", metadata["aperture"])
        self.assertEqual("0.002", metadata["shutter_speed"])
        self.assertEqual("35", metadata["focal_length"])

    def test_metadata_failure_status_is_preserved_after_embedding_success(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "metadata-warning.jpg", (10, 20, 30))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            with patch("backend.app.domains.scanner.scanner.extract_metadata", return_value=({"camera_make": "SONY"}, "metadata warning")):
                service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            conn = service.require_conn()
            asset = conn.execute("SELECT scan_status, scan_error FROM assets").fetchone()
            embedding = conn.execute("SELECT embedding_id FROM embeddings").fetchone()

            self.assertEqual("metadata_only", asset["scan_status"])
            self.assertEqual("metadata warning", asset["scan_error"])
            self.assertIsNotNone(embedding)

    def test_metadata_backfill_skips_assets_that_already_have_normal_exif(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "complete.jpg", (10, 20, 30))
            write_synthetic_jpeg(root / "missing.jpg", (30, 20, 10))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"], extract_metadata=False)

            conn = service.require_conn()
            complete = conn.execute("SELECT asset_id FROM assets WHERE relative_path='complete.jpg'").fetchone()
            incomplete = conn.execute("SELECT asset_id FROM assets WHERE relative_path='missing.jpg'").fetchone()
            self.assertIsNotNone(complete)
            self.assertIsNotNone(incomplete)
            conn.execute(
                """
                UPDATE assets
                SET camera_make='SONY',
                    camera_model='ILCE-7RM5',
                    lens_model='FE 35mm',
                    shot_at='2026-05-04 10:11:12',
                    scan_status='indexed'
                WHERE asset_id=?
                """,
                (complete["asset_id"],),
            )
            conn.execute(
                "INSERT INTO asset_metadata(asset_id, key, value) VALUES (?, 'iso', '400')",
                (complete["asset_id"],),
            )
            conn.execute(
                """
                UPDATE assets
                SET camera_make='SONY',
                    camera_model='ZV-E1',
                    shot_at='2026-05-04 10:11:12',
                    scan_status='metadata_pending'
                WHERE asset_id=?
                """,
                (incomplete["asset_id"],),
            )
            conn.commit()

            def fake_metadata(path, _exiftool_path=None):
                return (
                    {
                        "camera_make": "SONY",
                        "camera_model": "ZV-E1",
                        "lens_model": "FE 24-70mm",
                        "shot_at": "2026-05-04 10:11:12",
                        "file_format": path.suffix.lower().lstrip("."),
                        "iso": "200",
                        "aperture": "2.8",
                        "shutter_speed": "0.01",
                        "focal_length": "35",
                    },
                    None,
                )

            with patch("backend.app.domains.scanner.scanner.extract_metadata", side_effect=fake_metadata) as metadata_mock:
                result = service.backfill_metadata(library_root["root_id"])

            self.assertEqual(1, result["total_files"])
            self.assertEqual(["missing.jpg"], [call.args[0].name for call in metadata_mock.call_args_list])
            coverage = service.metadata_coverage(root_id=library_root["root_id"])
            self.assertEqual(2, coverage["read_images"])
            self.assertEqual(2, coverage["total_images"])
            self.assertEqual(0, coverage["missing_images"])

    def test_asset_list_filters_by_core_metadata(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            (root / "sub").mkdir()
            write_synthetic_jpeg(root / "sony.jpg", (10, 20, 30))
            write_synthetic_jpeg(root / "sub" / "canon.jpg", (30, 20, 10))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_thumbnails(library_root["root_id"])
            conn = service.require_conn()
            conn.execute(
                "UPDATE assets SET camera_make='SONY', camera_model='ILCE-7RM5', lens_model='FE 35mm', shot_at='2026-05-04 10:00:00' WHERE relative_path='sony.jpg'"
            )
            conn.execute(
                "UPDATE assets SET camera_make='Canon', camera_model='R5', lens_model='RF 50mm', shot_at='2025-01-01 10:00:00' WHERE relative_path='sub/canon.jpg'"
            )
            conn.commit()

            results = service.list_assets(
                AssetListQuery(
                    filters=AssetFilterQuery(camera_make="SONY", shot_from="2026-01-01", shot_to="2026-12-31"),
                    page_size=10,
                )
            )
            self.assertEqual(["sony.jpg"], [item["relative_path"] for item in results["items"]])

            facets = service.metadata_facets()
            self.assertIn({"value": "SONY", "count": 1}, facets["camera_makes"])
            scoped_facets = service.metadata_facets(root_id=library_root["root_id"], folder_path="sub", media_types=["image"])
            self.assertEqual([{"value": "Canon", "count": 1}], scoped_facets["camera_makes"])

    def test_asset_filters_support_multi_include_and_exclude(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "alpha.jpg", (10, 30, 90))
            write_synthetic_jpeg(root / "beta.jpg", (90, 30, 10))
            Image.new("RGB", (96, 64), (20, 80, 40)).save(root / "gamma.png", format="PNG")

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            conn = service.require_conn()
            conn.execute("UPDATE assets SET camera_model='A7V', lens_model='35GM', shot_at='2026-01-04 12:00:00' WHERE relative_path='alpha.jpg'")
            conn.execute("UPDATE assets SET camera_model='ZVE1', lens_model='24GM', shot_at='2026-02-05 12:00:00' WHERE relative_path='beta.jpg'")
            conn.execute("UPDATE assets SET camera_model='A7V', lens_model='50GM', shot_at='2025-01-04 12:00:00' WHERE relative_path='gamma.png'")
            conn.commit()

            included = service.list_assets(
                AssetListQuery(
                    filters=AssetFilterQuery(root_id=library_root["root_id"], camera_model_include=["A7V"]),
                    page_size=10,
                )
            )["items"]
            excluded = service.list_assets(
                AssetListQuery(
                    filters=AssetFilterQuery(root_id=library_root["root_id"], camera_model_exclude=["A7V"]),
                    page_size=10,
                )
            )["items"]
            jpg_only = service.list_assets(
                AssetListQuery(
                    filters=AssetFilterQuery(root_id=library_root["root_id"], file_format_include=["jpg"]),
                    page_size=10,
                )
            )["items"]
            not_january = service.list_assets(
                AssetListQuery(
                    filters=AssetFilterQuery(root_id=library_root["root_id"], shot_month_exclude=["01"]),
                    page_size=10,
                )
            )["items"]
            year_and_day = service.list_assets(
                AssetListQuery(
                    filters=AssetFilterQuery(
                        root_id=library_root["root_id"],
                        shot_year_include=["2026"],
                        shot_day_include=["04"],
                    ),
                    page_size=10,
                )
            )["items"]

            self.assertEqual(["alpha.jpg", "gamma.png"], sorted(item["relative_path"] for item in included))
            self.assertEqual(["beta.jpg"], [item["relative_path"] for item in excluded])
            self.assertEqual(["alpha.jpg", "beta.jpg"], sorted(item["relative_path"] for item in jpg_only))
            self.assertEqual(["beta.jpg"], [item["relative_path"] for item in not_january])
            self.assertEqual(["alpha.jpg"], [item["relative_path"] for item in year_and_day])


if __name__ == "__main__":
    unittest.main()
