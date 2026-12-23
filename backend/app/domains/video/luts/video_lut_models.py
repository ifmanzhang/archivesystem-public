from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


BUILTIN_HLG_TO_REC709 = "builtin_hlg_to_rec709"
BUILTIN_HLG_TO_REC709_LABEL = "BT.2020 HLG to Rec.709"
DIRECT_REC709_PROXY = "direct_rec709_proxy"
DIRECT_REC709_PROXY_LABEL = "Direct Rec.709 / SDR"


@dataclass(frozen=True)
class LutMatch:
    status: str
    lut_path: Path | None = None
    rule_name: str | None = None


@dataclass(frozen=True)
class CubeLut:
    size: int
    values: tuple[tuple[float, float, float], ...]
    domain_min: tuple[float, float, float] = (0.0, 0.0, 0.0)
    domain_max: tuple[float, float, float] = (1.0, 1.0, 1.0)
