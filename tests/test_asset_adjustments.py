from __future__ import annotations

import inspect
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
from PIL import Image

from backend.app.core.config import Settings
from backend.app.domains.assets import adjustments
from backend.app.domains.assets import adjustment_presets
from backend.app.domains.assets import adjustment_rendering
from backend.app.infrastructure.sqlite.migrations import migrate_schema
from backend.app.infrastructure.sqlite.schema import SCHEMA


class AssetAdjustmentTests(unittest.TestCase):
    def test_migration_creates_adjustment_table_idempotently(self) -> None:
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = dict_factory
        conn.executescript(SCHEMA)
        migrate_schema(conn)
        migrate_schema(conn)

        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='asset_adjustments'").fetchone()
        self.assertIsNotNone(row)
        preset_row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='adjustment_presets'").fetchone()
        self.assertIsNotNone(preset_row)
        ledger = conn.execute("SELECT version, name FROM schema_migrations WHERE version=52001").fetchone()
        self.assertEqual(ledger, {"version": 52001, "name": "asset_adjustments_table"})
        preset_ledger = conn.execute("SELECT version, name FROM schema_migrations WHERE version=55001").fetchone()
        self.assertEqual(preset_ledger, {"version": 55001, "name": "adjustment_presets_table"})

    def test_adjustment_normalization_clamps_and_locks_curve_endpoints(self) -> None:
        normalized = adjustments.normalize_adjustments(
            {
                "temperature_kelvin": 100000,
                "tint": -500,
                "exposure_ev": 9,
                "contrast": -250,
                "saturation": 250,
                "curves": {"luma": [{"x": 65535, "y": 12}, {"x": 12.2, "y": 70000}]},
            }
        )

        self.assertEqual(normalized["temperature_kelvin"], 50000.0)
        self.assertEqual(normalized["tint"], -150.0)
        self.assertEqual(normalized["exposure_ev"], 5.0)
        self.assertEqual(normalized["contrast"], -100.0)
        self.assertEqual(normalized["saturation"], 100.0)
        self.assertEqual(normalized["curves"]["luma"][0], {"x": 0, "y": 0})
        self.assertEqual(normalized["curves"]["luma"][-1], {"x": 65535, "y": 65535})
        self.assertIn({"x": 12, "y": 65535}, normalized["curves"]["luma"])

    def test_adjustment_group_resets_keep_unrelated_values(self) -> None:
        baseline = {"temperature_kelvin": 6100, "tint": 12, "source": "test", "working_domain": "scene-linear"}
        payload = {
            "temperature_kelvin": 7200,
            "tint": -20,
            "exposure_ev": 1.25,
            "contrast": 18,
            "saturation": -12,
            "curves": {"luma": [{"x": 12000, "y": 18000}]},
        }

        white_balance = adjustments.reset_white_balance(payload, baseline)
        self.assertEqual(white_balance["temperature_kelvin"], 6100.0)
        self.assertEqual(white_balance["tint"], 12.0)
        self.assertEqual(white_balance["exposure_ev"], 1.25)

        basic = adjustments.reset_basic_adjustments(payload, baseline)
        self.assertEqual(basic["temperature_kelvin"], 7200.0)
        self.assertEqual(basic["exposure_ev"], 0.0)
        self.assertEqual(basic["contrast"], 0.0)
        self.assertEqual(basic["saturation"], 0.0)
        self.assertIn({"x": 12000, "y": 18000}, basic["curves"]["luma"])

        curves = adjustments.reset_curves(payload, baseline)
        self.assertEqual(curves["temperature_kelvin"], 7200.0)
        self.assertEqual(curves["curves"]["luma"], adjustments.default_adjustments(baseline)["curves"]["luma"])

    def test_adjustment_presets_crud_saves_complete_adjustments(self) -> None:
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = dict_factory
        conn.executescript(SCHEMA)
        migrate_schema(conn)

        created = adjustment_presets.create_adjustment_preset(
            conn,
            "Warm punch",
            {"temperature_kelvin": 7000, "tint": 9, "exposure_ev": 0.4, "contrast": 15, "saturation": 8},
        )
        conn.commit()

        self.assertEqual(created["name"], "Warm punch")
        self.assertEqual(created["adjustments"]["temperature_kelvin"], 7000.0)
        self.assertEqual(created["adjustments"]["contrast"], 15.0)
        self.assertEqual(created["adjustments"]["curves"]["luma"][0], {"x": 0, "y": 0})
        self.assertEqual(len(adjustment_presets.list_adjustment_presets(conn)), 1)

        updated = adjustment_presets.update_adjustment_preset(
            conn,
            created["preset_id"],
            name="Cooler",
            adjustments={**created["adjustments"], "temperature_kelvin": 4800, "saturation": -5},
        )
        conn.commit()
        self.assertEqual(updated["name"], "Cooler")
        self.assertEqual(updated["adjustments"]["temperature_kelvin"], 4800.0)
        self.assertEqual(updated["adjustments"]["saturation"], -5.0)

        deleted = adjustment_presets.delete_adjustment_preset(conn, created["preset_id"])
        conn.commit()
        self.assertTrue(deleted["deleted"])
        self.assertEqual(adjustment_presets.list_adjustment_presets(conn), [])

    def test_apply_adjustment_preset_to_assets_skips_non_images(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = self._settings(root)
            conn = self._make_library(root)
            self._insert_asset(conn, "target-image", "target.jpg", "jpg", "image")
            self._insert_asset(conn, "target-video", "clip.mp4", "mp4", "video")
            preset = adjustment_presets.create_adjustment_preset(
                conn,
                "Apply me",
                {"temperature_kelvin": 4500, "tint": -4, "exposure_ev": -0.25, "contrast": 9, "saturation": 11},
            )
            conn.commit()
            old_path = settings.derived_dir / adjustments.write_adjusted_preview_artifact(settings, conn, "target-image", b"old-preview", (2, 2))

            result = adjustment_presets.apply_adjustment_preset_to_assets(
                settings,
                conn,
                preset["preset_id"],
                ["target-image", "target-video", "missing-id"],
            )

            self.assertEqual(result["applied"], 1)
            self.assertEqual(result["skipped"], 2)
            self.assertEqual(
                result["results"],
                [
                    {"asset_id": "target-image", "status": "applied"},
                    {"asset_id": "target-video", "status": "skipped", "reason": "unsupported_media_type"},
                    {"asset_id": "missing-id", "status": "skipped", "reason": "not_found"},
                ],
            )
            applied = adjustments.get_asset_adjustments(conn, "target-image", settings)
            self.assertEqual(applied["adjustments"]["temperature_kelvin"], 4500.0)
            self.assertEqual(applied["adjustments"]["saturation"], 11.0)
            self.assertIsNone(adjustments.adjusted_preview_file(settings, conn, "target-image"))
            self.assertFalse(old_path.exists())

    def test_copy_adjustments_copies_images_and_skips_unsupported_targets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = self._settings(root)
            conn = self._make_library(root)
            self._insert_asset(conn, "target-image", "target.jpg", "jpg", "image")
            self._insert_asset(conn, "target-video", "clip.mp4", "mp4", "video")
            self._insert_asset(conn, "target-missing", "offline.jpg", "jpg", "image", file_status="missing")
            adjustments.save_asset_adjustments(
                conn,
                "asset-1",
                {"temperature_kelvin": 6800, "tint": 5, "exposure_ev": 0.8, "contrast": 12, "saturation": 6},
                settings,
            )
            old_path = settings.derived_dir / adjustments.write_adjusted_preview_artifact(settings, conn, "target-image", b"old-preview", (2, 2))
            self.assertTrue(old_path.exists())

            result = adjustments.copy_asset_adjustments(
                settings,
                conn,
                "asset-1",
                ["target-image", "target-video", "missing-id", "target-missing"],
            )

            self.assertEqual(result["copied"], 1)
            self.assertEqual(result["skipped"], 3)
            self.assertEqual(
                result["results"],
                [
                    {"asset_id": "target-image", "status": "copied"},
                    {"asset_id": "target-video", "status": "skipped", "reason": "unsupported_media_type"},
                    {"asset_id": "missing-id", "status": "skipped", "reason": "not_found"},
                    {"asset_id": "target-missing", "status": "skipped", "reason": "missing_file"},
                ],
            )
            copied = adjustments.get_asset_adjustments(conn, "target-image", settings)
            self.assertEqual(copied["adjustments"]["exposure_ev"], 0.8)
            self.assertEqual(copied["adjustments"]["contrast"], 12.0)
            self.assertIsNone(adjustments.adjusted_preview_file(settings, conn, "target-image"))
            self.assertFalse(old_path.exists())

    def test_save_reset_and_render_non_raw_adjusted_preview(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            conn = self._make_library(root)
            source = root / "library" / "image.jpg"
            source.parent.mkdir(parents=True)
            Image.new("RGB", (16, 12), (80, 120, 160)).save(source)

            saved = adjustments.save_asset_adjustments(conn, "asset-1", {"exposure": 0.5, "curves": {"luma": [{"x": 0, "y": 0}, {"x": 65535, "y": 65535}]}})
            self.assertFalse(saved["is_default"])

            result = adjustments.render_adjusted_preview(self._settings(root), conn, "asset-1")
            self.assertEqual(result["status"], "ready")
            self.assertEqual(result["generation_method"], adjustments.ADJUSTED_PREVIEW_METHOD)
            self.assertTrue((root / "app" / "derived" / result["relative_path"]).exists())
            self.assertEqual(result["histogram"]["bins"], 256)
            self.assertEqual(len(result["histogram"]["r"]), 256)
            self.assertEqual(len(result["histogram"]["g"]), 256)
            self.assertEqual(len(result["histogram"]["b"]), 256)
            self.assertGreater(result["histogram"]["max_count"], 0)

            preview = adjustments.adjusted_preview_file(self._settings(root), conn, "asset-1")
            self.assertIsNotNone(preview)
            reset = adjustments.reset_asset_adjustments(conn, self._settings(root), "asset-1")
            self.assertTrue(reset["is_default"])
            self.assertIsNone(adjustments.adjusted_preview_file(self._settings(root), conn, "asset-1"))

    def test_16bit_helpers_keep_float_precision_until_export(self) -> None:
        arr = np.full((2, 2, 3), 32768, dtype=np.float32)
        pre = adjustments.apply_pre_match_adjustments(arr, {"temperature_kelvin": 6200, "tint": 10, "exposure_ev": 1, "contrast": 15})
        post = adjustments.apply_post_match_adjustments(
            pre,
            {
                "saturation": 25,
                "curves": {
                    "luma": [{"x": 0, "y": 0}, {"x": 32768, "y": 40000}, {"x": 65535, "y": 65535}],
                    "r": [{"x": 0, "y": 0}, {"x": 65535, "y": 65535}],
                    "g": [{"x": 0, "y": 0}, {"x": 65535, "y": 65535}],
                    "b": [{"x": 0, "y": 0}, {"x": 65535, "y": 65535}],
                },
            },
        )

        self.assertEqual(pre.dtype, np.float32)
        self.assertEqual(post.dtype, np.float32)
        self.assertGreaterEqual(post.max(), pre.max())
        self.assertEqual(adjustments.curve_lut_16([{"x": 0, "y": 0}, {"x": 65535, "y": 65535}]).shape, (65536,))

    def test_16bit_distribution_match_uses_soft_black_and_white_points(self) -> None:
        source = np.concatenate(
            [
                np.zeros(256, dtype=np.float32),
                np.linspace(2048, 63488, 4096, dtype=np.float32),
                np.full(256, 65535, dtype=np.float32),
            ]
        )
        target = np.concatenate(
            [
                np.full(256, 3072, dtype=np.float32),
                np.linspace(6144, 60416, 4096, dtype=np.float32),
                np.full(256, 62464, dtype=np.float32),
            ]
        )

        curve = adjustments.fit_distribution_curve_16(source, target)
        mapped = curve[np.clip(np.rint(source), 0, 65535).astype(np.uint16)]

        self.assertGreater(curve[0], 2000)
        self.assertLess(curve[-1], 64000)
        self.assertLess(abs(float(np.percentile(mapped, 0.02)) - float(np.percentile(target, 0.02))), 1400)
        self.assertLess(abs(float(np.percentile(mapped, 99.98)) - float(np.percentile(target, 99.98))), 1400)

    def test_camera_distribution_match_preset_is_reusable(self) -> None:
        ramp = np.linspace(2048, 62000, 96, dtype=np.float32)
        neutral = np.stack(np.meshgrid(ramp, ramp), axis=-1)
        neutral = np.dstack(
            [
                neutral[..., 0],
                (neutral[..., 0] * 0.45) + (neutral[..., 1] * 0.55),
                neutral[..., 1],
            ]
        ).astype(np.float32)
        target = Image.fromarray(
            np.clip(
                np.dstack(
                    [
                        (neutral[..., 0] / 257.0) * 0.82 + 18,
                        (neutral[..., 1] / 257.0) * 0.9 + 10,
                        (neutral[..., 2] / 257.0) * 1.08,
                    ]
                ),
                0,
                255,
            ).astype(np.uint8),
            "RGB",
        )

        with mock.patch.object(adjustment_rendering, "fit_distribution_curve_16", wraps=adjustment_rendering.fit_distribution_curve_16) as fit_curve:
            preset = adjustments.fit_camera_distribution_match_preset(neutral, target)
            fit_count = fit_curve.call_count
            self.assertGreater(fit_count, 0)

            darker = adjustments.apply_camera_distribution_match_with_preset(neutral * 0.75, preset)
            brighter = adjustments.apply_camera_distribution_match_with_preset(np.clip(neutral * 1.25, 0, adjustments.MAX_16BIT), preset)

            self.assertEqual(fit_count, fit_curve.call_count)
            self.assertEqual(darker.shape, neutral.shape)
            self.assertEqual(brighter.shape, neutral.shape)
            self.assertGreater(float(np.mean(brighter)), float(np.mean(darker)))

    def test_curve_lut_uses_smooth_pchip_interpolation(self) -> None:
        lut = adjustments.curve_lut_16([{"x": 0, "y": 0}, {"x": 20000, "y": 26000}, {"x": 65535, "y": 65535}])
        linear_midpoint = np.interp(10000, [0, 20000, 65535], [0, 26000, 65535])
        self.assertEqual(lut[0], 0)
        self.assertEqual(lut[-1], 65535)
        self.assertNotAlmostEqual(float(lut[10000]), float(linear_midpoint), delta=1.0)

    def test_rgb_histogram_counts_final_output_pixels(self) -> None:
        image = Image.new("RGB", (2, 1))
        image.putpixel((0, 0), (0, 128, 255))
        image.putpixel((1, 0), (255, 128, 0))

        histogram = adjustments.rgb_histogram(image)

        self.assertEqual(histogram["bins"], 256)
        self.assertEqual(histogram["r"][0], 1)
        self.assertEqual(histogram["r"][255], 1)
        self.assertEqual(histogram["g"][128], 2)
        self.assertEqual(histogram["b"][0], 1)
        self.assertEqual(histogram["b"][255], 1)
        self.assertEqual(histogram["max_count"], 2)

    def test_render_result_includes_stage_timing_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            conn = self._make_library(root)
            source = root / "library" / "image.jpg"
            source.parent.mkdir(parents=True)
            Image.new("RGB", (12, 10), (30, 60, 90)).save(source)

            result = adjustments.render_adjusted_preview(self._settings(root), conn, "asset-1")

            diagnostics = result["diagnostics"]
            self.assertIn("total_ms", diagnostics)
            self.assertIn("render_ms", diagnostics)
            self.assertIn("histogram_ms", diagnostics)
            self.assertIn("jpeg_encode_ms", diagnostics)
            self.assertGreaterEqual(diagnostics["total_ms"], 0)

    def test_raw_neutral_preview_cache_reuses_decode_for_same_white_balance(self) -> None:
        class FakeRaw:
            camera_whitebalance = [2.0, 1.0, 1.5, 1.0]

            def __init__(self) -> None:
                self.calls = 0

            def postprocess(self, **_kwargs):
                self.calls += 1
                return np.full((4, 4, 3), 4096 * self.calls, dtype=np.uint16)

        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "image.arw"
            source.write_bytes(b"raw")
            fake_raw = FakeRaw()
            baseline = adjustments.default_baseline()
            record = adjustments.default_adjustments(baseline)
            crop_box = (0, 0, 4, 4)

            first = adjustments.get_raw_neutral_preview(source, fake_raw, record, baseline, crop_box)
            second = adjustments.get_raw_neutral_preview(source, fake_raw, record, baseline, crop_box)

            self.assertEqual(fake_raw.calls, 1)
            self.assertEqual(first.array16.dtype, np.uint16)
            self.assertTrue(np.array_equal(first.array16, second.array16))

    def test_raw_16bit_decode_uses_high_quality_full_demosaic(self) -> None:
        class FakeDemosaic:
            AMAZE = "amaze"

        class FakeFbdd:
            Light = "light"

        class FakeRawpy:
            DemosaicAlgorithm = FakeDemosaic
            FBDDNoiseReductionMode = FakeFbdd

        kwargs = adjustments.high_quality_raw_postprocess_kwargs(FakeRawpy, half_size=False)
        self.assertEqual("amaze", kwargs["demosaic_algorithm"])
        self.assertEqual("light", kwargs["fbdd_noise_reduction"])
        self.assertEqual(1, kwargs["median_filter_passes"])
        self.assertEqual({}, adjustments.high_quality_raw_postprocess_kwargs(FakeRawpy, half_size=True))

    def test_raw_16bit_decode_skips_amaze_when_libraw_lacks_it(self) -> None:
        def fake_rawpy(supported: bool | None) -> SimpleNamespace:
            return SimpleNamespace(DemosaicAlgorithm=SimpleNamespace(AMAZE=SimpleNamespace(isSupported=supported)))

        kwargs = adjustments.high_quality_raw_postprocess_kwargs(fake_rawpy(False), half_size=False)
        self.assertNotIn("demosaic_algorithm", kwargs)
        for supported in (True, None):
            kwargs = adjustments.high_quality_raw_postprocess_kwargs(fake_rawpy(supported), half_size=False)
            self.assertIn("demosaic_algorithm", kwargs)

    def test_raw_white_balance_reuses_first_green_when_second_multiplier_is_zero(self) -> None:
        baseline = adjustments.default_baseline()
        record = adjustments.default_adjustments(baseline)

        zero_green = adjustment_rendering.raw_user_white_balance(
            SimpleNamespace(camera_whitebalance=[600.0, 302.0, 500.0, 0.0]), record, baseline
        )
        self.assertEqual(zero_green[1], zero_green[3])
        self.assertAlmostEqual(302.0, zero_green[3], places=3)

        distinct_green = adjustment_rendering.raw_user_white_balance(
            SimpleNamespace(camera_whitebalance=[600.0, 302.0, 500.0, 310.0]), record, baseline
        )
        self.assertAlmostEqual(310.0, distinct_green[3], places=3)

    def test_raw_pipeline_order_keeps_white_balance_before_camera_match(self) -> None:
        source = inspect.getsource(adjustments.adjusted_raw_preview_image)
        self.assertIn("get_camera_distribution_match_preset", source)
        self.assertIn("get_raw_neutral_preview", source)
        self.assertIn("raw_user_white_balance", inspect.getsource(adjustments.get_raw_neutral_preview))
        self.assertLess(source.index("apply_pre_match_adjustments"), source.index("apply_camera_distribution_match"))
        self.assertLess(source.index("apply_camera_distribution_match"), source.index("apply_post_match_adjustments"))

    def test_baseline_defaults_to_real_kelvin_adjustments(self) -> None:
        baseline = adjustments.default_baseline()
        record = adjustments.normalize_adjustments({}, baseline)
        self.assertEqual(record["temperature_kelvin"], baseline["temperature_kelvin"])
        self.assertEqual(record["exposure_ev"], 0.0)

    def test_camera_wb_tint_baseline_is_centered_user_offset(self) -> None:
        self.assertEqual(0.0, adjustments.estimate_tint_from_camera_wb([900.0, 256.0, 640.0, 256.0]))

    def _make_library(self, root: Path) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = dict_factory
        conn.executescript(SCHEMA)
        migrate_schema(conn)
        conn.execute(
            """
            INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status)
            VALUES ('root-1', 'Root', ?, ?, 'active')
            """,
            (str(root / "library"), str(root / "library" / ".archivesystem")),
        )
        conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
              file_format, media_type, content_signature
            )
            VALUES ('asset-1', 'root-1', 'image.jpg', 'hash', 1, 1, 'jpg', 'image', 'sig')
            """
        )
        conn.commit()
        return conn

    def _insert_asset(
        self,
        conn: sqlite3.Connection,
        asset_id: str,
        relative_path: str,
        file_format: str,
        media_type: str,
        *,
        file_status: str = "online",
    ) -> None:
        conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes, mtime_ns,
              file_format, media_type, content_signature, file_status
            )
            VALUES (?, 'root-1', ?, ?, 1, 1, ?, ?, ?, ?)
            """,
            (asset_id, relative_path, f"hash-{asset_id}", file_format, media_type, f"sig-{asset_id}", file_status),
        )
        conn.commit()

    def _settings(self, root: Path) -> Settings:
        return Settings(
            app_data=root / "app",
            qdrant_url="http://127.0.0.1:6333",
            qdrant_collection="test",
            embedding_dim=4,
            model_id="model",
            bind_host="127.0.0.1",
            bind_port=8000,
            frontend_dist=root / "dist",
        )

def dict_factory(cursor: sqlite3.Cursor, row: tuple[object, ...]) -> dict[str, object]:
    return {column[0]: row[index] for index, column in enumerate(cursor.description)}


if __name__ == "__main__":
    unittest.main()
