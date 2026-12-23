from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil


@dataclass(frozen=True)
class Settings:
    app_data: Path
    qdrant_url: str
    qdrant_collection: str
    embedding_dim: int
    model_id: str
    bind_host: str
    bind_port: int
    frontend_dist: Path
    embedding_backend: str = "deterministic"
    openclip_model_name: str = "ViT-bigG-14"
    openclip_pretrained: str = "laion2b_s39b_b160k"
    openclip_cache_dir: Path | None = None
    openclip_device: str = "auto"
    openclip_offline: bool = True
    openclip_auto_download: bool = True
    openclip_batch_size: int | None = None
    openclip_preprocess_workers: int = 4
    openclip_use_autocast: bool = True
    openclip_worker_process: bool = True
    openclip_text_gpu_ttl_seconds: float = 30.0
    openclip_preload_on_startup: bool = True
    dinov2_enabled: bool = False
    dinov2_model_name: str = "facebook/dinov2-base"
    dinov2_model_id: str = "dinov2_vitb14_facebook_dinov2_base"
    dinov2_qdrant_collection: str = "image_dinov2_vitb14_v1"
    dinov2_embedding_dim: int = 768
    dinov2_cache_dir: Path | None = None
    dinov2_device: str = "auto"
    dinov2_offline: bool = True
    dinov2_auto_download: bool = True
    dinov2_batch_size: int | None = None
    dinov2_use_autocast: bool = True
    thumbnail_workers: int = 4
    thumbnail_item_timeout_seconds: float = 45.0
    metadata_workers: int = 1
    raw_full_decode_fallback: bool = True
    preview_backend: str = "libraw"
    search_score_threshold: float | None = 0.22
    exiftool_path: Path | None = None
    copy_verify_enable_blake3: bool = True
    ffmpeg_path: Path | None = None
    ffprobe_path: Path | None = None
    video_cpu_fallback: bool = False
    video_lut_dir: Path | None = None
    video_proxy_height: int = 720
    shot_detector: str = "openclip_kts"
    video_interest_sample_interval_seconds: float = 1.0
    video_interest_min_segment_seconds: float = 30.0
    video_interest_target_segment_seconds: float = 60.0
    video_interest_max_segment_seconds: float = 90.0
    video_interest_keyframes_per_segment: int = 1
    transnetv2_model_dir: Path | None = None
    transnetv2_cut_threshold: float = 0.5
    transnetv2_gradual_threshold: float = 0.5
    transnetv2_min_shot_frames: int = 12
    transnetv2_merge_gap_frames: int = 6
    sevenzip_path: Path | None = None

    @property
    def db_path(self) -> Path:
        return self.app_data / "archive.db"

    @property
    def derived_dir(self) -> Path:
        return self.app_data / "derived"

    @property
    def reports_dir(self) -> Path:
        return self.app_data / "reports"

    @property
    def logs_dir(self) -> Path:
        return self.app_data / "logs"

    @property
    def temp_dir(self) -> Path:
        return self.app_data / "temp"

    @property
    def exports_dir(self) -> Path:
        return self.app_data / "exports"

def load_settings() -> Settings:
    repo_root = Path(__file__).resolve().parents[2]
    openclip_cache_dir = Path(
        os.getenv("ARCHIVE_OPENCLIP_CACHE_DIR", str(repo_root / "models" / "openclip"))
    ).resolve()
    exiftool_path = _resolve_tool_path(
        os.getenv("ARCHIVE_EXIFTOOL_PATH"),
        repo_root / "tools" / "exiftool" / "exiftool.exe",
        "exiftool",
        [Path(r"C:\exiftool\exiftool.exe")],
    )
    raw_batch_size = os.getenv("ARCHIVE_OPENCLIP_BATCH_SIZE")
    raw_dinov2_batch_size = os.getenv("ARCHIVE_DINOV2_BATCH_SIZE")
    raw_preprocess_workers = os.getenv("ARCHIVE_OPENCLIP_PREPROCESS_WORKERS")
    raw_thumbnail_workers = os.getenv("ARCHIVE_THUMBNAIL_WORKERS")
    raw_thumbnail_item_timeout = os.getenv("ARCHIVE_THUMBNAIL_ITEM_TIMEOUT_SECONDS")
    raw_metadata_workers = os.getenv("ARCHIVE_METADATA_WORKERS")
    raw_score_threshold = os.getenv("ARCHIVE_SEARCH_SCORE_THRESHOLD")
    ffmpeg_path = Path(os.getenv("ARCHIVE_FFMPEG_PATH", "ffmpeg"))
    ffprobe_path = Path(os.getenv("ARCHIVE_FFPROBE_PATH", "ffprobe"))
    video_lut_dir = Path(os.getenv("ARCHIVE_VIDEO_LUT_DIR", str(repo_root / "archive_data" / "video_luts"))).resolve()
    transnetv2_model_dir = Path(
        os.getenv("ARCHIVE_TRANSNETV2_MODEL_DIR", str(repo_root / "models" / "transnetv2"))
    ).resolve()
    dinov2_cache_dir = Path(os.getenv("ARCHIVE_DINOV2_CACHE_DIR", str(repo_root / "models" / "dinov2"))).resolve()
    raw_sevenzip_path = os.getenv("ARCHIVE_7ZIP_PATH")
    return Settings(
        app_data=Path(os.getenv("ARCHIVE_APP_DATA", str(repo_root / "archive_data"))).resolve(),
        qdrant_url=os.getenv("ARCHIVE_QDRANT_URL", "http://127.0.0.1:6333").rstrip("/"),
        qdrant_collection=os.getenv(
            "ARCHIVE_QDRANT_COLLECTION",
            "image_openclip_vit_bigG_14_laion2b_s39b_b160k_v1",
        ),
        embedding_dim=int(os.getenv("ARCHIVE_EMBEDDING_DIM", "1280")),
        model_id=os.getenv("ARCHIVE_MODEL_ID", "openclip_ViT-bigG-14_laion2b_s39b_b160k"),
        bind_host=os.getenv("ARCHIVE_BIND_HOST", "127.0.0.1"),
        bind_port=int(os.getenv("ARCHIVE_BIND_PORT", "8000")),
        frontend_dist=Path(os.getenv("ARCHIVE_FRONTEND_DIST", str(repo_root / "frontend" / "dist"))).resolve(),
        embedding_backend=os.getenv("ARCHIVE_EMBEDDING_BACKEND", "openclip").strip().lower(),
        openclip_model_name=os.getenv("ARCHIVE_OPENCLIP_MODEL_NAME", "ViT-bigG-14"),
        openclip_pretrained=os.getenv("ARCHIVE_OPENCLIP_PRETRAINED", "laion2b_s39b_b160k"),
        openclip_cache_dir=openclip_cache_dir,
        openclip_device=os.getenv("ARCHIVE_OPENCLIP_DEVICE", "auto").strip().lower(),
        openclip_offline=os.getenv("ARCHIVE_OPENCLIP_OFFLINE", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        openclip_auto_download=os.getenv("ARCHIVE_OPENCLIP_AUTO_DOWNLOAD", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        openclip_batch_size=int(raw_batch_size) if raw_batch_size else None,
        openclip_preprocess_workers=int(raw_preprocess_workers) if raw_preprocess_workers else 4,
        openclip_use_autocast=os.getenv("ARCHIVE_OPENCLIP_AUTOCAST", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        openclip_worker_process=os.getenv("ARCHIVE_OPENCLIP_WORKER_PROCESS", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        openclip_text_gpu_ttl_seconds=float(os.getenv("ARCHIVE_OPENCLIP_TEXT_GPU_TTL_SECONDS", "30")),
        openclip_preload_on_startup=os.getenv("ARCHIVE_OPENCLIP_PRELOAD_ON_STARTUP", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        dinov2_enabled=os.getenv("ARCHIVE_DINOV2_ENABLED", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        dinov2_model_name=os.getenv("ARCHIVE_DINOV2_MODEL_NAME", "facebook/dinov2-base"),
        dinov2_model_id=os.getenv("ARCHIVE_DINOV2_MODEL_ID", "dinov2_vitb14_facebook_dinov2_base"),
        dinov2_qdrant_collection=os.getenv("ARCHIVE_DINOV2_QDRANT_COLLECTION", "image_dinov2_vitb14_v1"),
        dinov2_embedding_dim=int(os.getenv("ARCHIVE_DINOV2_EMBEDDING_DIM", "768")),
        dinov2_cache_dir=dinov2_cache_dir,
        dinov2_device=os.getenv("ARCHIVE_DINOV2_DEVICE", "auto").strip().lower(),
        dinov2_offline=os.getenv("ARCHIVE_DINOV2_OFFLINE", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        dinov2_auto_download=os.getenv("ARCHIVE_DINOV2_AUTO_DOWNLOAD", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        dinov2_batch_size=int(raw_dinov2_batch_size) if raw_dinov2_batch_size else None,
        dinov2_use_autocast=os.getenv("ARCHIVE_DINOV2_AUTOCAST", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        thumbnail_workers=int(raw_thumbnail_workers) if raw_thumbnail_workers else _default_thumbnail_workers(),
        thumbnail_item_timeout_seconds=float(raw_thumbnail_item_timeout) if raw_thumbnail_item_timeout else 45.0,
        metadata_workers=max(1, int(raw_metadata_workers)) if raw_metadata_workers else 1,
        raw_full_decode_fallback=os.getenv("ARCHIVE_RAW_FULL_DECODE_FALLBACK", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        preview_backend=os.getenv("ARCHIVE_PREVIEW_BACKEND", "libraw").strip().lower(),
        search_score_threshold=float(raw_score_threshold) if raw_score_threshold else 0.22,
        exiftool_path=exiftool_path,
        copy_verify_enable_blake3=os.getenv("ARCHIVE_COPY_VERIFY_ENABLE_BLAKE3", "1").strip().lower()
        in {"1", "true", "yes", "on"},
        ffmpeg_path=ffmpeg_path,
        ffprobe_path=ffprobe_path,
        video_cpu_fallback=os.getenv("ARCHIVE_VIDEO_CPU_FALLBACK", "0").strip().lower()
        in {"1", "true", "yes", "on"},
        video_lut_dir=video_lut_dir,
        video_proxy_height=int(os.getenv("ARCHIVE_VIDEO_PROXY_HEIGHT", "720")),
        shot_detector=os.getenv("ARCHIVE_SHOT_DETECTOR", "openclip_kts").strip().lower(),
        video_interest_sample_interval_seconds=float(os.getenv("ARCHIVE_VIDEO_INTEREST_SAMPLE_INTERVAL_SECONDS", "1")),
        video_interest_min_segment_seconds=float(os.getenv("ARCHIVE_VIDEO_INTEREST_MIN_SEGMENT_SECONDS", "30")),
        video_interest_target_segment_seconds=float(os.getenv("ARCHIVE_VIDEO_INTEREST_TARGET_SEGMENT_SECONDS", "60")),
        video_interest_max_segment_seconds=float(os.getenv("ARCHIVE_VIDEO_INTEREST_MAX_SEGMENT_SECONDS", "90")),
        video_interest_keyframes_per_segment=int(os.getenv("ARCHIVE_VIDEO_INTEREST_KEYFRAMES_PER_SEGMENT", "1")),
        transnetv2_model_dir=transnetv2_model_dir,
        transnetv2_cut_threshold=float(os.getenv("ARCHIVE_TRANSNETV2_CUT_THRESHOLD", "0.5")),
        transnetv2_gradual_threshold=float(os.getenv("ARCHIVE_TRANSNETV2_GRADUAL_THRESHOLD", "0.5")),
        transnetv2_min_shot_frames=int(os.getenv("ARCHIVE_TRANSNETV2_MIN_SHOT_FRAMES", "12")),
        transnetv2_merge_gap_frames=int(os.getenv("ARCHIVE_TRANSNETV2_MERGE_GAP_FRAMES", "6")),
        sevenzip_path=Path(raw_sevenzip_path).resolve() if raw_sevenzip_path else None,
    )


def _resolve_tool_path(env_value: str | None, default_path: Path, command_name: str, fallbacks: list[Path]) -> Path:
    if env_value:
        return Path(env_value).resolve()
    if default_path.exists():
        return default_path.resolve()
    discovered = shutil.which(command_name)
    if discovered:
        return Path(discovered).resolve()
    for fallback in fallbacks:
        if fallback.exists():
            return fallback.resolve()
    return default_path.resolve()


def _default_thumbnail_workers() -> int:
    cpu_count = os.cpu_count() or 4
    return max(4, min(12, cpu_count // 2))
