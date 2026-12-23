from __future__ import annotations

import hashlib
from pathlib import Path

from backend.app.domains.video.luts.video_lut_models import CubeLut


def read_cube_lut(path: Path) -> CubeLut:
    size: int | None = None
    domain_min = (0.0, 0.0, 0.0)
    domain_max = (1.0, 1.0, 1.0)
    values: list[tuple[float, float, float]] = []
    for raw_line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        keyword = parts[0].upper()
        if keyword == "LUT_3D_SIZE" and len(parts) >= 2:
            size = int(parts[1])
            continue
        if keyword == "DOMAIN_MIN" and len(parts) >= 4:
            domain_min = (float(parts[1]), float(parts[2]), float(parts[3]))
            continue
        if keyword == "DOMAIN_MAX" and len(parts) >= 4:
            domain_max = (float(parts[1]), float(parts[2]), float(parts[3]))
            continue
        if keyword in {"TITLE", "LUT_1D_SIZE"}:
            continue
        if len(parts) >= 3:
            try:
                values.append((_clamp01(float(parts[0])), _clamp01(float(parts[1])), _clamp01(float(parts[2]))))
            except ValueError:
                continue
    if not size or size < 2:
        raise ValueError(f"invalid 3D LUT size in {path.name}")
    expected = size * size * size
    if len(values) < expected:
        raise ValueError(f"3D LUT {path.name} has {len(values)} entries, expected {expected}")
    return CubeLut(size=size, values=tuple(values[:expected]), domain_min=domain_min, domain_max=domain_max)


def ensure_gpu_lut_shader(cube_path: Path, target_dir: Path, *, max_size: int | None = None) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    raw = cube_path.read_bytes()
    import os

    shader_size = max(2, min(int(max_size or os.getenv("ARCHIVE_GPU_LUT_SHADER_SIZE", "9")), 33))
    digest = hashlib.sha256(raw + str(shader_size).encode("ascii")).hexdigest()[:16]
    shader_path = target_dir / f"{cube_path.stem}.{shader_size}.{digest}.hook"
    if shader_path.exists():
        return shader_path
    lut = read_cube_lut(cube_path)
    sampled = resample_cube_lut(lut, min(shader_size, lut.size))
    shader_path.write_text(cube_lut_to_mpv_hook(sampled), encoding="utf-8")
    return shader_path


def resample_cube_lut(lut: CubeLut, target_size: int) -> CubeLut:
    if lut.size == target_size:
        return lut
    values: list[tuple[float, float, float]] = []
    for b in range(target_size):
        for g in range(target_size):
            for r in range(target_size):
                values.append(_sample_cube_lut(lut, r / (target_size - 1), g / (target_size - 1), b / (target_size - 1)))
    return CubeLut(size=target_size, values=tuple(values), domain_min=lut.domain_min, domain_max=lut.domain_max)


def cube_lut_to_mpv_hook(lut: CubeLut) -> str:
    entries = []
    for value in lut.values:
        entries.append(f"    vec3({value[0]:.8f}, {value[1]:.8f}, {value[2]:.8f})")
    domain_min = ", ".join(f"{value:.8f}" for value in lut.domain_min)
    domain_max = ", ".join(f"{value:.8f}" for value in lut.domain_max)
    return (
        "//!HOOK MAIN\n"
        "//!BIND HOOKED\n"
        "//!DESC ArchiveSystem GPU 3D LUT\n"
        f"#define ARCHIVE_LUT_SIZE {lut.size}\n"
        f"const vec3 ARCHIVE_DOMAIN_MIN = vec3({domain_min});\n"
        f"const vec3 ARCHIVE_DOMAIN_MAX = vec3({domain_max});\n"
        f"const vec3 ARCHIVE_LUT[{len(lut.values)}] = vec3[](\n"
        + ",\n".join(entries)
        + "\n);\n"
        "vec3 archive_lut_at(int r, int g, int b) {\n"
        "    return ARCHIVE_LUT[r + ARCHIVE_LUT_SIZE * (g + ARCHIVE_LUT_SIZE * b)];\n"
        "}\n"
        "vec3 archive_apply_lut(vec3 color) {\n"
        "    vec3 normalized = clamp((color - ARCHIVE_DOMAIN_MIN) / max(ARCHIVE_DOMAIN_MAX - ARCHIVE_DOMAIN_MIN, vec3(0.000001)), 0.0, 1.0);\n"
        "    vec3 p = normalized * float(ARCHIVE_LUT_SIZE - 1);\n"
        "    ivec3 p0 = ivec3(floor(p));\n"
        "    ivec3 p1 = min(p0 + ivec3(1), ivec3(ARCHIVE_LUT_SIZE - 1));\n"
        "    vec3 f = fract(p);\n"
        "    vec3 c000 = archive_lut_at(p0.r, p0.g, p0.b);\n"
        "    vec3 c100 = archive_lut_at(p1.r, p0.g, p0.b);\n"
        "    vec3 c010 = archive_lut_at(p0.r, p1.g, p0.b);\n"
        "    vec3 c110 = archive_lut_at(p1.r, p1.g, p0.b);\n"
        "    vec3 c001 = archive_lut_at(p0.r, p0.g, p1.b);\n"
        "    vec3 c101 = archive_lut_at(p1.r, p0.g, p1.b);\n"
        "    vec3 c011 = archive_lut_at(p0.r, p1.g, p1.b);\n"
        "    vec3 c111 = archive_lut_at(p1.r, p1.g, p1.b);\n"
        "    vec3 c00 = mix(c000, c100, f.r);\n"
        "    vec3 c10 = mix(c010, c110, f.r);\n"
        "    vec3 c01 = mix(c001, c101, f.r);\n"
        "    vec3 c11 = mix(c011, c111, f.r);\n"
        "    vec3 c0 = mix(c00, c10, f.g);\n"
        "    vec3 c1 = mix(c01, c11, f.g);\n"
        "    return clamp(mix(c0, c1, f.b), 0.0, 1.0);\n"
        "}\n"
        "vec4 hook() {\n"
        "    vec4 color = HOOKED_tex(HOOKED_pos);\n"
        "    color.rgb = archive_apply_lut(color.rgb);\n"
        "    return color;\n"
        "}\n"
    )


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _cube_value(lut: CubeLut, r: int, g: int, b: int) -> tuple[float, float, float]:
    return lut.values[r + lut.size * (g + lut.size * b)]


def _sample_cube_lut(lut: CubeLut, r: float, g: float, b: float) -> tuple[float, float, float]:
    size = lut.size
    pr = _clamp01(r) * (size - 1)
    pg = _clamp01(g) * (size - 1)
    pb = _clamp01(b) * (size - 1)
    r0, g0, b0 = int(pr), int(pg), int(pb)
    r1, g1, b1 = min(r0 + 1, size - 1), min(g0 + 1, size - 1), min(b0 + 1, size - 1)
    fr, fg, fb = pr - r0, pg - g0, pb - b0

    def mix(a: tuple[float, float, float], c: tuple[float, float, float], t: float) -> tuple[float, float, float]:
        return (a[0] * (1 - t) + c[0] * t, a[1] * (1 - t) + c[1] * t, a[2] * (1 - t) + c[2] * t)

    c000 = _cube_value(lut, r0, g0, b0)
    c100 = _cube_value(lut, r1, g0, b0)
    c010 = _cube_value(lut, r0, g1, b0)
    c110 = _cube_value(lut, r1, g1, b0)
    c001 = _cube_value(lut, r0, g0, b1)
    c101 = _cube_value(lut, r1, g0, b1)
    c011 = _cube_value(lut, r0, g1, b1)
    c111 = _cube_value(lut, r1, g1, b1)
    c00 = mix(c000, c100, fr)
    c10 = mix(c010, c110, fr)
    c01 = mix(c001, c101, fr)
    c11 = mix(c011, c111, fr)
    c0 = mix(c00, c10, fg)
    c1 = mix(c01, c11, fg)
    return mix(c0, c1, fb)
