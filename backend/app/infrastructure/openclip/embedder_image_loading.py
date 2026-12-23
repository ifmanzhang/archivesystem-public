from __future__ import annotations

from pathlib import Path

from PIL import Image

from ...image_support import open_pillow_image


RAW_IMAGE_EXTENSIONS = {
    ".arw",
    ".srf",
    ".sr2",
    ".dng",
    ".cr2",
    ".cr3",
    ".nef",
    ".raf",
    ".orf",
    ".rw2",
    ".rwl",
    ".pef",
    ".srw",
}


def _load_rgb_image(path: Path) -> Image.Image:
    if path.suffix.lower() in RAW_IMAGE_EXTENSIONS:
        return _load_raw_image(path)
    with open_pillow_image(path) as image:
        return image.convert("RGB")


def _load_and_preprocess(path: Path, preprocess):
    image = _load_rgb_image(path)
    try:
        return preprocess(image)
    finally:
        image.close()


def _load_raw_image(path: Path) -> Image.Image:
    try:
        import rawpy
    except Exception as exc:
        raise RuntimeError("RAW 解码依赖 rawpy 未安装，无法为 RAW 生成 OpenCLIP embedding。") from exc

    with rawpy.imread(str(path)) as raw:
        rgb = raw.postprocess(
            use_camera_wb=True,
            half_size=True,
            no_auto_bright=True,
            output_bps=8,
        )
    if isinstance(rgb, Image.Image):
        return rgb.convert("RGB")
    return Image.fromarray(rgb).convert("RGB")
