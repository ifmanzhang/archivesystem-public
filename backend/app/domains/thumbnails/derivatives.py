from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import os
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageOps

from backend.app.core.ids import new_id
from backend.app.core.security import safe_preview_relative_path
from backend.app.image_support import PIL_IMAGE_EXTENSIONS, open_pillow_image
from backend.app.media_types import RAW_EXTENSIONS
from backend.app.domains.thumbnails.matching import (
    RAW_MATCH_CHANNEL_BLEND,
    RAW_MATCH_CURVE_QUANTILES,
    RAW_MATCH_FIT_EDGE,
    RAW_MATCH_LUMA_RATIO_MAX,
    RAW_MATCH_LUMA_RATIO_MIN,
    apply_channel_curves,
    apply_luminance_curve,
    apply_saturation_factor,
    bounded_fit_size,
    crop_low_signal_borders,
    denoise_match_source,
    distribution_pixels,
    fit_channel_distribution_curves,
    fit_distribution_curve,
    fit_saturation_factor,
    image_without_orientation_metadata,
    luma_from_array,
    luma_from_values,
    match_raw_preview_to_camera_jpeg,
    matched_preview_output_size,
    resize_for_distribution_fit,
    save_raw_match_debug,
    smooth_curve,
)
from backend.app.domains.thumbnails.raw_embedded_segments import raw_embedded_jpeg_segment, tiff_oriented_image


@dataclass(frozen=True)
class FullPreviewResult:
    data: bytes
    generation_method: str
    width: int | None = None
    height: int | None = None


RawpyLoader = Callable[[], Any | None]
PIL_PREVIEW_EXTENSIONS = PIL_IMAGE_EXTENSIONS
PILLOW_THUMBNAIL_METHOD = "pillow_exif_oriented"
RAW_EMBEDDED_THUMBNAIL_METHOD = "raw_embedded_preview_exif_oriented_v5"
RAW_EMBEDDED_JPEG_SEGMENT_THUMBNAIL_METHOD = "raw_embedded_jpeg_segment_exif_oriented_v1"
RAW_FULL_DECODE_THUMBNAIL_METHOD = "raw_full_decode_rawpy_orientation_v4"
CURRENT_THUMBNAIL_GENERATION_METHODS = frozenset(
    {
        PILLOW_THUMBNAIL_METHOD,
        RAW_EMBEDDED_THUMBNAIL_METHOD,
        RAW_EMBEDDED_JPEG_SEGMENT_THUMBNAIL_METHOD,
        RAW_FULL_DECODE_THUMBNAIL_METHOD,
    }
)
PILLOW_FULL_PREVIEW_METHOD = "pillow_exif_oriented"
EMBEDDED_FULL_PREVIEW_METHOD = "embedded_preview_exif_oriented_v2"
RAW_MATCHED_PREVIEW_METHOD = "raw_jpeg_matched_preview_v3"
RAW_FULL_DECODE_PREVIEW_METHOD = "raw_full_decode_rawpy_orientation_v6"
FULL_PREVIEW_JPEG_QUALITY = 96


def load_rawpy() -> Any | None:
    try:
        import rawpy
    except Exception:
        return None
    return rawpy


def thumbnail_bytes(
    file_path: Path,
    *,
    raw_full_decode_fallback: bool = True,
    rawpy_loader: RawpyLoader = load_rawpy,
) -> bytes | None:
    thumbnail, _method = thumbnail_bytes_with_method(
        file_path,
        raw_full_decode_fallback=raw_full_decode_fallback,
        rawpy_loader=rawpy_loader,
    )
    return thumbnail


def thumbnail_bytes_with_method(
    file_path: Path,
    *,
    raw_full_decode_fallback: bool = True,
    rawpy_loader: RawpyLoader = load_rawpy,
) -> tuple[bytes | None, str | None]:
    suffix = file_path.suffix.lower()
    if suffix in PIL_PREVIEW_EXTENSIONS:
        try:
            with open_pillow_image(file_path) as image:
                return jpeg_thumbnail_from_image(image), PILLOW_THUMBNAIL_METHOD
        except Exception:
            return None, None
    if suffix in RAW_EXTENSIONS:
        return thumbnail_from_raw_with_method(
            file_path,
            raw_full_decode_fallback=raw_full_decode_fallback,
            rawpy_loader=rawpy_loader,
        )
    return None, None


def full_preview_bytes(
    file_path: Path,
    *,
    raw_full_decode_fallback: bool = True,
    rawpy_loader: RawpyLoader = load_rawpy,
) -> bytes | None:
    result = full_preview_result(
        file_path,
        raw_full_decode_fallback=raw_full_decode_fallback,
        rawpy_loader=rawpy_loader,
    )
    return result.data if result is not None else None


def full_preview_result(
    file_path: Path,
    *,
    raw_full_decode_fallback: bool = True,
    force_raw_full_decode: bool = False,
    rawpy_loader: RawpyLoader = load_rawpy,
) -> FullPreviewResult | None:
    suffix = file_path.suffix.lower()
    if suffix in PIL_PREVIEW_EXTENSIONS:
        try:
            with open_pillow_image(file_path) as image:
                oriented = exif_oriented_image(image)
                preview = jpeg_from_image(oriented, quality=FULL_PREVIEW_JPEG_QUALITY, subsampling=0)
                return FullPreviewResult(
                    data=preview,
                    generation_method=PILLOW_FULL_PREVIEW_METHOD,
                    width=oriented.width,
                    height=oriented.height,
                )
        except Exception:
            return None
    if suffix in RAW_EXTENSIONS:
        return full_preview_from_raw_with_method(
            file_path,
            raw_full_decode_fallback=raw_full_decode_fallback,
            force_raw_full_decode=force_raw_full_decode,
            rawpy_loader=rawpy_loader,
        )
    return None


def write_full_preview_artifact(
    conn,
    asset_id: str,
    preview: bytes,
    sidecar_path: Path,
    *,
    generation_method: str | None = None,
    width: int | None = None,
    height: int | None = None,
) -> str:
    relative_path = safe_preview_relative_path(asset_id)
    target = sidecar_path / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = target.with_name(f"{target.name}.{new_id()}.tmp")
    try:
        tmp_target.write_bytes(preview)
        os.replace(tmp_target, target)
    finally:
        try:
            if tmp_target.exists():
                tmp_target.unlink()
        except OSError:
            pass
    artifact_id = hashlib.sha256(f"{asset_id}:full_preview".encode("utf-8")).hexdigest()
    conn.execute(
        """
        INSERT INTO derived_artifacts(
          artifact_id, asset_id, artifact_type, relative_path, artifact_path,
          generation_method, source_content_signature, cache_version, export_policy,
          rebuildable, encrypted, size_bytes, width, height
        )
        VALUES (?, ?, 'full_preview', ?, ?, ?, (SELECT content_signature FROM assets WHERE asset_id=?), ?, 'rebuildable', 1, 0, ?, ?, ?)
        ON CONFLICT(artifact_id) DO UPDATE SET
          relative_path=excluded.relative_path,
          artifact_path=excluded.artifact_path,
          generation_method=excluded.generation_method,
          source_content_signature=excluded.source_content_signature, cache_version=excluded.cache_version,
          export_policy=excluded.export_policy, rebuildable=excluded.rebuildable,
          encrypted=0,
          size_bytes=excluded.size_bytes,
          width=excluded.width,
          height=excluded.height,
          updated_at=CURRENT_TIMESTAMP
        """,
        (artifact_id, asset_id, relative_path, relative_path, generation_method, asset_id, generation_method or "full_preview", len(preview), width, height),
    )
    conn.commit()
    return relative_path


def thumbnail_from_raw(
    file_path: Path,
    *,
    raw_full_decode_fallback: bool = True,
    rawpy_loader: RawpyLoader = load_rawpy,
) -> bytes | None:
    thumbnail, _method = thumbnail_from_raw_with_method(
        file_path,
        raw_full_decode_fallback=raw_full_decode_fallback,
        rawpy_loader=rawpy_loader,
    )
    return thumbnail


def thumbnail_from_raw_with_method(
    file_path: Path,
    *,
    raw_full_decode_fallback: bool = True,
    rawpy_loader: RawpyLoader = load_rawpy,
) -> tuple[bytes | None, str | None]:
    embedded_jpeg, method = raw_embedded_jpeg_thumbnail_bytes(file_path)
    if embedded_jpeg is not None:
        return embedded_jpeg, method
    rawpy = rawpy_loader()
    if rawpy is None:
        return None, None
    try:
        with rawpy.imread(str(file_path)) as raw:
            embedded = embedded_raw_thumbnail(rawpy, raw)
            if embedded is not None:
                return embedded, RAW_EMBEDDED_THUMBNAIL_METHOD
            if not raw_full_decode_fallback:
                return None, None
            rgb = raw.postprocess(
                use_camera_wb=True,
                half_size=True,
                no_auto_bright=True,
                output_bps=8,
            )
            image = rgb if isinstance(rgb, Image.Image) else Image.fromarray(rgb)
            return jpeg_thumbnail_from_image(image), RAW_FULL_DECODE_THUMBNAIL_METHOD
    except Exception:
        return None, None


def raw_embedded_jpeg_thumbnail_bytes(file_path: Path) -> tuple[bytes | None, str | None]:
    segment = raw_embedded_jpeg_segment(file_path)
    if segment is None:
        return None, None
    try:
        with Image.open(io.BytesIO(segment.data)) as image:
            oriented = tiff_oriented_image(image, segment.orientation)
            return jpeg_thumbnail_from_image(oriented), RAW_EMBEDDED_JPEG_SEGMENT_THUMBNAIL_METHOD
    except Exception:
        return None, None


def full_preview_from_raw(
    file_path: Path,
    *,
    raw_full_decode_fallback: bool = True,
    rawpy_loader: RawpyLoader = load_rawpy,
) -> bytes | None:
    result = full_preview_from_raw_with_method(
        file_path,
        raw_full_decode_fallback=raw_full_decode_fallback,
        rawpy_loader=rawpy_loader,
    )
    return result.data if result is not None else None


def full_preview_from_raw_with_method(
    file_path: Path,
    *,
    raw_full_decode_fallback: bool = True,
    force_raw_full_decode: bool = False,
    rawpy_loader: RawpyLoader = load_rawpy,
) -> FullPreviewResult | None:
    rawpy = rawpy_loader()
    if rawpy is None:
        return None
    try:
        with rawpy.imread(str(file_path)) as raw:
            if not force_raw_full_decode:
                embedded = embedded_raw_full_preview(rawpy, raw)
                if embedded is not None:
                    width, height = jpeg_dimensions(embedded)
                    return FullPreviewResult(embedded, EMBEDDED_FULL_PREVIEW_METHOD, width, height)
            if not raw_full_decode_fallback:
                return None
            matched = raw_jpeg_matched_full_preview(raw, rawpy)
            if matched is not None:
                return matched
            return neutral_raw_full_preview(raw, rawpy)
    except Exception:
        return None


def neutral_raw_full_preview(raw: Any, rawpy: Any | None = None) -> FullPreviewResult:
    image = raw_postprocess_image(raw, half_size=False, rawpy=rawpy)
    return FullPreviewResult(
        jpeg_from_image(image, quality=FULL_PREVIEW_JPEG_QUALITY, subsampling=0),
        RAW_FULL_DECODE_PREVIEW_METHOD,
        image.width,
        image.height,
    )


def raw_jpeg_matched_full_preview(
    raw: Any,
    rawpy: Any | None = None,
    *,
    debug_dir: Path | None = None,
) -> FullPreviewResult | None:
    formats = getattr(rawpy, "ThumbFormat", None) if rawpy is not None else None
    target = embedded_raw_full_preview_image(raw, formats=formats)
    if target is None:
        return None
    source = raw_postprocess_image(raw, half_size=False, rawpy=rawpy)
    matched = match_raw_preview_to_camera_jpeg(source, target, debug_dir=debug_dir)
    return FullPreviewResult(
        jpeg_from_image(matched, quality=FULL_PREVIEW_JPEG_QUALITY, subsampling=0),
        RAW_MATCHED_PREVIEW_METHOD,
        matched.width,
        matched.height,
    )


def raw_postprocess_image(raw: Any, *, half_size: bool, rawpy: Any | None = None) -> Image.Image:
    kwargs: dict[str, Any] = {}
    if not half_size and rawpy is not None:
        demosaic = getattr(rawpy, "DemosaicAlgorithm", None)
        amaze = getattr(demosaic, "AMAZE", None) if demosaic is not None else None
        if amaze is not None and getattr(amaze, "isSupported", None) is not False:
            kwargs["demosaic_algorithm"] = amaze
        fbdd_modes = getattr(rawpy, "FBDDNoiseReductionMode", None)
        fbdd_light = getattr(fbdd_modes, "Light", None) if fbdd_modes is not None else None
        if fbdd_light is not None:
            kwargs["fbdd_noise_reduction"] = fbdd_light
        kwargs["median_filter_passes"] = 1
    rgb = raw.postprocess(
        use_camera_wb=True,
        half_size=half_size,
        no_auto_bright=True,
        output_bps=8,
        **kwargs,
    )
    return rgb if isinstance(rgb, Image.Image) else Image.fromarray(rgb)


def embedded_raw_thumbnail(rawpy, raw) -> bytes | None:
    try:
        thumb = raw.extract_thumb()
    except Exception:
        return None
    thumb_format = getattr(thumb, "format", None)
    thumb_data = getattr(thumb, "data", None)
    formats = getattr(rawpy, "ThumbFormat", None)
    jpeg_format = getattr(formats, "JPEG", None)
    bitmap_format = getattr(formats, "BITMAP", None)

    if thumb_format == jpeg_format and isinstance(thumb_data, bytes | bytearray):
        try:
            with Image.open(io.BytesIO(bytes(thumb_data))) as image:
                return jpeg_thumbnail_from_image(raw_oriented_embedded_image(image, raw))
        except Exception:
            return None
    if thumb_format == bitmap_format and thumb_data is not None:
        try:
            image = thumb_data if isinstance(thumb_data, Image.Image) else Image.fromarray(thumb_data)
            return jpeg_thumbnail_from_image(raw_oriented_embedded_image(image, raw))
        except Exception:
            return None
    return None


def embedded_raw_full_preview(rawpy, raw) -> bytes | None:
    formats = getattr(rawpy, "ThumbFormat", None)
    image = embedded_raw_full_preview_image(raw, formats=formats)
    if image is None:
        return None
    return jpeg_from_image(image, quality=FULL_PREVIEW_JPEG_QUALITY, subsampling=0)


def embedded_raw_full_preview_image(raw: Any, *, formats: Any | None = None) -> Image.Image | None:
    try:
        thumb = raw.extract_thumb()
    except Exception:
        return None
    thumb_format = getattr(thumb, "format", None)
    thumb_data = getattr(thumb, "data", None)
    if formats is None:
        try:
            import rawpy as _rawpy

            formats = getattr(_rawpy, "ThumbFormat", None)
        except Exception:
            formats = None
    jpeg_format = getattr(formats, "JPEG", None)
    bitmap_format = getattr(formats, "BITMAP", None)

    if thumb_format == jpeg_format and isinstance(thumb_data, bytes | bytearray):
        try:
            with Image.open(io.BytesIO(bytes(thumb_data))) as image:
                return raw_oriented_embedded_image(image, raw)
        except Exception:
            return None
    if thumb_format == bitmap_format and thumb_data is not None:
        try:
            image = thumb_data if isinstance(thumb_data, Image.Image) else Image.fromarray(thumb_data)
            return raw_oriented_embedded_image(image, raw)
        except Exception:
            return None
    return None


def raw_oriented_embedded_image(image: Image.Image, raw: Any) -> Image.Image:
    flip = rawpy_flip_value(raw)
    try:
        if flip == 3:
            return image_without_orientation_metadata(image.transpose(Image.Transpose.ROTATE_180))
        if flip == 5:
            return image_without_orientation_metadata(image.transpose(Image.Transpose.ROTATE_90))
        if flip == 6:
            return image_without_orientation_metadata(image.transpose(Image.Transpose.ROTATE_270))
        if flip in {0, 1}:
            return image_without_orientation_metadata(image)
    except Exception:
        pass
    return exif_oriented_image(image)


def rawpy_flip_value(raw: Any) -> int | None:
    try:
        value = getattr(getattr(raw, "sizes", None), "flip", None)
        return int(value) if value is not None else None
    except Exception:
        return None


def jpeg_thumbnail_from_image(image: Image.Image) -> bytes:
    try:
        image.draft("RGB", (512, 512))
    except Exception:
        pass
    working = exif_oriented_image(image)
    working.thumbnail((512, 512), Image.Resampling.BICUBIC, reducing_gap=2.0)
    return jpeg_from_image(working, quality=84, optimize=False)


def jpeg_from_image(image: Image.Image, *, quality: int, optimize: bool = True, subsampling: int | str | None = None) -> bytes:
    output = io.BytesIO()
    save_kwargs: dict[str, Any] = {"format": "JPEG", "quality": quality, "optimize": optimize}
    if subsampling is not None:
        save_kwargs["subsampling"] = subsampling
    exif_oriented_image(image).convert("RGB").save(output, **save_kwargs)
    return output.getvalue()


def exif_oriented_image(image: Image.Image) -> Image.Image:
    try:
        return ImageOps.exif_transpose(image).copy()
    except Exception:
        return image.copy()


def jpeg_dimensions(data: bytes) -> tuple[int | None, int | None]:
    try:
        with Image.open(io.BytesIO(data)) as image:
            return image.width, image.height
    except Exception:
        return None, None


def is_valid_jpeg_bytes(data: bytes) -> bool:
    if not data:
        return False
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
        return True
    except Exception:
        return False
