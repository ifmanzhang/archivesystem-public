from __future__ import annotations

from types import SimpleNamespace
import unittest

from backend.app.domains.video.video_commands import (
    VideoProcessCommand,
    VideoStageCommand,
)


REQUEST_VALUES = {
    "root_id": "root-1",
    "folder_path": "video",
    "asset_id": "video-a",
    "limit": 7,
    "force": True,
    "shot_detector": "content",
    "cut_threshold": 0.0,
    "gradual_threshold": 1.0,
    "min_shot_frames": 1,
    "merge_gap_frames": 0,
    "sample_interval_seconds": 0.25,
    "min_segment_seconds": 1.5,
    "target_segment_seconds": 2.5,
    "max_segment_seconds": 3.5,
    "keyframes_per_segment": 4,
}


class VideoCommandsTest(unittest.TestCase):
    def test_request_conversion_keeps_all_workflow_values_and_ignores_extras(self) -> None:
        payload = SimpleNamespace(
            **REQUEST_VALUES,
            asset_ids=["must-not-cross-http-boundary"],
            future_option="ignored",
        )

        process = VideoProcessCommand.from_request(payload, job_id="job-process")
        stage = VideoStageCommand.from_request(
            "shot_detect",
            payload,
            job_id="job-stage",
        )

        self.assertEqual(REQUEST_VALUES, process.job_options())
        self.assertEqual(
            {"stage": "shot_detect", **REQUEST_VALUES},
            stage.job_options(),
        )
        self.assertEqual((), process.asset_ids)
        self.assertEqual((), stage.asset_ids)
        self.assertIsNone(process.target_asset_ids())
        self.assertIsNone(stage.target_asset_ids())
        self.assertEqual("job-process", process.job_id)
        self.assertEqual("job-stage", stage.job_id)

    def test_retry_conversion_uses_selected_assets_without_reapplying_original_limit(self) -> None:
        process = VideoProcessCommand.for_retry(
            REQUEST_VALUES,
            root_id="retry-root",
            asset_ids=["video-b", "video-a"],
            job_id="retry-process",
        )
        stage = VideoStageCommand.for_retry(
            "shot-detect",
            REQUEST_VALUES,
            root_id="retry-root",
            asset_ids=["video-b", "video-a"],
            job_id="retry-stage",
        )

        for command in (process, stage):
            with self.subTest(command=type(command).__name__):
                self.assertEqual("retry-root", command.root_id)
                self.assertEqual("video", command.folder_path)
                self.assertIsNone(command.asset_id)
                self.assertEqual(("video-b", "video-a"), command.asset_ids)
                self.assertEqual(["video-b", "video-a"], command.target_asset_ids())
                self.assertIsNone(command.limit)
                self.assertTrue(command.force)
                self.assertEqual(0.0, command.cut_threshold)
                self.assertEqual(0, command.merge_gap_frames)
                self.assertEqual(4, command.keyframes_per_segment)

        self.assertEqual("retry-process", process.job_id)
        self.assertEqual("retry-stage", stage.job_id)
        self.assertEqual("shot_detect", stage.normalized_stage)


if __name__ == "__main__":
    unittest.main()
