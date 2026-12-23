from __future__ import annotations

import hashlib
import math
from pathlib import Path


class DeterministicLocalEmbedder:
    """本地确定性占位模型，只用于测试和无模型环境。"""

    def __init__(self, model_id: str, dim: int):
        self.model_id = model_id
        self.dim = dim

    def embed_file(self, path: Path, content_signature: str) -> list[float]:
        seed = f"file:{self.model_id}:{path.suffix.lower()}:{content_signature}".encode("utf-8")
        return self._vector_from_seed(seed)

    def embed_files_batch(self, items: list[tuple[Path, str]]) -> list[tuple[Path, list[float]]]:
        return [(path, self.embed_file(path, signature)) for path, signature in items]

    def embed_text(self, text: str) -> list[float]:
        seed = f"text:{self.model_id}:{text.strip().lower()}".encode("utf-8")
        return self._vector_from_seed(seed)

    def preload(self) -> None:
        return None

    def release(self) -> None:
        return None

    def _vector_from_seed(self, seed: bytes) -> list[float]:
        values: list[float] = []
        counter = 0
        while len(values) < self.dim:
            digest = hashlib.blake2b(seed + counter.to_bytes(4, "big"), digest_size=32).digest()
            for byte in digest:
                values.append((byte / 127.5) - 1.0)
                if len(values) == self.dim:
                    break
            counter += 1
        norm = math.sqrt(sum(value * value for value in values)) or 1.0
        return [value / norm for value in values]
