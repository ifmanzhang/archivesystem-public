from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError, fields, is_dataclass
import inspect
from pathlib import Path
import unittest

from backend.app.domains.video.video_commands import (
    VideoProcessCommand,
    VideoStageCommand,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
VIDEO_COMMAND_MODULE = REPO_ROOT / "backend" / "app" / "domains" / "video" / "video_commands.py"
VIDEO_PROCESSORS = (
    REPO_ROOT / "backend" / "app" / "domains" / "video" / "video_full_processor.py",
    REPO_ROOT / "backend" / "app" / "domains" / "video" / "stages" / "video_stage_processor.py",
)
VIDEO_COMMAND_FIELDS = (
    "root_id",
    "folder_path",
    "asset_id",
    "asset_ids",
    "limit",
    "force",
    "shot_detector",
    "cut_threshold",
    "gradual_threshold",
    "min_shot_frames",
    "merge_gap_frames",
    "sample_interval_seconds",
    "min_segment_seconds",
    "target_segment_seconds",
    "max_segment_seconds",
    "keyframes_per_segment",
    "job_id",
)
LONG_WORKFLOW_ARGUMENTS = set(VIDEO_COMMAND_FIELDS) - {
    # Stage handlers receive the resolved job id after start_video_job returns.
    "job_id",
    # Stage processing keeps this one name for the injected detector object.
    "shot_detector",
}
COMMAND_CONSUMERS = {
    REPO_ROOT / "backend" / "app" / "service_facade_video.py": {
        "process_videos",
        "process_video_stage",
    },
    REPO_ROOT / "backend" / "app" / "domains" / "video" / "video_workflow_service.py": {
        "process_videos",
        "process_video_stage",
    },
    REPO_ROOT / "backend" / "app" / "domains" / "video" / "video_full_processor.py": {
        "process_videos_with_context",
        "process_videos",
    },
    REPO_ROOT / "backend" / "app" / "domains" / "video" / "stages" / "video_stage_processor.py": {
        "process_video_stage_with_context",
        "process_video_stage",
    },
    REPO_ROOT / "backend" / "app" / "domains" / "video" / "stages" / "video_stage_handlers.py": {
        "run_video_stage_asset",
        "run_video_stage_asset_result",
    },
}
VIDEO_ROUTE_FUNCTIONS = {
    "api_process_videos": "VideoProcessCommand",
    "api_video_stage_proxy": "VideoStageCommand",
    "api_video_stage_shot_detect": "VideoStageCommand",
    "api_video_stage_keyframes": "VideoStageCommand",
    "api_video_stage_embeddings": "VideoStageCommand",
    "api_video_stage_cleanup_proxies": "VideoStageCommand",
}


class VideoArchitectureContractsTest(unittest.TestCase):
    def test_video_commands_are_complete_frozen_slotted_value_objects(self) -> None:
        self.assertTrue(is_dataclass(VideoProcessCommand))
        self.assertTrue(is_dataclass(VideoStageCommand))
        self.assertEqual(
            VIDEO_COMMAND_FIELDS,
            tuple(field.name for field in fields(VideoProcessCommand)),
        )
        self.assertEqual(
            (*VIDEO_COMMAND_FIELDS, "stage"),
            tuple(field.name for field in fields(VideoStageCommand)),
        )

        process = VideoProcessCommand(asset_ids=["asset-a"])  # type: ignore[arg-type]
        stage = VideoStageCommand(stage="shot-detect")
        self.assertEqual(("asset-a",), process.asset_ids)
        self.assertEqual("shot_detect", stage.normalized_stage)
        self.assertFalse(hasattr(process, "__dict__"))
        self.assertFalse(hasattr(stage, "__dict__"))
        with self.assertRaises(FrozenInstanceError):
            setattr(process, "force", True)

        for command_type in (VideoProcessCommand, VideoStageCommand):
            with self.subTest(command=command_type.__name__):
                signature = inspect.signature(command_type)
                self.assertTrue(signature.parameters)
                self.assertTrue(all(parameter.kind is inspect.Parameter.KEYWORD_ONLY for parameter in signature.parameters.values()))

        tree = ast.parse(
            VIDEO_COMMAND_MODULE.read_text(encoding="utf-8"),
            filename=str(VIDEO_COMMAND_MODULE),
        )
        command_classes = {
            node.name: node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name in {"_VideoCommand", "VideoProcessCommand", "VideoStageCommand"}
        }
        self.assertEqual(
            {"_VideoCommand", "VideoProcessCommand", "VideoStageCommand"},
            set(command_classes),
        )
        for name, node in command_classes.items():
            with self.subTest(command=name):
                dataclass_decorators = [
                    decorator
                    for decorator in node.decorator_list
                    if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Name) and decorator.func.id == "dataclass"
                ]
                self.assertEqual(1, len(dataclass_decorators))
                flags = {
                    keyword.arg: keyword.value.value
                    for keyword in dataclass_decorators[0].keywords
                    if keyword.arg in {"frozen", "slots", "kw_only"} and isinstance(keyword.value, ast.Constant)
                }
                self.assertEqual(
                    {"frozen": True, "slots": True, "kw_only": True},
                    flags,
                )

    def test_video_workflow_layers_accept_commands_instead_of_long_option_lists(self) -> None:
        for path, expected_functions in COMMAND_CONSUMERS.items():
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            functions = {
                node.name: node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in expected_functions
            }
            self.assertEqual(expected_functions, set(functions), path.name)
            for name, node in functions.items():
                with self.subTest(module=path.name, function=name):
                    arguments = {
                        argument.arg
                        for argument in (
                            *node.args.posonlyargs,
                            *node.args.args,
                            *node.args.kwonlyargs,
                        )
                    }
                    self.assertIn("command", arguments)
                    self.assertEqual(
                        set(),
                        arguments & LONG_WORKFLOW_ARGUMENTS,
                        "workflow options must travel through the typed command",
                    )
                    self.assertIsNone(node.args.kwarg, "typed command consumers must not accept **kwargs")

    def test_video_http_routes_keep_transport_models_and_build_commands_once(self) -> None:
        path = REPO_ROOT / "backend" / "app" / "routes" / "jobs.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        functions = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name in VIDEO_ROUTE_FUNCTIONS}
        self.assertEqual(set(VIDEO_ROUTE_FUNCTIONS), set(functions))

        for name, command_type in VIDEO_ROUTE_FUNCTIONS.items():
            node = functions[name]
            with self.subTest(route=name):
                payload = next(argument for argument in (*node.args.args, *node.args.kwonlyargs) if argument.arg == "payload")
                self.assertIsInstance(payload.annotation, ast.Name)
                self.assertEqual("VideoProcessRequest", payload.annotation.id)
                builders = [
                    call
                    for call in ast.walk(node)
                    if isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Attribute)
                    and call.func.attr == "from_request"
                    and isinstance(call.func.value, ast.Name)
                    and call.func.value.id == command_type
                ]
                self.assertEqual(1, len(builders))

    def test_video_queue_and_retry_dispatch_commands_without_keyword_fanout(self) -> None:
        queue_path = REPO_ROOT / "backend" / "app" / "domains" / "jobs" / "job_queue_service.py"
        queue_tree = ast.parse(
            queue_path.read_text(encoding="utf-8"),
            filename=str(queue_path),
        )
        queue_functions = {
            node.name: node for node in ast.walk(queue_tree) if isinstance(node, ast.FunctionDef) and node.name in {"queue_video_process", "queue_video_stage"}
        }
        self.assertEqual(
            {"queue_video_process", "queue_video_stage"},
            set(queue_functions),
        )
        for name, node in queue_functions.items():
            with self.subTest(queue=name):
                arguments = {argument.arg for argument in (*node.args.args, *node.args.kwonlyargs)}
                self.assertIn("command", arguments)
                self.assertNotIn("payload", arguments)
                self.assertNotIn("stage", arguments)
        self.assertFalse(any(isinstance(node, ast.FunctionDef) and node.name == "_video_options" for node in ast.walk(queue_tree)))

        retry_path = REPO_ROOT / "backend" / "app" / "domains" / "jobs" / "job_retry_dispatcher.py"
        retry_tree = ast.parse(
            retry_path.read_text(encoding="utf-8"),
            filename=str(retry_path),
        )
        for path, tree in ((queue_path, queue_tree), (retry_path, retry_tree)):
            dispatch_calls = [
                node
                for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"process_videos", "process_video_stage"}
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "videos"
            ]
            self.assertEqual(2, len(dispatch_calls), path.name)
            for call in dispatch_calls:
                with self.subTest(module=path.name, dispatch=call.func.attr):
                    self.assertEqual(1, len(call.args))
                    self.assertEqual([], call.keywords)

    def test_processors_delegate_job_item_lifecycle_and_sql(self) -> None:
        for path in VIDEO_PROCESSORS:
            with self.subTest(processor=path.name):
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                imported_names = {
                    alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names
                }
                direct_sql_calls = [
                    node
                    for node in ast.walk(tree)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"execute", "executemany", "executescript"}
                ]
                batch_calls = [
                    node
                    for node in ast.walk(tree)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "run_video_asset_batch"
                ]

                self.assertNotIn("JobManager", imported_names)
                self.assertEqual([], direct_sql_calls, "video processors must delegate target and item-state SQL")
                self.assertEqual(1, len(batch_calls), "video processors must use the shared asset batch lifecycle")


if __name__ == "__main__":
    unittest.main()
