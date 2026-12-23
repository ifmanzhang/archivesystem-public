from __future__ import annotations

import os
from pathlib import Path
import subprocess

import numpy as np


def _umap_worker_env(repo_root: Path) -> dict[str, str]:
    env = dict(os.environ)
    existing_pythonpath = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(repo_root) if not existing_pythonpath else f"{repo_root}{os.pathsep}{existing_pythonpath}"
    env.setdefault("OMP_NUM_THREADS", "1")
    env.setdefault("MKL_NUM_THREADS", "1")
    env.setdefault("OPENBLAS_NUM_THREADS", "1")
    env.setdefault("NUMBA_NUM_THREADS", "1")
    env.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    return env


def _env_flag_enabled(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _format_umap_process_failure(completed: subprocess.CompletedProcess[str]) -> str:
    return_code = int(completed.returncode)
    reason = f"UMAP 子进程退出码 {_format_exit_code(return_code)}"
    stderr = _trim_process_text(completed.stderr)
    stdout = _trim_process_text(completed.stdout)
    if stderr:
        reason = f"{reason}; stderr={stderr}"
    if stdout:
        reason = f"{reason}; stdout={stdout}"
    return reason


def _format_exit_code(return_code: int) -> str:
    return f"{return_code} (0x{return_code & 0xFFFFFFFF:08x})"


def _trim_process_text(value: str | bytes | None, *, limit: int = 800) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    text = " ".join(str(value).split())
    return text[-limit:] if len(text) > limit else text


def _classical_mds_coordinates(distance: np.ndarray) -> np.ndarray:
    size = distance.shape[0]
    if size <= 0:
        return np.zeros((0, 3), dtype=np.float32)
    squared = distance.astype(np.float64) ** 2
    centering = np.eye(size) - np.ones((size, size)) / max(size, 1)
    gram = -0.5 * centering @ squared @ centering
    values, vectors = np.linalg.eigh(gram)
    order = np.argsort(values)[::-1][:3]
    selected_values = np.maximum(values[order], 0.0)
    selected_vectors = vectors[:, order]
    coordinates = selected_vectors * np.sqrt(selected_values)
    if coordinates.shape[1] < 3:
        coordinates = np.pad(coordinates, ((0, 0), (0, 3 - coordinates.shape[1])))
    return coordinates.astype(np.float32)


def _normalize_coordinates(coordinates: np.ndarray) -> list[tuple[float, float, float]]:
    if coordinates.size == 0:
        return []
    output = coordinates.astype(np.float32)
    if output.ndim != 2:
        raise ValueError(f"coordinates must be a matrix, got {output.shape}")
    if output.shape[1] < 3:
        output = np.pad(output, ((0, 0), (0, 3 - output.shape[1])))
    elif output.shape[1] > 3:
        output = output[:, :3]
    mins = np.min(output, axis=0)
    maxs = np.max(output, axis=0)
    spans = maxs - mins
    collapsed_axes = spans <= 1e-6
    output = (output - mins) / np.maximum(spans, 1e-6)
    output[:, collapsed_axes] = 0.5
    return [(float(row[0]), float(row[1]), float(row[2])) for row in output]
