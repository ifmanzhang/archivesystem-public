from __future__ import annotations


def release_idle_embedder_gpu(embedder) -> None:
    """Free OpenCLIP GPU memory before video stages that do not need embeddings."""

    release_gpu = getattr(embedder, "release_gpu", None)
    if not callable(release_gpu):
        return
    try:
        release_gpu()
    except Exception:
        # GPU memory release is opportunistic; proxy generation should not fail
        # just because the embedder worker is already gone or busy shutting down.
        return
