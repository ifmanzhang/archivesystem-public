from __future__ import annotations

from pathlib import Path
import unittest

from backend.app.domains.jobs.job_lifecycle import transition_allows
from backend.app.domains.video.diagnostics.video_workflow_diagnostics import (
    video_interruption_diagnostic,
    video_stage_result_diagnostic,
)
from backend.app.domains.video.luts.video_lut_models import LutMatch
from backend.app.domains.video.video_dtos import (
    VIDEO_KEYFRAME_ARTIFACT_FIELDS,
    VIDEO_LUT_DIAGNOSTIC_FIELDS,
    VIDEO_MPV_STATUS_FIELDS,
    VIDEO_NATIVE_STATUS_FIELDS,
    VIDEO_PROXY_DIAGNOSTIC_FIELDS,
    VIDEO_STAGE_HANDLER_RESULT_FIELDS,
    VIDEO_STAGE_PROGRESS_EVENT_FIELDS,
    VIDEO_STAGE_RESULT_FIELDS,
    VideoNativeStatus,
    lut_match_diagnostic,
    parse_video_segment_locator,
    proxy_diagnostic,
    serialize_video_segment_locator,
    video_diagnostic,
    video_keyframe_artifact,
    video_native_status,
    video_segment_locator,
    video_stage_handler_result,
    video_stage_progress_event,
    video_workflow_diagnostic,
)


class VideoContractHelperTest(unittest.TestCase):
    def test_segment_locator_and_proxy_lut_helpers_normalize_wire_values(self) -> None:
        locator = video_segment_locator(
            {"segment_index": "2", "start_ms": "1000", "ignored": "drop"},
            end_ms=2500,
        )
        self.assertEqual({"segment_index": 2, "start_ms": 1000, "end_ms": 2500}, locator)
        serialized = serialize_video_segment_locator(locator)
        self.assertEqual(locator, parse_video_segment_locator(serialized))
        self.assertEqual({}, parse_video_segment_locator("{not-json"))

        proxy = proxy_diagnostic({"profile": "manual_cube", "gpu_lut": 1, "fps": "29.97", "frames": "10"})
        self.assertEqual("manual_cube", proxy["profile"])
        self.assertIs(True, proxy["gpu_lut"])
        self.assertAlmostEqual(29.97, proxy["fps"], places=2)
        self.assertEqual(10, proxy["frames"])

        lut = lut_match_diagnostic(LutMatch(status="manual", lut_path=Path("mock.cube"), rule_name="Manual LUT"))
        self.assertEqual(
            {"status": "manual", "rule_name": "Manual LUT", "lut_path": "mock.cube"},
            lut,
        )

    def test_diagnostic_field_sets_and_aggregator_keep_required_payloads(self) -> None:
        self.assertTrue({"profile", "lut"}.issubset(VIDEO_PROXY_DIAGNOSTIC_FIELDS))
        self.assertIn("lut_path_status", VIDEO_NATIVE_STATUS_FIELDS)
        self.assertIn("processed_files", VIDEO_STAGE_RESULT_FIELDS)
        self.assertEqual({"status", "rule_name", "lut_path"}, VIDEO_LUT_DIAGNOSTIC_FIELDS)

        proxy = proxy_diagnostic(profile="manual_cube", lut="manual", frames=10, gpu_lut=True)
        lut = lut_match_diagnostic(LutMatch(status="unmatched", lut_path=None, rule_name=None))
        diagnostic = video_diagnostic("proxy", "completed", proxy, profile="manual_cube")

        self.assertTrue(proxy["gpu_lut"])
        self.assertEqual({"status": "unmatched", "rule_name": None, "lut_path": None}, lut)
        self.assertEqual("proxy", diagnostic["stage"])
        self.assertEqual("manual_cube", diagnostic["profile"])

    def test_workflow_helpers_normalize_progress_artifacts_and_native_status(self) -> None:
        self.assertIn("frames_done", VIDEO_STAGE_PROGRESS_EVENT_FIELDS)
        self.assertIn("diagnostic", VIDEO_STAGE_HANDLER_RESULT_FIELDS)
        self.assertIn("generation_method", VIDEO_KEYFRAME_ARTIFACT_FIELDS)
        self.assertIn("lut_path_status", VIDEO_MPV_STATUS_FIELDS)

        progress = video_stage_progress_event(
            {"frames_done": "3", "frames_total": "10", "fps_average": "24.5"},
            profile="native",
        )
        handler = video_stage_handler_result(
            stage="proxy",
            asset_id="asset-1",
            updated_assets="2",  # type: ignore[arg-type]
        )
        artifact = video_keyframe_artifact(
            asset_id="asset-1",
            segment_id="segment-1",
            artifact_path="video_keyframes/asset-1.jpg",
            keyframe_ms="1200",  # type: ignore[arg-type]
            size_bytes="456",  # type: ignore[arg-type]
            generation_method="ffmpeg_keyframe",
        )
        native: VideoNativeStatus = video_native_status(
            available=1,
            playing=0,
            asset_id="asset-1",
            dropped_frames="4",
        )
        diagnostic = video_workflow_diagnostic(
            "proxy",
            "completed",
            profile="manual_cube",
            proxy=proxy_diagnostic(profile="manual_cube", frames="5"),
            native=native,
            result={"updated_assets": 1},
        )

        self.assertEqual((3, 10, 10), (progress["frames_done"], progress["total_frames"], progress["frames_total"]))
        self.assertAlmostEqual(24.5, progress["fps_average"])
        self.assertEqual(2, handler["updated_assets"])
        self.assertEqual((1200, 456), (artifact["keyframe_ms"], artifact["size_bytes"]))
        self.assertTrue(native["available"])
        self.assertFalse(native["playing"])
        self.assertEqual(4, native["dropped_frames"])
        self.assertEqual(5, diagnostic["diagnostic"]["proxy"]["frames"])
        self.assertEqual("asset-1", diagnostic["diagnostic"]["native"]["asset_id"])

    def test_stage_and_interruption_diagnostics_keep_status_and_action(self) -> None:
        diagnostic = video_stage_result_diagnostic(
            stage="proxy",
            status="completed",
            result={"job_id": "job-1", "processed_files": 1, "updated_assets": 1},
            profile="stage",
        )
        interrupted = video_interruption_diagnostic(
            stage="video_process",
            action="safe_boundary_cancel",
            safe_boundary="video_full:asset_loop",
            status="cancelled",
        )

        self.assertEqual("proxy", diagnostic["stage"])
        self.assertEqual("completed", diagnostic["status"])
        self.assertEqual(1, diagnostic["diagnostic"]["result"]["processed_files"])
        self.assertEqual("interruption", interrupted["profile"])
        self.assertEqual("safe_boundary_cancel", interrupted["diagnostic"]["result"]["action"])
        self.assertTrue(transition_allows("video_stage", "safe_boundary_cancel", "cancelling"))


if __name__ == "__main__":
    unittest.main()
