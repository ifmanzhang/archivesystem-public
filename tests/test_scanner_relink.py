from __future__ import annotations

from backend.app.core.ids import new_id
from tests.scanner_fixtures import *


class ScannerRelinkTest(unittest.TestCase):
    def test_locate_root_keeps_root_id_and_restores_assets_by_relative_path(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "Photos" / "ProjectA"
            (root / "Day1").mkdir(parents=True)
            write_synthetic_jpeg(root / "Day1" / "A001.jpg", (20, 40, 60))

            vector_store = InMemoryVectorStore()
            service = make_archive_service(make_settings(base / "app_data"), vector_store)
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            service.backfill_embeddings(library_root["root_id"])

            moved = base / "Archive" / "ProjectA"
            moved.parent.mkdir()
            shutil.move(str(root), str(moved))

            located = service.locate_root(library_root["root_id"], str(moved), auto_update_children=True)

            conn = service.require_conn()
            asset = conn.execute("SELECT * FROM assets").fetchone()
            segment = conn.execute("SELECT * FROM segments").fetchone()
            embedding = conn.execute("SELECT * FROM embeddings").fetchone()

            self.assertEqual(library_root["root_id"], located["root_id"])
            self.assertEqual(1, located["relink_stats"]["restored"])
            self.assertEqual("Day1/A001.jpg", asset["relative_path"])
            self.assertEqual("online", asset["file_status"])
            self.assertEqual(asset["asset_id"], segment["asset_id"])
            self.assertEqual(asset["asset_id"], embedding["asset_id"])

    def test_locate_root_marks_size_mismatch_as_needs_verify(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            root.mkdir()
            write_synthetic_jpeg(root / "A001.jpg", (20, 40, 60))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            moved = base / "renamed-library"
            shutil.move(str(root), str(moved))
            (moved / "A001.jpg").write_bytes(b"not-the-same-file")

            located = service.locate_root(library_root["root_id"], str(moved), auto_update_children=True)

            asset = service.require_conn().execute("SELECT file_status FROM assets").fetchone()
            self.assertEqual(1, located["relink_stats"]["needs_verify"])
            self.assertEqual("needs_verify", asset["file_status"])

    def test_filename_relink_candidate_can_update_changed_subfolder_structure(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            old_folder = root / "OldDay"
            new_folder = root / "NewDay"
            old_folder.mkdir(parents=True)
            write_synthetic_jpeg(old_folder / "A001.jpg", (20, 40, 60))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            new_folder.mkdir()
            shutil.move(str(old_folder / "A001.jpg"), str(new_folder / "A001.jpg"))
            old_folder.rmdir()
            conn = service.require_conn()
            conn.execute("UPDATE assets SET file_status='missing', missing_since=CURRENT_TIMESTAMP")
            conn.commit()

            result = service.create_filename_relink_candidates(root_id=library_root["root_id"], search_path=str(root))
            candidates = service.list_relink_candidates(root_id=library_root["root_id"])
            accepted = service.accept_relink_candidate(candidates[0]["candidate_id"])
            asset = conn.execute("SELECT relative_path, previous_relative_path, file_status FROM assets").fetchone()

            self.assertEqual(1, result["created_candidates"])
            self.assertEqual("accepted", accepted["status"])
            self.assertEqual("NewDay/A001.jpg", asset["relative_path"])
            self.assertEqual("OldDay/A001.jpg", asset["previous_relative_path"])
            self.assertEqual("online", asset["file_status"])

    def test_filename_relink_multiple_matches_are_not_auto_confirmed(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            source_folder = root / "Original"
            source_folder.mkdir(parents=True)
            write_synthetic_jpeg(source_folder / "A001.jpg", (20, 40, 60))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            original_bytes = (source_folder / "A001.jpg").read_bytes()
            shutil.rmtree(source_folder)
            (root / "RecoveredA").mkdir()
            (root / "RecoveredB").mkdir()
            (root / "RecoveredA" / "A001.jpg").write_bytes(original_bytes)
            (root / "RecoveredB" / "A001.jpg").write_bytes(original_bytes)
            conn = service.require_conn()
            conn.execute("UPDATE assets SET file_status='missing', missing_since=CURRENT_TIMESTAMP")
            conn.commit()

            result = service.create_filename_relink_candidates(root_id=library_root["root_id"], search_path=str(root))
            candidates = service.list_relink_candidates(root_id=library_root["root_id"])
            asset = conn.execute("SELECT relative_path, file_status FROM assets").fetchone()

            self.assertEqual(2, result["created_candidates"])
            self.assertEqual(1, result["conflicts"])
            self.assertEqual({"conflict"}, {candidate["confidence"] for candidate in candidates})
            self.assertEqual("Original/A001.jpg", asset["relative_path"])
            self.assertEqual("missing", asset["file_status"])

    def test_accept_relink_candidate_conflict_marks_candidate_without_moving_asset(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            (root / "Original").mkdir(parents=True)
            (root / "Taken").mkdir(parents=True)
            write_synthetic_jpeg(root / "Original" / "A001.jpg", (20, 40, 60))
            write_synthetic_jpeg(root / "Taken" / "A001.jpg", (60, 40, 20))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])
            conn = service.require_conn()
            missing_asset = conn.execute("SELECT * FROM assets WHERE relative_path='Original/A001.jpg'").fetchone()
            taken_asset = conn.execute("SELECT * FROM assets WHERE relative_path='Taken/A001.jpg'").fetchone()
            candidate_id = new_id()
            conn.execute(
                "UPDATE assets SET file_status='missing', missing_since=CURRENT_TIMESTAMP WHERE asset_id=?",
                (missing_asset["asset_id"],),
            )
            conn.execute(
                """
                INSERT INTO relink_candidates(
                  candidate_id, root_id, asset_id, old_relative_path, new_relative_path,
                  match_method, confidence, size_bytes, mtime_ns
                )
                VALUES (?, ?, ?, ?, ?, 'filename', 'high', ?, ?)
                """,
                (
                    candidate_id,
                    library_root["root_id"],
                    missing_asset["asset_id"],
                    missing_asset["relative_path"],
                    taken_asset["relative_path"],
                    taken_asset["size_bytes"],
                    taken_asset["mtime_ns"],
                ),
            )
            conn.commit()

            with self.assertRaises(ValueError):
                service.accept_relink_candidate(candidate_id)
            conflict = conn.execute("SELECT status FROM relink_candidates WHERE candidate_id=?", (candidate_id,)).fetchone()
            asset = conn.execute("SELECT relative_path, file_status FROM assets WHERE asset_id=?", (missing_asset["asset_id"],)).fetchone()

            self.assertEqual("conflict", conflict["status"])
            self.assertEqual("Original/A001.jpg", asset["relative_path"])
            self.assertEqual("missing", asset["file_status"])

    def test_hash_relink_uses_stored_hash_only_when_explicitly_requested(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            root = base / "library"
            original_folder = root / "Original"
            recovered_folder = root / "Recovered"
            original_folder.mkdir(parents=True)
            write_synthetic_jpeg(original_folder / "A001.jpg", (20, 40, 60))

            service = make_archive_service(make_settings(base / "app_data"), InMemoryVectorStore())
            service.unlock()
            library_root = service.add_root(str(root))
            service.scan_root(library_root["root_id"])

            digest = hash_file(original_folder / "A001.jpg")
            original_bytes = (original_folder / "A001.jpg").read_bytes()
            shutil.rmtree(original_folder)
            recovered_folder.mkdir()
            (recovered_folder / "REC0001.bin").write_bytes(original_bytes)
            conn = service.require_conn()
            asset_id = conn.execute("SELECT asset_id FROM assets").fetchone()["asset_id"]
            conn.execute("UPDATE assets SET file_status='missing', missing_since=CURRENT_TIMESTAMP WHERE asset_id=?", (asset_id,))
            conn.execute(
                "INSERT INTO asset_metadata(asset_id, key, value) VALUES (?, ?, ?)",
                (asset_id, "hash:xxhash64", digest),
            )
            conn.commit()

            self.assertEqual([], service.list_relink_candidates(root_id=library_root["root_id"]))

            result = service.create_hash_relink_candidates(
                root_id=library_root["root_id"],
                search_path=str(root),
                algorithm="xxhash64",
            )
            candidates = service.list_relink_candidates(root_id=library_root["root_id"])
            accepted = service.accept_relink_candidate(candidates[0]["candidate_id"])
            asset = conn.execute("SELECT relative_path, file_status FROM assets WHERE asset_id=?", (asset_id,)).fetchone()

            self.assertEqual(1, result["created_candidates"])
            self.assertEqual("hash:xxhash64", candidates[0]["match_method"])
            self.assertEqual("accepted", accepted["status"])
            self.assertEqual("Recovered/REC0001.bin", asset["relative_path"])
            self.assertEqual("online", asset["file_status"])


if __name__ == "__main__":
    unittest.main()


if __name__ == "__main__":
    unittest.main()
