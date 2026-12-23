from __future__ import annotations

import json
from pathlib import Path
from time import time
from typing import Any


def image_cluster_result_path(temp_dir: Path, job_id: str) -> Path:
    return temp_dir / "image_clusters" / f"{job_id}.json"


def write_image_cluster_result(temp_dir: Path, result: dict[str, Any]) -> Path:
    path = image_cluster_result_path(temp_dir, str(result["job_id"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return path


def read_image_cluster_result(temp_dir: Path, job_id: str) -> dict[str, Any]:
    path = image_cluster_result_path(temp_dir, job_id)
    if not path.exists():
        raise FileNotFoundError("聚类临时结果已不存在，请重新分析。")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FileNotFoundError("聚类临时结果无法读取，请重新分析。") from exc
    data["stale"] = (time() - path.stat().st_mtime) > 86400
    return data
