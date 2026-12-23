use std::{path::Path, process::Command};

use crate::desktop_config::{BACKEND_PORT, QDRANT_PORT};
use crate::desktop_paths::heartbeat_path;

pub(crate) fn archive_env(command: &mut Command, root: &Path) {
    let app_data = root.join("archive_data");
    command
        .env("PYTHONUTF8", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .env("PYTHONPATH", root)
        .env("ARCHIVE_APP_DATA", &app_data)
        .env(
            "ARCHIVE_QDRANT_URL",
            format!("http://127.0.0.1:{QDRANT_PORT}"),
        )
        .env("ARCHIVE_BIND_HOST", "127.0.0.1")
        .env("ARCHIVE_BIND_PORT", BACKEND_PORT.to_string())
        .env("ARCHIVE_BACKEND_MANAGED_BY_DESKTOP", "1")
        .env("ARCHIVE_DESKTOP_PID", std::process::id().to_string())
        .env("ARCHIVE_DESKTOP_HEARTBEAT_FILE", heartbeat_path(root))
        .env("ARCHIVE_DESKTOP_WATCHDOG_TIMEOUT_SECONDS", "120")
        .env("ARCHIVE_FRONTEND_DIST", root.join("frontend").join("dist"))
        .env("ARCHIVE_EMBEDDING_BACKEND", "openclip")
        .env(
            "ARCHIVE_MODEL_ID",
            "openclip_ViT-bigG-14_laion2b_s39b_b160k",
        )
        .env("ARCHIVE_EMBEDDING_DIM", "1280")
        .env(
            "ARCHIVE_QDRANT_COLLECTION",
            "image_openclip_vit_bigG_14_laion2b_s39b_b160k_v1",
        )
        .env("ARCHIVE_OPENCLIP_MODEL_NAME", "ViT-bigG-14")
        .env("ARCHIVE_OPENCLIP_PRETRAINED", "laion2b_s39b_b160k")
        .env(
            "ARCHIVE_OPENCLIP_CACHE_DIR",
            root.join("models").join("openclip"),
        )
        .env("ARCHIVE_OPENCLIP_OFFLINE", "1")
        .env("ARCHIVE_OPENCLIP_AUTO_DOWNLOAD", "1")
        .env("ARCHIVE_OPENCLIP_BATCH_SIZE", "16")
        .env("ARCHIVE_OPENCLIP_PREPROCESS_WORKERS", "4")
        .env("ARCHIVE_OPENCLIP_AUTOCAST", "1")
        .env("ARCHIVE_THUMBNAIL_WORKERS", "4")
        .env("ARCHIVE_RAW_FULL_DECODE_FALLBACK", "1")
        .env("ARCHIVE_PREVIEW_BACKEND", "libraw")
        .env("ARCHIVE_COPY_VERIFY_ENABLE_BLAKE3", "1")
        .env("ARCHIVE_SHOT_DETECTOR", "transnetv2")
        .env(
            "ARCHIVE_TRANSNETV2_MODEL_DIR",
            root.join("models").join("transnetv2"),
        )
        .env("ARCHIVE_TRANSNETV2_CUT_THRESHOLD", "0.5")
        .env("ARCHIVE_TRANSNETV2_GRADUAL_THRESHOLD", "0.5")
        .env("ARCHIVE_TRANSNETV2_MIN_SHOT_FRAMES", "12")
        .env("ARCHIVE_TRANSNETV2_MERGE_GAP_FRAMES", "6")
        .env("KMP_DUPLICATE_LIB_OK", "TRUE")
        .env("OMP_NUM_THREADS", "1");
    let bundled_exiftool = root.join("tools").join("exiftool").join("exiftool.exe");
    if bundled_exiftool.exists() {
        command.env("ARCHIVE_EXIFTOOL_PATH", bundled_exiftool);
    } else if Path::new(r"C:\exiftool\exiftool.exe").exists() {
        command.env("ARCHIVE_EXIFTOOL_PATH", r"C:\exiftool\exiftool.exe");
    }
}
