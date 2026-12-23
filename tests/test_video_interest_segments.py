from __future__ import annotations

from tests.video_fixtures import *
from tests.scanner_fixtures import make_archive_service
from backend.app.domains.video.segments.video_shot_detectors import TransNetV2ShotDetector


class VideoInterestSegmentsTest(unittest.TestCase):
    def test_transnetv2_without_cuts_returns_whole_clip_as_one_shot(self) -> None:
        class NoCutModel:
            def predict_video(self, _source: str):
                return None, [0.0] * 48, [0.0] * 48

        detector = TransNetV2ShotDetector(model_dir=None)
        detector._model = NoCutModel()

        self.assertEqual([ShotRange(0, 0, 2000)], detector.detect(Path("clip.mp4"), VideoMetadata(duration=2.0, fps=24.0)))
        with self.assertRaisesRegex(RuntimeError, "no shot ranges"):
            detector.detect(Path("clip.mp4"), VideoMetadata(duration=None, fps=24.0))

    def test_long_one_take_interest_segmentation_creates_multiple_segments(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            conn = service = None
            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_video_settings(base), vector_store)
            service.unlock()
            root = base / "library"
            root.mkdir()
            source = root / "long.mp4"
            source.write_bytes(b"synthetic long video")
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            asset = dict(conn.execute("SELECT * FROM assets WHERE media_type='video'").fetchone())
            segments = detect_video_interest_segments(
                conn,
                asset=asset,
                source_path=source,
                metadata=VideoMetadata(duration=803.04, fps=25.0, width=1280, height=720),
                runner=FakeLongVideoRunner(),
                embedder=FakeInterestEmbedder(),
                temp_dir=service.settings.temp_dir / "interest-test",
            )
            self.assertGreaterEqual(len(segments), 9)
            self.assertLessEqual(len(segments), 27)
            counts = conn.execute(
                "SELECT segment_type, COUNT(*) AS count FROM segments WHERE asset_id=? GROUP BY segment_type",
                (asset["asset_id"],),
            ).fetchall()
            by_type = {row["segment_type"]: row["count"] for row in counts}
            self.assertEqual(len(segments), by_type.get(VIDEO_INTEREST_SEGMENT))
            self.assertIsNone(by_type.get("video_shot"))


if __name__ == "__main__":
    unittest.main()
