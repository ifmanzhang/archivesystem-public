from __future__ import annotations

from dataclasses import dataclass
import io
import struct
from pathlib import Path

from PIL import Image, ImageOps


@dataclass(frozen=True)
class RawEmbeddedJpegSegment:
    data: bytes
    orientation: int | None = None


def raw_embedded_jpeg_segment_bytes(file_path: Path, *, max_segment_bytes: int = 32 * 1024 * 1024) -> bytes | None:
    segment = raw_embedded_jpeg_segment(file_path, max_segment_bytes=max_segment_bytes)
    return segment.data if segment is not None else None


def raw_embedded_jpeg_segment(
    file_path: Path,
    *,
    max_segment_bytes: int = 32 * 1024 * 1024,
) -> RawEmbeddedJpegSegment | None:
    try:
        file_size = file_path.stat().st_size
        with file_path.open("rb") as handle:
            header = handle.read(16)
            if header.startswith(b"\xff\xd8"):
                if file_size > max_segment_bytes:
                    return None
                handle.seek(0)
                data = handle.read(file_size)
                return RawEmbeddedJpegSegment(data, _jpeg_orientation(data)) if _is_valid_jpeg_bytes(data) else None
            if header[:2] == b"II":
                endian = "<"
            elif header[:2] == b"MM":
                endian = ">"
            else:
                return None
            if len(header) < 8 or _unpack_tiff_number(endian, "H", header[2:4]) != 42:
                return None
            first_ifd = _unpack_tiff_number(endian, "I", header[4:8])
            return _raw_embedded_jpeg_segment_from_tiff(handle, endian, first_ifd, file_size, max_segment_bytes)
    except Exception:
        return None


def tiff_oriented_image(image: Image.Image, orientation: int | None) -> Image.Image:
    value = _valid_orientation(orientation)
    try:
        transposed = {
            2: Image.Transpose.FLIP_LEFT_RIGHT,
            3: Image.Transpose.ROTATE_180,
            4: Image.Transpose.FLIP_TOP_BOTTOM,
            5: Image.Transpose.TRANSPOSE,
            6: Image.Transpose.ROTATE_270,
            7: Image.Transpose.TRANSVERSE,
            8: Image.Transpose.ROTATE_90,
        }.get(value)
        if transposed is not None:
            return _copy_without_exif(image.transpose(transposed))
        if value == 1:
            return _copy_without_exif(image)
    except Exception:
        pass
    try:
        return ImageOps.exif_transpose(image).copy()
    except Exception:
        return image.copy()


def _raw_embedded_jpeg_segment_from_tiff(
    handle,
    endian: str,
    first_ifd: int,
    file_size: int,
    max_segment_bytes: int,
) -> RawEmbeddedJpegSegment | None:
    best: RawEmbeddedJpegSegment | None = None
    queue = [(first_ifd, None)]
    seen: set[int] = set()
    while queue and len(seen) < 48:
        offset, inherited_orientation = queue.pop(0)
        if offset in seen or offset <= 0 or offset >= file_size:
            continue
        seen.add(offset)
        parsed = _read_classic_tiff_ifd(handle, endian, offset, file_size)
        if parsed is None:
            continue
        entries, next_ifd = parsed
        orientation = (
            _valid_orientation(_first_tiff_number(handle, entries.get(274), endian, file_size))
            or inherited_orientation
        )
        queue.extend((ifd_offset, orientation) for ifd_offset in _tiff_ifd_offsets(handle, entries, endian, file_size))
        if next_ifd:
            queue.append((next_ifd, orientation))
        for jpeg_offset, jpeg_length in _tiff_jpeg_candidates(handle, entries, endian, file_size):
            data = _read_jpeg_segment(handle, jpeg_offset, jpeg_length, file_size, max_segment_bytes)
            if data is not None and (best is None or len(data) > len(best.data)):
                best = RawEmbeddedJpegSegment(data, orientation or _jpeg_orientation(data))
    return best


def _read_classic_tiff_ifd(handle, endian: str, offset: int, file_size: int) -> tuple[dict[int, tuple[int, int, bytes]], int] | None:
    if offset + 2 > file_size:
        return None
    handle.seek(offset)
    count_data = handle.read(2)
    if len(count_data) != 2:
        return None
    entry_count = _unpack_tiff_number(endian, "H", count_data)
    if entry_count <= 0 or entry_count > 4096:
        return None
    entries_data = handle.read(entry_count * 12)
    if len(entries_data) != entry_count * 12:
        return None
    entries: dict[int, tuple[int, int, bytes]] = {}
    for index in range(entry_count):
        raw_entry = entries_data[index * 12 : (index + 1) * 12]
        tag = _unpack_tiff_number(endian, "H", raw_entry[0:2])
        field_type = _unpack_tiff_number(endian, "H", raw_entry[2:4])
        value_count = _unpack_tiff_number(endian, "I", raw_entry[4:8])
        entries[tag] = (field_type, value_count, raw_entry[8:12])
    next_data = handle.read(4)
    next_ifd = _unpack_tiff_number(endian, "I", next_data) if len(next_data) == 4 else 0
    return entries, next_ifd


def _tiff_ifd_offsets(handle, entries: dict[int, tuple[int, int, bytes]], endian: str, file_size: int) -> list[int]:
    offsets: list[int] = []
    for tag in (330, 34665):
        offsets.extend(_tiff_entry_numbers(handle, entries.get(tag), endian, file_size))
    return [offset for offset in offsets if 0 < offset < file_size]


def _tiff_jpeg_candidates(handle, entries: dict[int, tuple[int, int, bytes]], endian: str, file_size: int) -> list[tuple[int, int]]:
    candidates: list[tuple[int, int]] = []
    candidates.extend(
        zip(
            _tiff_entry_numbers(handle, entries.get(513), endian, file_size),
            _tiff_entry_numbers(handle, entries.get(514), endian, file_size),
        )
    )
    if _first_tiff_number(handle, entries.get(259), endian, file_size) in {6, 7}:
        candidates.extend(
            zip(
                _tiff_entry_numbers(handle, entries.get(273), endian, file_size),
                _tiff_entry_numbers(handle, entries.get(279), endian, file_size),
            )
        )
        candidates.extend(
            zip(
                _tiff_entry_numbers(handle, entries.get(324), endian, file_size),
                _tiff_entry_numbers(handle, entries.get(325), endian, file_size),
            )
        )
    return candidates


def _read_jpeg_segment(handle, offset: int, length: int, file_size: int, max_segment_bytes: int) -> bytes | None:
    if offset <= 0 or length <= 0 or length > max_segment_bytes or offset + length > file_size:
        return None
    handle.seek(offset)
    data = handle.read(length)
    if len(data) != length or not data.startswith(b"\xff\xd8"):
        return None
    return data if _is_valid_jpeg_bytes(data) else None


def _first_tiff_number(handle, entry: tuple[int, int, bytes] | None, endian: str, file_size: int) -> int | None:
    values = _tiff_entry_numbers(handle, entry, endian, file_size)
    return values[0] if values else None


def _tiff_entry_numbers(handle, entry: tuple[int, int, bytes] | None, endian: str, file_size: int) -> list[int]:
    if entry is None:
        return []
    field_type, value_count, raw_value = entry
    type_sizes = {1: 1, 3: 2, 4: 4, 9: 4, 13: 4}
    item_size = type_sizes.get(field_type)
    if item_size is None or value_count <= 0:
        return []
    total_size = item_size * value_count
    if total_size <= 4:
        data = raw_value[:total_size]
    else:
        data_offset = _unpack_tiff_number(endian, "I", raw_value)
        if data_offset <= 0 or data_offset + total_size > file_size:
            return []
        position = handle.tell()
        try:
            handle.seek(data_offset)
            data = handle.read(total_size)
        finally:
            handle.seek(position)
        if len(data) != total_size:
            return []
    return _unpack_tiff_values(endian, field_type, data, value_count)


def _unpack_tiff_values(endian: str, field_type: int, data: bytes, value_count: int) -> list[int]:
    if field_type == 1:
        return list(data[:value_count])
    format_by_type = {3: "H", 4: "I", 9: "i", 13: "I"}
    item_format = format_by_type.get(field_type)
    if item_format is None:
        return []
    item_size = struct.calcsize(endian + item_format)
    available = min(value_count, len(data) // item_size)
    if available <= 0:
        return []
    return list(struct.unpack(endian + item_format * available, data[: item_size * available]))


def _unpack_tiff_number(endian: str, item_format: str, data: bytes) -> int:
    return int(struct.unpack(endian + item_format, data[: struct.calcsize(endian + item_format)])[0])


def _valid_orientation(value: int | None) -> int | None:
    try:
        orientation = int(value) if value is not None else None
    except Exception:
        return None
    return orientation if orientation in {1, 2, 3, 4, 5, 6, 7, 8} else None


def _jpeg_orientation(data: bytes) -> int | None:
    try:
        with Image.open(io.BytesIO(data)) as image:
            return _valid_orientation(image.getexif().get(274))
    except Exception:
        return None


def _copy_without_exif(image: Image.Image) -> Image.Image:
    copied = image.copy()
    copied.info.pop("exif", None)
    return copied


def _is_valid_jpeg_bytes(data: bytes) -> bool:
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
        return True
    except Exception:
        return False
