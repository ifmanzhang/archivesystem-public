from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


def apply_cube_lut_to_image(
    source: Path,
    target: Path,
    cube_path: Path,
    *,
    device: str | None = None,
    require_cuda: bool = True,
    jpeg_quality: int = 92,
) -> dict[str, str | bool]:
    """Apply a 3D .cube LUT with torch tensor sampling.

    Production callers keep require_cuda=True so this never silently becomes a
    CPU color pipeline. Tests can pass device="cpu", require_cuda=False.
    """
    import torch

    resolved_device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    if require_cuda and resolved_device != "cuda":
        raise RuntimeError("CUDA is required for ArchiveSystem GPU LUT processing")
    if resolved_device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA requested for GPU LUT processing, but torch.cuda is not available")

    lut = _read_cube_lut(cube_path)
    with Image.open(source) as image:
        rgb = image.convert("RGB")
        array = np.asarray(rgb, dtype=np.float32) / 255.0

    image_tensor = torch.from_numpy(array).to(resolved_device)
    lut_tensor = _lut_to_tensor(torch, lut, resolved_device)
    output = _sample_lut(torch, image_tensor, lut_tensor, lut)
    output_u8 = (output.clamp(0.0, 1.0).mul(255.0).round().to("cpu").numpy()).astype(np.uint8)

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.stem}.tmp{target.suffix}")
    Image.fromarray(output_u8, "RGB").save(tmp, format="JPEG", quality=jpeg_quality, optimize=True)
    tmp.replace(target)
    if resolved_device == "cuda":
        torch.cuda.empty_cache()
    return {"lut": "torch_cuda" if resolved_device == "cuda" else "torch_cpu", "gpu_lut": resolved_device == "cuda"}


def _lut_to_tensor(torch: Any, lut: dict[str, Any], device: str) -> Any:
    size = int(lut["size"])
    values = lut["values"]
    array = np.zeros((size, size, size, 3), dtype=np.float32)
    index = 0
    for b in range(size):
        for g in range(size):
            for r in range(size):
                array[r, g, b] = values[index]
                index += 1
    return torch.from_numpy(array).to(device)


def _sample_lut(torch: Any, image: Any, lut_tensor: Any, lut: dict[str, Any]) -> Any:
    size = int(lut["size"])
    domain_min = torch.tensor(lut["domain_min"], dtype=image.dtype, device=image.device)
    domain_max = torch.tensor(lut["domain_max"], dtype=image.dtype, device=image.device)
    normalized = ((image - domain_min) / (domain_max - domain_min).clamp_min(1e-6)).clamp(0.0, 1.0)
    scaled = normalized * float(size - 1)

    floor = torch.floor(scaled)
    lower = floor.to(torch.long)
    upper = (lower + 1).clamp(max=size - 1)
    frac = scaled - floor

    r0, g0, b0 = lower[..., 0], lower[..., 1], lower[..., 2]
    r1, g1, b1 = upper[..., 0], upper[..., 1], upper[..., 2]
    fr, fg, fb = frac[..., 0:1], frac[..., 1:2], frac[..., 2:3]

    c000 = lut_tensor[r0, g0, b0]
    c100 = lut_tensor[r1, g0, b0]
    c010 = lut_tensor[r0, g1, b0]
    c110 = lut_tensor[r1, g1, b0]
    c001 = lut_tensor[r0, g0, b1]
    c101 = lut_tensor[r1, g0, b1]
    c011 = lut_tensor[r0, g1, b1]
    c111 = lut_tensor[r1, g1, b1]

    c00 = c000 * (1.0 - fr) + c100 * fr
    c10 = c010 * (1.0 - fr) + c110 * fr
    c01 = c001 * (1.0 - fr) + c101 * fr
    c11 = c011 * (1.0 - fr) + c111 * fr
    c0 = c00 * (1.0 - fg) + c10 * fg
    c1 = c01 * (1.0 - fg) + c11 * fg
    return c0 * (1.0 - fb) + c1 * fb


def _read_cube_lut(path: Path) -> dict[str, Any]:
    size: int | None = None
    domain_min = (0.0, 0.0, 0.0)
    domain_max = (1.0, 1.0, 1.0)
    values: list[tuple[float, float, float]] = []
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        key = parts[0].upper()
        if key == "TITLE":
            continue
        if key == "LUT_3D_SIZE" and len(parts) >= 2:
            size = int(parts[1])
            continue
        if key == "DOMAIN_MIN" and len(parts) >= 4:
            domain_min = (float(parts[1]), float(parts[2]), float(parts[3]))
            continue
        if key == "DOMAIN_MAX" and len(parts) >= 4:
            domain_max = (float(parts[1]), float(parts[2]), float(parts[3]))
            continue
        if len(parts) >= 3:
            try:
                values.append((float(parts[0]), float(parts[1]), float(parts[2])))
            except ValueError:
                continue
    if size is None or size <= 1:
        raise RuntimeError(f"Invalid .cube LUT: {path}")
    expected = size * size * size
    if len(values) < expected:
        raise RuntimeError(f"Invalid .cube LUT: expected {expected} values, found {len(values)}")
    return {"size": size, "values": values[:expected], "domain_min": domain_min, "domain_max": domain_max}
