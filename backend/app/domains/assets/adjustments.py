from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from backend.app.core.config import Settings
from backend.app.core.errors import NotFoundError
from backend.app.domains.assets.adjustment_model import default_adjustments, default_baseline, normalize_adjustments, normalize_baseline
from backend.app.domains.assets.adjustment_model import normalize_curve_points, reset_basic_adjustments, reset_curves, reset_white_balance
from backend.app.domains.assets import adjustment_rendering as rendering  # adjustment_rendering import
from backend.app.media_types import RAW_EXTENSIONS

ADJUSTMENT_VERSION = 2
ADJUSTED_PREVIEW_METHOD = "adjusted_preview_16bit_v5"
ADJUSTED_PREVIEW_TYPE = "adjusted_full_preview"

def copy_asset_adjustments(settings: Settings, conn, source_asset_id: str, target_asset_ids: list[str]) -> dict[str, Any]:
    source_row = asset_adjustment_target_row(conn, source_asset_id)
    if source_row is None:
        raise NotFoundError("source asset not found")
    if source_row["media_type"] != "image":
        raise ValueError("source asset must be an image")

    source_record = get_asset_adjustments(conn, source_asset_id, settings)
    source_adjustments = source_record["adjustments"]
    results = []
    copied = 0
    skipped = 0
    seen_targets: set[str] = set()

    for target_asset_id in target_asset_ids:
        if target_asset_id in seen_targets:
            skipped += 1
            results.append({"asset_id": target_asset_id, "status": "skipped", "reason": "duplicate_target"})
            continue
        seen_targets.add(target_asset_id)
        target_row = asset_adjustment_target_row(conn, target_asset_id)
        reason = adjustment_copy_skip_reason(target_row)
        if reason is not None:
            skipped += 1
            results.append({"asset_id": target_asset_id, "status": "skipped", "reason": reason})
            continue
        target_baseline = asset_adjustment_baseline(settings, conn, target_asset_id)
        normalized = normalize_adjustments(source_adjustments, target_baseline)
        write_asset_adjustments(conn, target_asset_id, normalized)
        delete_adjusted_preview_artifact(settings, conn, target_asset_id)
        copied += 1
        results.append({"asset_id": target_asset_id, "status": "copied"})

    conn.commit()
    return {
        "source_asset_id": source_asset_id,
        "source_version": source_record["version"],
        "copied": copied,
        "skipped": skipped,
        "results": results,
    }

def adjustments_are_default(adjustments: dict[str, Any], baseline: dict[str, Any] | None = None) -> bool:
    return normalize_adjustments(adjustments, baseline) == default_adjustments(baseline)

def get_asset_adjustments(conn, asset_id: str, settings: Settings | None = None) -> dict[str, Any]:
    ensure_asset_exists(conn, asset_id)
    baseline = asset_adjustment_baseline(settings, conn, asset_id) if settings is not None else default_baseline()
    row = conn.execute(
        "SELECT adjustment_json, version, updated_at FROM asset_adjustments WHERE asset_id=?",
        (asset_id,),
    ).fetchone()
    if not row:
        adjustments = default_adjustments(baseline)
        return {
            "asset_id": asset_id,
            "adjustments": adjustments,
            "baseline": baseline,
            "working_domain": baseline["working_domain"],
            "version": ADJUSTMENT_VERSION,
            "updated_at": None,
            "is_default": True,
        }
    try:
        adjustments = normalize_adjustments(json.loads(row["adjustment_json"]), baseline)
    except Exception:
        adjustments = default_adjustments(baseline)
    return {
        "asset_id": asset_id,
        "adjustments": adjustments,
        "baseline": baseline,
        "working_domain": baseline["working_domain"],
        "version": int(row["version"] or ADJUSTMENT_VERSION),
        "updated_at": row["updated_at"],
        "is_default": adjustments_are_default(adjustments, baseline),
    }

def save_asset_adjustments(conn, asset_id: str, payload: dict[str, Any] | None, settings: Settings | None = None) -> dict[str, Any]:
    ensure_asset_exists(conn, asset_id)
    baseline = asset_adjustment_baseline(settings, conn, asset_id) if settings is not None else default_baseline()
    adjustments = normalize_adjustments(payload, baseline)
    write_asset_adjustments(conn, asset_id, adjustments)
    conn.commit()
    return get_asset_adjustments(conn, asset_id, settings)

def write_asset_adjustments(conn, asset_id: str, adjustments: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO asset_adjustments(asset_id, adjustment_json, version, updated_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(asset_id) DO UPDATE SET
          adjustment_json=excluded.adjustment_json,
          version=excluded.version,
          updated_at=CURRENT_TIMESTAMP
        """,
        (asset_id, json.dumps(adjustments, ensure_ascii=False, separators=(",", ":")), ADJUSTMENT_VERSION),
    )

def reset_asset_adjustments(conn, settings: Settings, asset_id: str) -> dict[str, Any]:
    ensure_asset_exists(conn, asset_id)
    conn.execute("DELETE FROM asset_adjustments WHERE asset_id=?", (asset_id,))
    delete_adjusted_preview_artifact(settings, conn, asset_id)
    conn.commit()
    return get_asset_adjustments(conn, asset_id, settings)

def delete_adjusted_preview_artifact(settings: Settings, conn, asset_id: str) -> None:
    conn.execute("DELETE FROM derived_artifacts WHERE artifact_id=?", (adjusted_preview_artifact_id(asset_id),))
    try:
        adjusted_preview_artifact_path(settings, asset_id).unlink()
    except OSError:
        pass

def adjusted_preview_file(settings: Settings, conn, asset_id: str) -> tuple[Path, str] | None:
    artifact = conn.execute(
        """
        SELECT COALESCE(artifact_path, relative_path) AS preview_path,
               artifact_path,
               relative_path
        FROM derived_artifacts
        WHERE artifact_id=? AND artifact_type=? AND generation_method=?
        """,
        (adjusted_preview_artifact_id(asset_id), ADJUSTED_PREVIEW_TYPE, ADJUSTED_PREVIEW_METHOD),
    ).fetchone()
    if not artifact:
        return None
    path = settings.derived_dir / Path(artifact["preview_path"])
    return (path, "image/jpeg") if path.exists() and path.is_file() else None

def render_adjusted_preview(settings: Settings, conn, asset_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    diagnostics = rendering.render_timing_diagnostics()
    total_start = time.perf_counter()
    row = asset_source_row(conn, asset_id)
    baseline = asset_adjustment_baseline(settings, conn, asset_id)
    adjustments = normalize_adjustments(payload if payload is not None else get_asset_adjustments(conn, asset_id, settings)["adjustments"], baseline)
    source_path = safe_source_path(row)
    with rendering.timed_stage(diagnostics, "render_ms"):
        image = rendering.adjusted_preview_image(source_path, row["file_format"], adjustments, baseline, diagnostics=diagnostics)
    with rendering.timed_stage(diagnostics, "histogram_ms"):
        histogram = rendering.rgb_histogram(image)
    with rendering.timed_stage(diagnostics, "jpeg_encode_ms"):
        data = rendering.jpeg_bytes(image)
    with rendering.timed_stage(diagnostics, "artifact_write_ms"):
        relative_path = write_adjusted_preview_artifact(settings, conn, asset_id, data, image.size)
    diagnostics["total_ms"] = rendering.elapsed_ms(total_start)
    return {
        "asset_id": asset_id,
        "status": "ready",
        "artifact_type": ADJUSTED_PREVIEW_TYPE,
        "relative_path": relative_path,
        "size_bytes": len(data),
        "generation_method": ADJUSTED_PREVIEW_METHOD,
        "width": image.width,
        "height": image.height,
        "cached": False,
        "preview_url": f"/api/assets/{asset_id}/adjusted-preview",
        "histogram": histogram,
        "diagnostics": diagnostics,
    }

def asset_adjustment_baseline(settings: Settings | None, conn, asset_id: str) -> dict[str, Any]:
    baseline = default_baseline()
    if settings is None:
        return baseline
    try:
        row = asset_source_row(conn, asset_id)
        source_path = safe_source_path(row)
    except Exception:
        return baseline
    suffix = f".{(row['file_format'] or source_path.suffix.lstrip('.')).lower()}"
    if suffix not in RAW_EXTENSIONS:
        return {**baseline, "temperature_kelvin": 6500.0, "source": "display-default"}
    try:
        import rawpy

        with rawpy.imread(str(source_path)) as raw:
            camera_wb = list(getattr(raw, "camera_whitebalance", []) or [])
            if len(camera_wb) >= 3 and any(float(value or 0) > 0 for value in camera_wb[:3]):
                return {
                    "temperature_kelvin": rendering.estimate_temperature_from_camera_wb(camera_wb),
                    "tint": rendering.estimate_tint_from_camera_wb(camera_wb),
                    "source": "rawpy_camera_whitebalance",
                    "working_domain": "scene-linear",
                }
    except Exception:
        return baseline
    return baseline

def write_adjusted_preview_artifact(settings: Settings, conn, asset_id: str, data: bytes, size: tuple[int, int]) -> str:
    relative_path = adjusted_preview_relative_path(asset_id)
    target = settings.derived_dir / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.{hashlib.sha256(data[:64]).hexdigest()[:8]}.tmp")
    try:
        tmp.write_bytes(data)
        tmp.replace(target)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
    conn.execute(
        """
        INSERT INTO derived_artifacts(
          artifact_id, asset_id, artifact_type, relative_path, artifact_path,
          generation_method, source_content_signature, cache_version, export_policy,
          rebuildable, encrypted, size_bytes, width, height
        )
        VALUES (
          ?, ?, ?, ?, ?, ?,
          (SELECT content_signature FROM assets WHERE asset_id=?),
          ?, 'rebuildable', 1, 0, ?, ?, ?
        )
        ON CONFLICT(artifact_id) DO UPDATE SET
          relative_path=excluded.relative_path,
          artifact_path=excluded.artifact_path,
          generation_method=excluded.generation_method,
          source_content_signature=excluded.source_content_signature,
          cache_version=excluded.cache_version,
          export_policy=excluded.export_policy,
          rebuildable=excluded.rebuildable,
          encrypted=0,
          size_bytes=excluded.size_bytes,
          width=excluded.width,
          height=excluded.height,
          updated_at=CURRENT_TIMESTAMP
        """,
        (
            adjusted_preview_artifact_id(asset_id),
            asset_id,
            ADJUSTED_PREVIEW_TYPE,
            relative_path,
            relative_path,
            ADJUSTED_PREVIEW_METHOD,
            asset_id,
            ADJUSTED_PREVIEW_METHOD,
            len(data),
            size[0],
            size[1],
        ),
    )
    conn.commit()
    return relative_path

def adjusted_preview_relative_path(asset_id: str) -> str:
    return f"adjusted_previews/asset_{asset_id}.jpg"

def adjusted_preview_artifact_path(settings: Settings, asset_id: str) -> Path:
    return settings.derived_dir / adjusted_preview_relative_path(asset_id)

def adjusted_preview_artifact_id(asset_id: str) -> str:
    return hashlib.sha256(f"{asset_id}:adjusted_full_preview".encode("utf-8")).hexdigest()

def ensure_asset_exists(conn, asset_id: str) -> None:
    if not conn.execute("SELECT 1 FROM assets WHERE asset_id=?", (asset_id,)).fetchone():
        raise NotFoundError("asset not found")

def asset_adjustment_target_row(conn, asset_id: str):
    return conn.execute(
        "SELECT asset_id, media_type, file_status FROM assets WHERE asset_id=?",
        (asset_id,),
    ).fetchone()

def adjustment_copy_skip_reason(row) -> str | None:
    if row is None:
        return "not_found"
    if row["media_type"] != "image":
        return "unsupported_media_type"
    if (row["file_status"] or "online") == "missing":
        return "missing_file"
    return None

def asset_source_row(conn, asset_id: str):
    row = conn.execute(
        """
        SELECT a.asset_id, a.relative_path, a.file_format, a.media_type, r.root_path
        FROM assets a
        JOIN library_roots r ON r.root_id=a.root_id
        WHERE a.asset_id=? AND r.status='active'
        """,
        (asset_id,),
    ).fetchone()
    if not row:
        raise NotFoundError("asset not found")
    if row["media_type"] != "image":
        raise ValueError("adjusted preview is only available for image assets")
    return row

def safe_source_path(row) -> Path:
    root_path = Path(row["root_path"]).resolve()
    file_path = (root_path / row["relative_path"]).resolve()
    if root_path != file_path and root_path not in file_path.parents:
        raise ValueError("asset path escapes library root")
    if ".archivesystem" in file_path.parts:
        raise ValueError("refusing to read .archivesystem as source media")
    if not file_path.exists() or not file_path.is_file():
        raise NotFoundError("source file is missing")
    return file_path

_MODEL_EXPORTS = (
    "default_adjustments",
    "default_baseline",
    "normalize_adjustments",
    "normalize_baseline",
    "normalize_curve_points",
    "reset_basic_adjustments",
    "reset_curves",
    "reset_white_balance",
)

_RENDERING_EXPORTS = (
    "CameraDistributionMatchPreset",
    "MAX_16BIT",
    "RawNeutralPreview",
    "adjusted_preview_image",
    "adjusted_raw_preview_image",
    "apply_camera_distribution_match",
    "apply_camera_distribution_match_with_preset",
    "apply_post_match_adjustments",
    "apply_pre_match_adjustments",
    "curve_lut_16",
    "estimate_tint_from_camera_wb",
    "fit_camera_distribution_match_preset",
    "fit_distribution_curve_16",
    "get_camera_distribution_match_preset",
    "get_raw_neutral_preview",
    "high_quality_raw_postprocess_kwargs",
    "pchip_lut_16",
    "rgb_histogram",
)

__all__ = [
    "ADJUSTED_PREVIEW_METHOD",
    "ADJUSTED_PREVIEW_TYPE",
    "ADJUSTMENT_VERSION",
    "asset_adjustment_baseline",
    "adjustments_are_default",
    "adjusted_preview_file",
    "copy_asset_adjustments",
    "delete_adjusted_preview_artifact",
    "get_asset_adjustments",
    "render_adjusted_preview",
    "reset_asset_adjustments",
    "save_asset_adjustments",
    *_MODEL_EXPORTS,
    *_RENDERING_EXPORTS,
]


def __getattr__(name: str):
    if name in _RENDERING_EXPORTS:
        return getattr(rendering, name)
    raise AttributeError(name)
