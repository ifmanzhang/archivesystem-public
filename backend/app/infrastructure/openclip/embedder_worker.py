from __future__ import annotations

import multiprocessing as mp
from pathlib import Path
import threading
from typing import Any

from .embedder_openclip import OpenClipLocalEmbedder


class OpenClipWorkerEmbedder:
    """Run OpenCLIP in a child process so GPU memory is released when the job ends."""

    def __init__(self, **kwargs):
        self.model_id = kwargs["model_id"]
        self.dim = kwargs["dim"]
        self.device_name = kwargs.get("device", "auto")
        self.batch_size = kwargs.get("batch_size")
        self._kwargs = {**kwargs, "cache_dir": str(kwargs["cache_dir"])}
        self._process: mp.Process | None = None
        self._conn = None
        self._runtime_lock = threading.RLock()

    def embed_file(self, path: Path, content_signature: str) -> list[float]:
        return self.embed_files_batch([(path, content_signature)])[0][1]

    def embed_files_batch(self, items: list[tuple[Path, str]]) -> list[tuple[Path, list[float]]]:
        result = self._request({"op": "embed_files_batch", "items": [(str(path), signature) for path, signature in items]})
        return [(Path(path), vector) for path, vector in result]

    def embed_text(self, text: str) -> list[float]:
        return self._request({"op": "embed_text", "text": text})

    def preload(self) -> None:
        self._request({"op": "preload"})

    def release(self) -> None:
        with self._runtime_lock:
            conn = self._conn
            process = self._process
            self._conn = None
            self._process = None
            if conn is not None:
                try:
                    conn.send({"op": "shutdown"})
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass
            if process is not None:
                process.join(timeout=8)
                if process.is_alive():
                    process.terminate()
                    process.join(timeout=4)

    def release_gpu(self) -> None:
        with self._runtime_lock:
            if self._process is None or not self._process.is_alive() or self._conn is None:
                return
            try:
                self._conn.send({"op": "release_gpu"})
                self._conn.recv()
            except Exception:
                pass

    def _request(self, message: dict[str, Any]):
        with self._runtime_lock:
            self._ensure_process()
            self._conn.send(message)
            response = self._conn.recv()
            if response.get("ok"):
                return response.get("result")
            raise RuntimeError(response.get("error") or "OpenCLIP worker failed")

    def _ensure_process(self) -> None:
        if self._process is not None and self._process.is_alive() and self._conn is not None:
            return
        parent, child = mp.Pipe()
        process = mp.get_context("spawn").Process(target=_openclip_worker_main, args=(child, self._kwargs), daemon=True)
        process.start()
        child.close()
        self._conn = parent
        self._process = process


def _openclip_worker_main(conn, kwargs: dict[str, Any]) -> None:
    kwargs = {**kwargs, "cache_dir": Path(kwargs["cache_dir"])}
    embedder = OpenClipLocalEmbedder(**kwargs)
    try:
        while True:
            message = conn.recv()
            op = message.get("op")
            if op == "shutdown":
                break
            try:
                if op == "embed_files_batch":
                    items = [(Path(path), signature) for path, signature in message.get("items", [])]
                    result = [(str(path), vector) for path, vector in embedder.embed_files_batch(items)]
                elif op == "embed_text":
                    result = embedder.embed_text(str(message.get("text", "")))
                elif op == "preload":
                    embedder.preload()
                    result = True
                elif op == "release_gpu":
                    embedder.release_gpu()
                    result = True
                else:
                    raise RuntimeError(f"Unsupported OpenCLIP worker op: {op}")
                conn.send({"ok": True, "result": result})
            except Exception as exc:
                conn.send({"ok": False, "error": str(exc)})
    finally:
        embedder.release()
        try:
            conn.close()
        except Exception:
            pass


