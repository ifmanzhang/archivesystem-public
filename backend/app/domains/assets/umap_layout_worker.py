from __future__ import annotations

import json
from pathlib import Path
import sys
import traceback
from typing import Any

import numpy as np


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: umap_layout_worker <distance.npy> <layout.json>", file=sys.stderr)
        return 2
    input_path = Path(args[0])
    output_path = Path(args[1])
    try:
        distance = np.load(input_path).astype(np.float32)
        if distance.ndim != 2 or distance.shape[0] != distance.shape[1]:
            raise ValueError(f"distance matrix must be square, got {distance.shape}")
        import numba
        import sklearn
        import umap

        reducer = umap.UMAP(
            n_components=3,
            metric="precomputed",
            n_neighbors=min(15, max(1, distance.shape[0] - 1)),
            min_dist=0.08,
            random_state=42,
        )
        coordinates = reducer.fit_transform(distance)
        _write_json(
            output_path,
            {
                "coordinates": coordinates.astype(float).tolist(),
                "diagnostics": {
                    "umap_version": getattr(umap, "__version__", None),
                    "numba_version": getattr(numba, "__version__", None),
                    "sklearn_version": getattr(sklearn, "__version__", None),
                },
            },
        )
        return 0
    except Exception as exc:
        _write_json(
            output_path,
            {
                "error": str(exc),
                "traceback": traceback.format_exc(),
            },
        )
        print(traceback.format_exc(), file=sys.stderr)
        return 2


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
