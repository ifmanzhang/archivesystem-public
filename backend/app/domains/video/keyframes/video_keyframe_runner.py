from __future__ import annotations

import os
from pathlib import Path
import subprocess

from backend.app.domains.video.luts.video_luts import BUILTIN_HLG_TO_REC709, LutMatch, is_builtin_hlg_to_rec709
from backend.app.domains.video.video_models import ProxyDiagnostics


def extract_keyframe(ffmpeg_path: str, source: Path, target: Path, ms: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.stem}.tmp{target.suffix}")
    command = [
        ffmpeg_path,
        "-y",
        "-hide_banner",
        "-ss",
        f"{ms / 1000:.3f}",
        "-i",
        str(source),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(tmp),
    ]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffmpeg keyframe extraction failed")
    os.replace(tmp, target)


def extract_keyframe_lut(ffmpeg_path: str, source: Path, target: Path, ms: int, lut: LutMatch) -> ProxyDiagnostics:
    if is_builtin_hlg_to_rec709(lut):
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f"{target.stem}.tmp{target.suffix}")
        filter_chain = (
            "zscale=pin=bt2020:tin=arib-std-b67:min=bt2020nc:t=linear:npl=1000,"
            "format=gbrpf32le,"
            "tonemap=tonemap=hable:desat=0,"
            "zscale=p=bt709:t=bt709:m=bt709:r=tv,"
            "format=yuv420p"
        )
        command = [
            ffmpeg_path,
            "-y",
            "-hide_banner",
            "-ss",
            f"{ms / 1000:.3f}",
            "-i",
            str(source),
            "-frames:v",
            "1",
            "-vf",
            filter_chain,
            "-q:v",
            "2",
            str(tmp),
        ]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "ffmpeg HLG keyframe extraction failed")
        os.replace(tmp, target)
        return {"profile": "builtin_hlg_keyframe_tonemap", "decode": "software", "lut": BUILTIN_HLG_TO_REC709, "gpu_lut": False}
    if not lut.lut_path:
        raise RuntimeError("video keyframe GPU LUT requires a matched or manually selected LUT")
    target.parent.mkdir(parents=True, exist_ok=True)
    raw_frame = target.with_name(f"{target.stem}.rawtmp.jpg")
    try:
        extract_keyframe(ffmpeg_path, source, raw_frame, ms)
        from backend.app.gpu_lut import apply_cube_lut_to_image

        diagnostics = apply_cube_lut_to_image(raw_frame, target, lut.lut_path)
        return {"profile": "torch_cuda_keyframe_lut", "decode": "software", "lut": str(diagnostics["lut"]), "gpu_lut": True}
    finally:
        if raw_frame.exists():
            raw_frame.unlink()
