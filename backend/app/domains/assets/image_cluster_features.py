from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from backend.app.domains.assets.image_cluster_query_batches import iter_image_cluster_query_batches
from backend.app.image_support import open_pillow_image


TEMPORARY_VISUAL_FEATURE_IDS = (
    "color",
    "near_duplicate_hash",
    "composition_edges",
    "crop_local",
    "texture",
    "exif_time_device",
)

FEATURE_PREVIEW_TYPES = (
    "adjusted_full_preview",
    "full_preview",
    "full_preview_jpeg",
    "thumbnail",
    "thumbnail_jpeg",
)
SOURCE_FALLBACK_FORMATS = {"jpg", "jpeg", "png", "webp", "bmp", "tif", "tiff"}


def build_temporary_image_cluster_features(
    conn,
    assets: list[dict[str, Any]],
    *,
    derived_dir: Path,
) -> dict[str, dict[str, Any]]:
    root_paths = _root_paths(conn, assets)
    derived_artifacts = _derived_feature_artifacts(conn, assets)
    feature_sets: dict[str, dict[str, Any]] = {}
    for asset in assets:
        asset_id = str(asset.get("asset_id") or "")
        if not asset_id:
            continue
        features: dict[str, Any] = {
            "asset_id": asset_id,
            "features": {},
            "missing_features": [],
            "source": "none",
        }
        image_path = _feature_image_path(
            asset,
            derived_dir=derived_dir,
            root_paths=root_paths,
            derived_artifacts=derived_artifacts,
        )
        if image_path is not None:
            try:
                with _load_feature_image(image_path) as image:
                    features["features"].update(_visual_features(image))
                    features["source"] = "preview" if _is_derived_path(image_path, derived_dir) else "source"
            except Exception as exc:
                features["image_error"] = str(exc)
        for feature_id in ("color", "near_duplicate_hash", "composition_edges", "crop_local", "texture"):
            if feature_id not in features["features"]:
                features["missing_features"].append(feature_id)
        exif_feature = _exif_time_device_feature(asset)
        if exif_feature is None:
            features["missing_features"].append("exif_time_device")
        else:
            features["features"]["exif_time_device"] = exif_feature
        feature_sets[asset_id] = features
    return feature_sets


def temporary_feature_counts(feature_sets: dict[str, dict[str, Any]]) -> dict[str, int]:
    counts = {feature_id: 0 for feature_id in TEMPORARY_VISUAL_FEATURE_IDS}
    for feature_set in feature_sets.values():
        features = feature_set.get("features") or {}
        for feature_id in TEMPORARY_VISUAL_FEATURE_IDS:
            if feature_id in features:
                counts[feature_id] += 1
    return counts


def _root_paths(conn, assets: list[dict[str, Any]]) -> dict[str, Path]:
    root_ids = sorted({str(asset.get("root_id") or "") for asset in assets if asset.get("root_id")})
    if not root_ids:
        return {}
    rows: list[Any] = []
    for batch in iter_image_cluster_query_batches(root_ids):
        placeholders = ",".join("?" for _item in batch)
        rows.extend(
            conn.execute(
                f"SELECT root_id, root_path FROM library_roots WHERE root_id IN ({placeholders})",
                batch,
            ).fetchall()
        )
    return {str(row["root_id"]): Path(row["root_path"]) for row in rows}


def _derived_feature_artifacts(
    conn,
    assets: list[dict[str, Any]],
) -> dict[str, list[tuple[str, str]]]:
    asset_ids = list(
        dict.fromkeys(str(asset.get("asset_id") or "") for asset in assets if str(asset.get("asset_id") or ""))
    )
    output: dict[str, list[tuple[str, str]]] = {}
    artifact_placeholders = ",".join("?" for _item in FEATURE_PREVIEW_TYPES)
    for batch in iter_image_cluster_query_batches(asset_ids):
        asset_placeholders = ",".join("?" for _item in batch)
        rows = conn.execute(
            f"""
            SELECT asset_id, artifact_type, COALESCE(artifact_path, relative_path) AS artifact_path
            FROM derived_artifacts
            WHERE asset_id IN ({asset_placeholders})
              AND artifact_type IN ({artifact_placeholders})
            """,
            [*batch, *FEATURE_PREVIEW_TYPES],
        ).fetchall()
        for row in rows:
            output.setdefault(str(row["asset_id"]), []).append(
                (str(row["artifact_type"]), str(row["artifact_path"] or ""))
            )
    for candidates in output.values():
        candidates.sort(key=lambda item: FEATURE_PREVIEW_TYPES.index(item[0]))
    return output


def _feature_image_path(
    asset: dict[str, Any],
    *,
    derived_dir: Path,
    root_paths: dict[str, Path],
    derived_artifacts: dict[str, list[tuple[str, str]]],
) -> Path | None:
    asset_id = str(asset.get("asset_id") or "")
    if asset_id:
        for _artifact_type, raw_artifact_path in derived_artifacts.get(asset_id, []):
            artifact_path = raw_artifact_path.strip()
            if not artifact_path:
                continue
            candidate = (derived_dir / artifact_path).resolve()
            if candidate.exists() and candidate.is_file():
                return candidate
    file_format = str(asset.get("file_format") or "").lower().lstrip(".")
    if file_format not in SOURCE_FALLBACK_FORMATS:
        return None
    root_path = root_paths.get(str(asset.get("root_id") or ""))
    relative_path = str(asset.get("relative_path") or "").replace("\\", "/").strip("/")
    if root_path is None or not relative_path:
        return None
    candidate = (root_path / relative_path).resolve()
    if candidate.exists() and candidate.is_file():
        return candidate
    return None


def _is_derived_path(path: Path, derived_dir: Path) -> bool:
    try:
        path.resolve().relative_to(derived_dir.resolve())
        return True
    except ValueError:
        return False


def _load_feature_image(path: Path) -> Image.Image:
    with open_pillow_image(path) as image:
        oriented = ImageOps.exif_transpose(image)
        return oriented.convert("RGB").resize((64, 64), Image.Resampling.BICUBIC)


def _visual_features(image: Image.Image) -> dict[str, Any]:
    rgb = np.asarray(image, dtype=np.float32)
    gray = np.asarray(image.convert("L"), dtype=np.float32)
    return {
        "color": _color_histogram(rgb),
        "near_duplicate_hash": _average_hash(gray),
        "composition_edges": _composition_edges(gray),
        "crop_local": _crop_local_colors(rgb),
        "texture": _texture_histogram(gray),
    }


def _color_histogram(rgb: np.ndarray) -> list[float]:
    channels = []
    for index in range(3):
        hist, _bins = np.histogram(rgb[:, :, index], bins=8, range=(0, 256))
        channels.extend(_normalize_array(hist.astype(np.float32)).tolist())
    return [round(float(value), 6) for value in channels]


def _average_hash(gray: np.ndarray) -> str:
    small = np.asarray(Image.fromarray(gray.astype(np.uint8)).resize((8, 8), Image.Resampling.BICUBIC), dtype=np.float32)
    bits = (small >= float(np.mean(small))).astype(np.uint8).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return f"{value:016x}"


def _composition_edges(gray: np.ndarray) -> list[float]:
    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, 1:-1] = gray[:, 2:] - gray[:, :-2]
    gy[1:-1, :] = gray[2:, :] - gray[:-2, :]
    magnitude = np.sqrt(gx * gx + gy * gy)
    cells = []
    for y_index in range(3):
        for x_index in range(3):
            y0 = int(round(y_index * magnitude.shape[0] / 3))
            y1 = int(round((y_index + 1) * magnitude.shape[0] / 3))
            x0 = int(round(x_index * magnitude.shape[1] / 3))
            x1 = int(round((x_index + 1) * magnitude.shape[1] / 3))
            cells.append(float(np.mean(magnitude[y0:y1, x0:x1]) if y1 > y0 and x1 > x0 else 0.0))
    return [round(float(value), 6) for value in _normalize_array(np.asarray(cells, dtype=np.float32))]


def _crop_local_colors(rgb: np.ndarray) -> list[float]:
    height, width, _channels = rgb.shape
    boxes = [
        (0, 0, width // 2, height // 2),
        (width // 2, 0, width, height // 2),
        (0, height // 2, width // 2, height),
        (width // 2, height // 2, width, height),
        (width // 4, height // 4, width * 3 // 4, height * 3 // 4),
    ]
    output: list[float] = []
    for left, top, right, bottom in boxes:
        crop = rgb[top:bottom, left:right, :]
        means = np.mean(crop, axis=(0, 1)) / 255.0 if crop.size else np.zeros(3, dtype=np.float32)
        output.extend(round(float(value), 6) for value in means.tolist())
    return output


def _texture_histogram(gray: np.ndarray) -> list[float]:
    gx = np.diff(gray, axis=1, append=gray[:, -1:])
    gy = np.diff(gray, axis=0, append=gray[-1:, :])
    magnitude = np.sqrt(gx * gx + gy * gy)
    hist, _bins = np.histogram(np.clip(magnitude, 0, 255), bins=8, range=(0, 256))
    return [round(float(value), 6) for value in _normalize_array(hist.astype(np.float32))]


def _exif_time_device_feature(asset: dict[str, Any]) -> dict[str, str] | None:
    values = {
        "shot_at": str(asset.get("shot_at") or "").strip(),
        "camera_model": str(asset.get("camera_model") or "").strip(),
        "lens_model": str(asset.get("lens_model") or "").strip(),
    }
    values = {key: value for key, value in values.items() if value}
    return values or None


def _normalize_array(values: np.ndarray) -> np.ndarray:
    total = float(np.sum(values))
    if total <= 0:
        return np.zeros_like(values, dtype=np.float32)
    return values.astype(np.float32) / total


__all__ = [
    "FEATURE_PREVIEW_TYPES",
    "SOURCE_FALLBACK_FORMATS",
    "TEMPORARY_VISUAL_FEATURE_IDS",
    "build_temporary_image_cluster_features",
    "temporary_feature_counts",
]
