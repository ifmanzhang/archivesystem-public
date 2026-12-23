from __future__ import annotations

from typing import Any


def normalize_exiftool_record(record: dict[str, Any]) -> dict[str, str]:
    metadata: dict[str, str] = {}
    mapping = {
        "camera_make": ("IFD0:Make", "EXIF:Make", "Make", "Manufacturer", "DeviceManufacturer"),
        "camera_model": ("IFD0:Model", "EXIF:Model", "Model", "CameraModelName", "DeviceModelName"),
        "lens_model": ("ExifIFD:LensModel", "EXIF:LensModel", "Composite:LensID", "LensModel", "LensID", "Lens"),
        "shot_at": ("ExifIFD:DateTimeOriginal", "EXIF:DateTimeOriginal", "DateTimeOriginal", "CreateDate", "MediaCreateDate"),
        "file_format": ("File:FileTypeExtension", "File:FileType", "FileTypeExtension", "FileType"),
        "iso": ("ExifIFD:ISO", "EXIF:ISO", "Composite:ISO", "ISO", "BaseISO", "PhotographicSensitivity"),
        "aperture": ("ExifIFD:FNumber", "EXIF:FNumber", "Composite:Aperture", "Composite:FNumber", "FNumber", "Aperture"),
        "shutter_speed": ("ExifIFD:ExposureTime", "EXIF:ExposureTime", "Composite:ShutterSpeed", "ExposureTime", "ShutterSpeed"),
        "focal_length": ("ExifIFD:FocalLength", "EXIF:FocalLength", "Composite:FocalLength", "FocalLength"),
        "image_width": ("Composite:ImageWidth", "ExifIFD:ExifImageWidth", "EXIF:ExifImageWidth", "ImageWidth", "ExifImageWidth", "SourceImageWidth"),
        "image_height": ("Composite:ImageHeight", "ExifIFD:ExifImageHeight", "EXIF:ExifImageHeight", "ImageHeight", "ExifImageHeight", "SourceImageHeight"),
        "duration": ("Duration",),
        "codec": ("CompressorID", "CompressorName", "VideoCodec", "VideoFormatVideoFrameVideoCodec", "CodecID"),
        "fps": ("VideoFrameRate", "FrameRate"),
        "color_primaries": ("ColorPrimaries",),
        "transfer_characteristics": ("TransferCharacteristics", "TransferFunction"),
        "matrix_coefficients": ("MatrixCoefficients",),
        "bit_depth": ("BitDepth", "BitsPerSample"),
        "profile": ("Profile", "FormatProfile"),
        "gamma": ("Gamma", "PictureProfile", "ColorMode", "CaptureGammaEquation"),
    }
    for output_key, source_keys in mapping.items():
        value = _first(record, source_keys)
        if value is None:
            continue
        normalized = normalize_metadata_value(output_key, value)
        if normalized == "":
            continue
        metadata[output_key] = normalized
    sony_gamma = _group_item_value(record, {"capturegammaequation", "gammaequation"})
    if sony_gamma:
        metadata["gamma"] = normalize_metadata_value("gamma", sony_gamma)
        text = str(sony_gamma).lower()
        if "s-log3" in text or "slog3" in text:
            metadata.setdefault("transfer_characteristics", "s-log3")
            if "cine" in text:
                metadata.setdefault("color_primaries", "s-gamut3.cine")
    sony_gamut = _group_item_value(record, {"capturecolorgamut", "colorgamut", "capturecolorspace", "colorspace"})
    sony_gamut = sony_gamut or _group_item_value(record, {"capturecolorprimaries", "colorprimaries"})
    if sony_gamut:
        metadata["color_primaries"] = normalize_metadata_value("color_primaries", sony_gamut)
    return metadata


def normalize_metadata_value(key: str, value: Any) -> str:
    if isinstance(value, tuple) and len(value) == 2:
        numerator, denominator = value
        value = numerator / denominator if denominator else numerator
    text = str(value).strip()
    if key == "focal_length":
        try:
            numeric = float(text.lower().replace("mm", "").strip())
        except ValueError:
            return text
        if 0 < numeric < 1:
            numeric *= 100
        rounded = round(numeric, 1)
        return str(int(rounded)) if rounded.is_integer() else str(rounded)
    if key == "shutter_speed":
        try:
            numeric = float(text.lower().rstrip("s").strip())
        except ValueError:
            return text
        if numeric <= 0:
            return ""
        return text
    if key == "shot_at" and len(text) >= 19 and text[4] == ":" and text[7] == ":":
        return f"{text[0:4]}-{text[5:7]}-{text[8:]}"
    if key == "file_format":
        return text.lower().lstrip(".")
    return text


def _first(record: dict[str, Any], keys: tuple[str, ...]) -> Any | None:
    for key in keys:
        value = _record_value(record, key)
        if value not in (None, ""):
            return value
    return None


def _group_item_value(record: dict[str, Any], wanted_names: set[str]) -> Any | None:
    names = _record_value(record, "AcquisitionRecordGroupItemName")
    values = _record_value(record, "AcquisitionRecordGroupItemValue")
    if names in (None, "") or values in (None, ""):
        return None
    if isinstance(names, list) and isinstance(values, list):
        for name, value in zip(names, values):
            normalized = "".join(ch for ch in str(name).lower() if ch.isalnum())
            if normalized in wanted_names and value not in (None, ""):
                return value
        return None
    normalized = "".join(ch for ch in str(names).lower() if ch.isalnum())
    if normalized in wanted_names:
        return values
    return None


def _record_value(record: dict[str, Any], key: str) -> Any | None:
    value = record.get(key)
    if value not in (None, ""):
        return value
    wanted = _exiftool_leaf_key(key)
    for record_key, record_value in record.items():
        if record_value in (None, ""):
            continue
        if _exiftool_leaf_key(str(record_key)) == wanted:
            return record_value
    return None


def _exiftool_leaf_key(key: str) -> str:
    leaf = key.rsplit(":", 1)[-1]
    if " (" in leaf and leaf.endswith(")"):
        leaf = leaf.rsplit(" (", 1)[0]
    return leaf


__all__ = ["normalize_exiftool_record", "normalize_metadata_value"]
