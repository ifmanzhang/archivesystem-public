from __future__ import annotations


NORMAL_EXIF_DETAIL_KEYS = ("iso", "aperture", "shutter_speed", "focal_length")
NORMAL_EXIF_IDENTITY_COLUMNS = ("camera_make", "camera_model", "lens_model", "shot_at")


def normal_exif_sql(asset_alias: str = "a") -> str:
    identity_checks = " OR ".join(
        f"NULLIF(TRIM(COALESCE({asset_alias}.{column}, '')), '') IS NOT NULL"
        for column in NORMAL_EXIF_IDENTITY_COLUMNS
    )
    key_list = ", ".join(f"'{key}'" for key in NORMAL_EXIF_DETAIL_KEYS)
    return f"""
    (
      ({identity_checks})
      AND EXISTS (
        SELECT 1
        FROM asset_metadata exif_meta
        WHERE exif_meta.asset_id = {asset_alias}.asset_id
          AND lower(exif_meta.key) IN ({key_list})
          AND NULLIF(TRIM(COALESCE(exif_meta.value, '')), '') IS NOT NULL
      )
    )
    """
