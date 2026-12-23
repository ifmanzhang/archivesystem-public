from __future__ import annotations

from pathlib import Path
import shutil
import unittest
from uuid import uuid4

from backend.app.domains.video.video_targets import resolve_video_targets
from backend.app.infrastructure.sqlite.database import connect_database, init_schema


SANDBOX_TMP = Path(".test_tmp").resolve()


class VideoTargetsTest(unittest.TestCase):
    def setUp(self) -> None:
        SANDBOX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = SANDBOX_TMP / f"video-targets-{uuid4().hex}"
        self.tmp.mkdir()
        self.conn = connect_database(self.tmp / "archive.db")
        init_schema(self.conn)
        self._insert_root("root-1")
        self._insert_root("root-2")

    def tearDown(self) -> None:
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_folder_scope_includes_exact_path_and_descendants_only(self) -> None:
        self._insert_asset("exact", "root-1", "events")
        self._insert_asset("child", "root-1", "events/clip.mp4")
        self._insert_asset("deep", "root-1", "events/day-1/clip.mp4")
        self._insert_asset("sibling", "root-1", "events-archive/clip.mp4")

        root_id, _root, assets = resolve_video_targets(
            self.conn,
            root_id="root-1",
            folder_path="/events/",
            asset_id=None,
            asset_ids=None,
            limit=None,
        )

        self.assertEqual("root-1", root_id)
        self.assertEqual(["exact", "child", "deep"], [asset["asset_id"] for asset in assets])

    def test_selected_ids_are_trimmed_deduplicated_and_infer_root(self) -> None:
        self._insert_asset("asset-a", "root-1", "a.mp4")
        self._insert_asset("asset-b", "root-1", "b.mp4")

        root_id, _root, assets = resolve_video_targets(
            self.conn,
            root_id=None,
            folder_path=None,
            asset_id=" asset-a ",
            asset_ids=["asset-a", " asset-b ", "asset-b"],
            limit=None,
        )

        self.assertEqual("root-1", root_id)
        self.assertEqual(["asset-a", "asset-b"], [asset["asset_id"] for asset in assets])

    def test_selected_ids_must_resolve_to_the_requested_single_active_root(self) -> None:
        self._insert_asset("asset-a", "root-1", "a.mp4")
        self._insert_asset("asset-b", "root-2", "b.mp4")

        with self.assertRaisesRegex(ValueError, "one active root"):
            resolve_video_targets(
                self.conn,
                root_id=None,
                folder_path=None,
                asset_id="asset-a",
                asset_ids=["asset-b"],
                limit=None,
            )
        with self.assertRaisesRegex(ValueError, "do not belong to root"):
            resolve_video_targets(
                self.conn,
                root_id="root-2",
                folder_path=None,
                asset_id="asset-a",
                asset_ids=None,
                limit=None,
            )

    def test_limit_is_applied_after_stable_target_ordering(self) -> None:
        self._insert_asset("asset-c", "root-1", "c.mp4")
        self._insert_asset("asset-a", "root-1", "a.mp4")
        self._insert_asset("asset-b", "root-1", "b.mp4")

        _root_id, _root, assets = resolve_video_targets(
            self.conn,
            root_id="root-1",
            folder_path=None,
            asset_id=None,
            asset_ids=None,
            limit=2,
        )

        self.assertEqual(["asset-a", "asset-b"], [asset["asset_id"] for asset in assets])

    def _insert_root(self, root_id: str) -> None:
        self.conn.execute(
            """
            INSERT INTO library_roots(root_id, display_name, root_path, sidecar_path, status)
            VALUES (?, ?, ?, ?, 'active')
            """,
            (root_id, root_id, str(self.tmp / root_id), str(self.tmp / f"{root_id}-sidecar")),
        )
        self.conn.commit()

    def _insert_asset(self, asset_id: str, root_id: str, relative_path: str) -> None:
        self.conn.execute(
            """
            INSERT INTO assets(
              asset_id, root_id, relative_path, absolute_path_hash, size_bytes,
              mtime_ns, file_format, media_type, content_signature
            )
            VALUES (?, ?, ?, ?, 1, 1, 'mp4', 'video', ?)
            """,
            (asset_id, root_id, relative_path, f"hash-{asset_id}", f"sig-{asset_id}"),
        )
        self.conn.commit()


if __name__ == "__main__":
    unittest.main()
