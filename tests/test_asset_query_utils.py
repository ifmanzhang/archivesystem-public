import unittest

from backend.app.domains.assets.asset_query_utils import (
    asset_cursor_clause,
    asset_cursor_token,
    can_use_folder_count_cache,
    format_segment_label,
    non_system_asset_clauses,
)


class FakeRow(dict):
    def __getitem__(self, key):
        return self.get(key)


class AssetQueryUtilsTests(unittest.TestCase):
    def test_cursor_round_trip_builds_clause(self):
        token = asset_cursor_token(
            FakeRow(asset_id="asset-1", relative_path="Folder/File.ARW", shot_at="2026-01-01", updated_at="2026-01-02"),
            "shot_at",
        )
        self.assertTrue(token)
        clause, params = asset_cursor_clause(token or "", "shot_at", "a.shot_at", "DESC")
        self.assertIn("a.shot_at", clause)
        self.assertIn("asset-1", params)

    def test_cursor_bad_input_is_ignored(self):
        self.assertEqual(asset_cursor_clause("not-base64", "shot_at", "a.shot_at", "DESC"), ("", []))

    def test_folder_count_cache_only_for_root_filter(self):
        self.assertTrue(can_use_folder_count_cache(root_id="root-1"))
        self.assertFalse(can_use_folder_count_cache(root_id="root-1", tag="keep"))
        self.assertFalse(can_use_folder_count_cache())

    def test_non_system_asset_clauses_have_alias(self):
        clauses = non_system_asset_clauses("a")
        self.assertTrue(all("a.relative_path" in clause for clause in clauses))
        self.assertTrue(any("desktop.ini" in clause for clause in clauses))

    def test_segment_label_is_readable_chinese(self):
        self.assertEqual(format_segment_label(2, 61_000, 125_000), "子镜头 03 · 01:01-02:05")


if __name__ == "__main__":
    unittest.main()
