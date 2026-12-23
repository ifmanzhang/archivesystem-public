import unittest

from backend.app.core.path_utils import (
    artifact_relative_path_for,
    canonical_artifact_type,
    folder_match_clause,
    folder_range_condition,
    normalize_cleanup_type,
    normalize_folder_path,
    normalize_media_types,
    relative_path_in_folder,
    row_count,
    search_payload_filter,
)


class PathUtilsTests(unittest.TestCase):
    def test_artifact_types_and_paths_are_canonical(self):
        self.assertEqual(canonical_artifact_type("thumbnail_jpeg"), "thumbnail")
        self.assertEqual(canonical_artifact_type("preview"), "full_preview")
        self.assertEqual(artifact_relative_path_for("asset-1", "thumbnail"), "thumbnails/asset_asset-1.jpg")
        self.assertEqual(artifact_relative_path_for("asset-1", "full_preview"), "previews/asset_asset-1.jpg")

    def test_folder_paths_are_normalized_and_boundary_matched(self):
        self.assertEqual(normalize_folder_path("Parent\\Child/"), "Parent/Child")
        self.assertTrue(relative_path_in_folder("Parent/Child/File.ARW", "Parent/Child"))
        self.assertFalse(relative_path_in_folder("Parent/Childish/File.ARW", "Parent/Child"))
        clause, values = folder_match_clause("Parent/Child")
        self.assertIn("a.relative_path", clause)
        self.assertEqual(values, ["Parent/Child/", "Parent/Child/\uffff"])
        range_clause, range_values = folder_range_condition("asset_path", "Parent/Child")
        self.assertIn("asset_path", range_clause)
        self.assertEqual(range_values, ["Parent/Child/", "Parent/Child/\uffff"])

    def test_cleanup_and_media_types_are_normalized(self):
        self.assertEqual(normalize_cleanup_type("thumbnail_jpeg"), "thumbnails")
        self.assertEqual(normalize_cleanup_type("vectors"), "embeddings")
        self.assertEqual(normalize_media_types(["video", "bad", "image", "video"]), ["image", "video"])
        self.assertEqual(search_payload_filter(["video"]), {"media_type": ["video"], "segment_type": "video_keyframe"})
        self.assertIsNone(search_payload_filter([]))

    def test_row_count_accepts_mapping_or_sequence_rows(self):
        self.assertEqual(row_count({"count": "7"}), 7)
        self.assertEqual(row_count([5]), 5)
        self.assertEqual(row_count(None), 0)


if __name__ == "__main__":
    unittest.main()
