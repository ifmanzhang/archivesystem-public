from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.app.core.config import Settings
from backend.app.maintenance.diagnostics_files import _path_tree_details


MODEL_PARAMETER_COUNTS = {
    ("openclip", "ViT-bigG-14"): 2_539_567_105,
    ("transnetv2", "TransNetV2"): 7_616_258,
}

def _model_cache_targets(settings: Settings) -> list[dict[str, Any]]:
    targets: list[dict[str, Any]] = []
    for kind, path in (("openclip", settings.openclip_cache_dir), ("transnetv2", settings.transnetv2_model_dir)):
        if path is None:
            continue
        resolved = path.resolve()
        _assert_model_cache_delete_allowed(settings, resolved, kind)
        targets.append({"kind": kind, "path": resolved})
    return targets


def _model_cache_plan_targets(settings: Settings) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for target in _model_cache_targets(settings):
        if target["kind"] == "openclip":
            entries.extend(_openclip_cache_plan_targets(settings, target["path"]))
        elif target["kind"] == "transnetv2":
            entries.append(_single_model_cache_plan_target("transnetv2", "TransNetV2", target["path"], parameter_count=MODEL_PARAMETER_COUNTS[("transnetv2", "TransNetV2")]))
    return entries


def _openclip_cache_plan_targets(settings: Settings, cache_dir: Path) -> list[dict[str, Any]]:
    if not cache_dir.exists():
        return [
            _single_model_cache_plan_target(
                "openclip",
                f"{settings.openclip_model_name} / {settings.openclip_pretrained}",
                cache_dir,
                model_id=settings.model_id,
                parameter_count=MODEL_PARAMETER_COUNTS.get(("openclip", settings.openclip_model_name)),
                selectable=False,
            )
        ]
    repos = sorted([path for path in cache_dir.iterdir() if path.is_dir() and path.name.startswith("models--")], key=lambda path: path.name.lower())
    if not repos:
        return [
            _single_model_cache_plan_target(
                "openclip",
                f"{settings.openclip_model_name} / {settings.openclip_pretrained}",
                cache_dir,
                model_id=settings.model_id,
                parameter_count=MODEL_PARAMETER_COUNTS.get(("openclip", settings.openclip_model_name)),
            )
        ]
    entries: list[dict[str, Any]] = []
    for repo in repos:
        model_name = _huggingface_cache_repo_label(repo.name)
        delete_paths = [repo.resolve()]
        lock_path = cache_dir / ".locks" / repo.name
        if lock_path.exists():
            delete_paths.append(lock_path.resolve())
        entries.append(
            _single_model_cache_plan_target(
                "openclip",
                model_name,
                repo.resolve(),
                model_id=settings.model_id,
                parameter_count=_openclip_parameter_count(settings, model_name),
                delete_paths=delete_paths,
                samples=_model_cache_file_samples(repo.resolve()),
            )
        )
    return entries


def _single_model_cache_plan_target(
    kind: str,
    model_name: str,
    path: Path,
    *,
    model_id: str | None = None,
    parameter_count: int | None = None,
    selectable: bool | None = None,
    delete_paths: list[Path] | None = None,
    samples: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    details = _path_tree_details(path)
    exists = path.exists()
    can_select = bool(exists and (details["files"] > 0 or path.is_dir())) if selectable is None else bool(selectable and exists)
    item_id = f"{kind}:{_safe_model_cache_item_id(model_name or path.name or str(path))}"
    actual_delete_paths = [str(item.resolve()) for item in (delete_paths or [path])]
    return {
        "item_id": item_id,
        "kind": kind,
        "label": f"{model_name} 缓存",
        "model_name": model_name,
        "model_id": model_id or model_name,
        "parameter_count": parameter_count,
        "path": str(path),
        "delete_paths": actual_delete_paths,
        "exists": exists,
        "selectable": can_select,
        "selected": can_select,
        "files": int(details["files"]),
        "links": int(details["links"]),
        "bytes": int(details["bytes"]),
        "samples": samples if samples is not None else _model_cache_file_samples(path),
    }


def _model_cache_type_totals(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: dict[str, dict[str, Any]] = {}
    for item in items:
        kind = str(item.get("kind") or "model")
        current = totals.setdefault(kind, {"type": f"model_cache:{kind}", "label": f"{kind} 模型缓存", "items": 0, "bytes": 0})
        if item.get("selectable"):
            current["items"] += 1
            current["bytes"] += int(item.get("bytes", 0) or 0)
    return [totals[key] for key in sorted(totals)]


def _model_cache_review_group(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "model_cache_entry",
        "type_label": str(item.get("label") or item.get("model_name") or "模型缓存"),
        "item_id": str(item.get("item_id") or ""),
        "kind": str(item.get("kind") or ""),
        "model_name": str(item.get("model_name") or ""),
        "model_id": str(item.get("model_id") or ""),
        "parameter_count": item.get("parameter_count"),
        "folder_path": str(item.get("path") or ""),
        "delete_paths": list(item.get("delete_paths") or []),
        "items": int(item.get("files", 0) or 0),
        "cache_files": int(item.get("files", 0) or 0),
        "cache_links": int(item.get("links", 0) or 0),
        "bytes": int(item.get("bytes", 0) or 0),
        "exists": bool(item.get("exists")),
        "selectable": bool(item.get("selectable")),
        "selected": bool(item.get("selected")),
        "sample_asset_paths": [],
        "sample_artifact_paths": list(item.get("delete_paths") or []),
        "cache_file_samples": list(item.get("samples") or []),
    }


def _openclip_parameter_count(settings: Settings, model_name: str) -> int | None:
    if settings.openclip_model_name and settings.openclip_model_name in model_name:
        return MODEL_PARAMETER_COUNTS.get(("openclip", settings.openclip_model_name))
    if "ViT-bigG-14" in model_name:
        return MODEL_PARAMETER_COUNTS.get(("openclip", "ViT-bigG-14"))
    return None


def _huggingface_cache_repo_label(name: str) -> str:
    if name.startswith("models--"):
        parts = name.removeprefix("models--").split("--", 1)
        if len(parts) == 2:
            return f"{parts[0]}/{parts[1]}"
    return name


def _safe_model_cache_item_id(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in {"-", "_", "."} else "_" for ch in value)[:160] or "model-cache"


def _model_cache_file_samples(path: Path, limit: int = 8) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    samples: list[dict[str, Any]] = []
    iterable = [path] if path.is_file() or path.is_symlink() else sorted(path.rglob("*"), key=lambda item: str(item).lower())
    for item in iterable:
        if len(samples) >= limit:
            break
        try:
            if item.is_symlink():
                samples.append({"path": str(item), "bytes": int(item.lstat().st_size), "kind": "link"})
            elif item.is_file():
                samples.append({"path": str(item), "bytes": int(item.stat().st_size), "kind": "file"})
        except OSError:
            continue
    return samples


def _assert_model_cache_delete_allowed(settings: Settings, path: Path, kind: str) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    models_root = (repo_root / "models").resolve()
    protected = [
        repo_root,
        repo_root / "backend",
        repo_root / "frontend",
        repo_root / "src-tauri",
        repo_root / "tools",
        settings.app_data,
        settings.derived_dir,
        settings.reports_dir,
        settings.logs_dir,
        settings.temp_dir,
        settings.db_path,
    ]
    if path.anchor and path == Path(path.anchor):
        raise ValueError(f"refusing to delete drive root for {kind}: {path}")
    for protected_path in protected:
        try:
            if path == protected_path.resolve():
                raise ValueError(f"refusing to delete protected path for {kind}: {path}")
        except OSError:
            continue
    try:
        path.relative_to(models_root)
        return
    except ValueError:
        pass
    marker = "transnetv2" if kind == "transnetv2" else "openclip"
    parts = {part.lower() for part in path.parts}
    if marker in parts or any(marker in part for part in parts):
        return
    raise ValueError(f"model cache path is outside allowed model cache directories: {path}")


