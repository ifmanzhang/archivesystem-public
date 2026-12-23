from __future__ import annotations

from difflib import SequenceMatcher
import json
from pathlib import Path
import re
from typing import Any

from backend.app.domains.video.luts.video_lut_models import (
    BUILTIN_HLG_TO_REC709,
    BUILTIN_HLG_TO_REC709_LABEL,
    DIRECT_REC709_PROXY,
    DIRECT_REC709_PROXY_LABEL,
    LutMatch,
)


BUILTIN_LUT_DIR = Path(__file__).resolve().parent / "builtin"


def match_lut(metadata: dict[str, str], lut_dir: Path | None) -> LutMatch:
    manual = str(metadata.get("manual_lut_file") or "").strip()
    lut_dirs = _candidate_lut_dirs(lut_dir, create_user_dir=False)
    if manual:
        for directory in lut_dirs:
            manual_match = _manual_lut_match(manual, directory, metadata.get("manual_lut_rule"))
            if manual_match.status == "matched":
                return manual_match
    if _metadata_is_bt2020_hlg(metadata):
        return LutMatch(BUILTIN_HLG_TO_REC709, None, BUILTIN_HLG_TO_REC709_LABEL)
    if _metadata_is_direct_rec709(metadata):
        return LutMatch(DIRECT_REC709_PROXY, None, DIRECT_REC709_PROXY_LABEL)
    for directory in lut_dirs:
        match = _match_lut_in_dir(metadata, directory)
        if match.status == "matched":
            return match
    return LutMatch("unmatched")


def lut_status(lut_dir: Path | None) -> dict[str, Any]:
    lut_dirs = _candidate_lut_dirs(lut_dir, create_user_dir=True)
    rules = [rule for directory in lut_dirs for rule in _load_lut_rules(directory / "luts.json")]
    return {
        "configured": bool(lut_dirs),
        "rules": len(rules),
        "lut_files": sum(len(list(directory.rglob("*.cube"))) for directory in lut_dirs),
        "directory": "",
        "luts": list_video_luts(lut_dir),
    }


def list_video_luts(lut_dir: Path | None) -> list[dict[str, str]]:
    output: list[dict[str, str]] = []
    seen: set[str] = set()
    for directory in _candidate_lut_dirs(lut_dir, create_user_dir=True):
        for item in _list_video_luts_in_dir(directory):
            file_name = item["file"]
            if file_name in seen:
                continue
            seen.add(file_name)
            output.append(item)
    return output


def _candidate_lut_dirs(lut_dir: Path | None, *, create_user_dir: bool) -> list[Path]:
    dirs: list[Path] = []
    if lut_dir:
        if create_user_dir:
            lut_dir.mkdir(parents=True, exist_ok=True)
        if lut_dir.exists():
            dirs.append(lut_dir.resolve())
    if BUILTIN_LUT_DIR.exists():
        dirs.append(BUILTIN_LUT_DIR.resolve())
    unique: list[Path] = []
    seen: set[Path] = set()
    for directory in dirs:
        if directory in seen:
            continue
        seen.add(directory)
        unique.append(directory)
    return unique


def _match_lut_in_dir(metadata: dict[str, str], lut_dir: Path) -> LutMatch:
    rules = _load_lut_rules(lut_dir / "luts.json")
    haystack = " ".join(str(value) for value in metadata.values() if value)
    best: tuple[float, LutMatch] | None = None
    for rule in sorted(rules, key=lambda item: int(item.get("priority", 0) or 0), reverse=True):
        if _lut_rule_matches(rule, haystack):
            candidate = _rule_lut_candidate(rule, lut_dir)
            if candidate:
                return LutMatch("matched", candidate, str(rule.get("name") or candidate.stem))
        score = _lut_rule_score(rule, haystack)
        if score >= 0.62:
            candidate = _rule_lut_candidate(rule, lut_dir)
            if candidate:
                match = LutMatch("matched", candidate, str(rule.get("name") or candidate.stem))
                if best is None or score > best[0]:
                    best = (score, match)
    if best:
        return best[1]
    return LutMatch("unmatched")


def _rule_lut_candidate(rule: dict[str, Any], lut_dir: Path) -> Path | None:
    candidate = (lut_dir / str(rule.get("file", ""))).resolve()
    try:
        candidate.relative_to(lut_dir.resolve())
    except ValueError:
        return None
    if candidate.exists() and candidate.suffix.lower() == ".cube":
        return candidate
    return None


def _list_video_luts_in_dir(lut_dir: Path) -> list[dict[str, str]]:
    lut_root = lut_dir.resolve()
    rules = _load_lut_rules(lut_dir / "luts.json")
    output: list[dict[str, str]] = []
    seen: set[str] = set()
    for rule in sorted(rules, key=lambda item: int(item.get("priority", 0) or 0), reverse=True):
        file_name = str(rule.get("file") or "").replace("\\", "/")
        if not file_name or file_name in seen:
            continue
        candidate = (lut_dir / file_name).resolve()
        try:
            candidate.relative_to(lut_root)
        except ValueError:
            continue
        if not candidate.exists() or candidate.suffix.lower() != ".cube":
            continue
        seen.add(file_name)
        output.append(
            {
                "file": file_name,
                "name": str(rule.get("name") or candidate.stem),
                "vendor": str(rule.get("vendor") or ""),
            }
        )
    for candidate in sorted(lut_dir.rglob("*.cube")):
        file_name = candidate.resolve().relative_to(lut_root).as_posix()
        if file_name in seen:
            continue
        output.append({"file": file_name, "name": candidate.stem, "vendor": ""})
    return output


def is_builtin_hlg_to_rec709(lut: LutMatch) -> bool:
    return lut.status == BUILTIN_HLG_TO_REC709


def is_direct_rec709_proxy(lut: LutMatch) -> bool:
    return lut.status == DIRECT_REC709_PROXY


def proxy_color_transform_available(lut: LutMatch) -> bool:
    return bool(lut.lut_path) or is_builtin_hlg_to_rec709(lut) or is_direct_rec709_proxy(lut)


def _load_lut_rules(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return []
    if isinstance(payload, dict):
        payload = payload.get("rules", [])
    return [item for item in payload if isinstance(item, dict)]


def _lut_rule_matches(rule: dict[str, Any], haystack: str) -> bool:
    normalized = _normalize_lut_text(haystack)
    compact = normalized.replace(" ", "")
    groups = rule.get("all")
    if isinstance(groups, list) and groups:
        return all(_lut_alias_group_matches(group, normalized, compact) for group in groups)
    tokens = [str(token) for token in rule.get("match", []) if token]
    return bool(tokens) and all(_lut_alias_group_matches(token, normalized, compact) for token in tokens)


def _manual_lut_match(file_name: str, lut_dir: Path, rule_name: str | None = None) -> LutMatch:
    normalized = file_name.replace("\\", "/").lstrip("/")
    if not normalized or ".." in Path(normalized).parts:
        return LutMatch("unmatched")
    candidate = (lut_dir / normalized).resolve()
    try:
        candidate.relative_to(lut_dir.resolve())
    except ValueError:
        return LutMatch("unmatched")
    if candidate.exists() and candidate.suffix.lower() == ".cube":
        return LutMatch("matched", candidate, rule_name or candidate.stem)
    return LutMatch("unmatched")


def _metadata_is_bt2020_hlg(metadata: dict[str, str]) -> bool:
    haystack = _normalize_lut_text(" ".join(str(value) for value in metadata.values() if value))
    compact = haystack.replace(" ", "").replace("-", "").replace("_", "").replace(".", "")
    has_hlg = any(token in haystack or token in compact for token in ("arib std b67", "aribstdb67", "hlg", "hybrid log gamma"))
    has_bt2020 = any(token in haystack or token in compact for token in ("bt2020", "bt 2020", "rec2020", "rec 2020"))
    return has_hlg and has_bt2020


def _metadata_is_direct_rec709(metadata: dict[str, str]) -> bool:
    haystack = _normalize_lut_text(" ".join(str(value) for value in metadata.values() if value))
    compact = haystack.replace(" ", "").replace("-", "").replace("_", "").replace(".", "")
    log_tokens = (
        "slog",
        "s log",
        "s gamut",
        "sgamut",
        "dlog",
        "d log",
        "d gamut",
        "dgamut",
        "c log",
        "clog",
        "v log",
        "vlog",
        "hlg",
        "hybrid log gamma",
        "arib std b67",
        "aribstdb67",
        "bt2020",
        "rec2020",
    )
    if any(token in haystack or token in compact for token in log_tokens):
        return False
    transfer = _normalize_lut_text(str(metadata.get("transfer_characteristics") or metadata.get("color_transfer") or ""))
    primaries = _normalize_lut_text(str(metadata.get("color_primaries") or ""))
    matrix = _normalize_lut_text(str(metadata.get("matrix_coefficients") or metadata.get("color_space") or ""))
    if any("bt709" in value or "rec709" in value for value in (transfer, primaries, matrix)):
        return True
    codec = str(metadata.get("codec") or "").strip().lower()
    pix_fmt = str(metadata.get("pix_fmt") or "").strip().lower()
    profile = str(metadata.get("profile") or "").strip().lower()
    bit_depth = str(metadata.get("bit_depth") or metadata.get("bits_per_raw_sample") or "").strip()
    looks_8bit = bit_depth in ("", "8") and "10" not in profile
    looks_standard_420 = pix_fmt in {"yuv420p", "yuvj420p", "nv12"} or (not pix_fmt and codec in {"h264", "avc1"})
    return codec in {"h264", "avc1", "mpeg4"} and looks_8bit and looks_standard_420


def _lut_rule_score(rule: dict[str, Any], haystack: str) -> float:
    normalized = _normalize_lut_text(haystack)
    compact = normalized.replace(" ", "")
    groups = rule.get("all")
    if isinstance(groups, list) and groups:
        scores = [_lut_alias_group_score(group, normalized, compact) for group in groups]
        strong = sum(1 for score in scores if score >= 0.94)
        if strong >= 2:
            return sum(scores) / len(scores)
        return 0.0
    tokens = rule.get("match", [])
    if isinstance(tokens, list) and tokens:
        scores = [_lut_alias_group_score(token, normalized, compact) for token in tokens]
        return sum(scores) / len(scores)
    return 0.0


def _lut_alias_group_matches(group: Any, normalized: str, compact: str) -> bool:
    aliases = group if isinstance(group, list) else [group]
    for alias in aliases:
        token = _normalize_lut_text(str(alias))
        if not token:
            continue
        if token in normalized or token.replace(" ", "") in compact:
            return True
    return False


def _lut_alias_group_score(group: Any, normalized: str, compact: str) -> float:
    aliases = group if isinstance(group, list) else [group]
    best = 0.0
    words = normalized.split()
    for alias in aliases:
        token = _normalize_lut_text(str(alias))
        if not token:
            continue
        compact_token = token.replace(" ", "")
        if token in normalized or compact_token in compact:
            best = max(best, 1.0)
            continue
        if len(token) >= 5:
            best = max(best, SequenceMatcher(None, token, normalized).ratio())
        token_words = token.split()
        if len(token_words) > 1 and all(word in words for word in token_words):
            best = max(best, 0.96)
    return best


def _normalize_lut_text(value: str) -> str:
    text = value.lower()
    text = text.replace("rec.709", "rec709").replace("bt.709", "bt709")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


