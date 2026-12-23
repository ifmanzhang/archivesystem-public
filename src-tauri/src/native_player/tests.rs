use super::{asset_resolver::resolve_video_asset, diagnostics::parse_video_params};
use rusqlite::Connection;
use serde_json::json;
use std::{
    fs,
    path::{Path, PathBuf},
    time::{SystemTime, UNIX_EPOCH},
};

#[test]
fn parses_video_params_for_diagnostics() {
    let value = json!({
        "w": 3840,
        "h": 2160,
        "component-depth": 10,
        "pixelformat": "yuv420p10le"
    });
    let (resolution, bit_depth, chroma) = parse_video_params(Some(&value));
    assert_eq!(resolution.as_deref(), Some("3840x2160"));
    assert_eq!(bit_depth.as_deref(), Some("10-bit"));
    assert_eq!(chroma.as_deref(), Some("yuv420p10le"));
}

#[test]
fn resolves_video_asset_without_exposing_paths() {
    let temp = test_dir("native-player-resolve");
    let root = temp.join("library");
    fs::create_dir_all(&root).unwrap();
    fs::write(root.join("clip.mp4"), b"video").unwrap();
    seed_db(
        &temp,
        &root,
        "asset-video",
        "clip.mp4",
        "video",
        "online",
        "active",
    );
    let resolved = resolve_video_asset(&temp, "asset-video").unwrap();
    assert!(resolved.source_path.ends_with("clip.mp4"));
    let _ = fs::remove_dir_all(temp);
}

#[test]
fn rejects_non_video_and_escaped_paths() {
    let temp = test_dir("native-player-reject");
    let root = temp.join("library");
    let outside = temp.join("outside.mp4");
    fs::create_dir_all(&root).unwrap();
    fs::write(root.join("image.jpg"), b"image").unwrap();
    fs::write(&outside, b"video").unwrap();
    seed_db(
        &temp,
        &root,
        "asset-image",
        "image.jpg",
        "image",
        "online",
        "active",
    );
    insert_asset(
        &temp,
        &root,
        "asset-escape",
        "../outside.mp4",
        "video",
        "online",
        "active",
    );
    assert!(resolve_video_asset(&temp, "asset-image").is_err());
    assert!(resolve_video_asset(&temp, "asset-escape").is_err());
    let _ = fs::remove_dir_all(temp);
}

fn test_dir(name: &str) -> PathBuf {
    let unique = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    std::env::temp_dir().join(format!("archivesystem-{name}-{unique}"))
}

fn seed_db(
    base: &Path,
    root: &Path,
    asset_id: &str,
    relative_path: &str,
    media_type: &str,
    file_status: &str,
    root_status: &str,
) {
    fs::create_dir_all(base.join("archive_data")).unwrap();
    let conn = Connection::open(base.join("archive_data").join("archive.db")).unwrap();
    conn.execute_batch(
        r#"
        CREATE TABLE library_roots(root_id TEXT PRIMARY KEY, root_path TEXT NOT NULL, status TEXT NOT NULL);
        CREATE TABLE assets(
          asset_id TEXT PRIMARY KEY,
          root_id TEXT NOT NULL,
          relative_path TEXT NOT NULL,
          media_type TEXT NOT NULL,
          file_status TEXT NOT NULL,
          camera_make TEXT,
          camera_model TEXT
        );
        CREATE TABLE asset_metadata(asset_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT, PRIMARY KEY(asset_id, key));
        "#,
    )
    .unwrap();
    insert_asset(
        base,
        root,
        asset_id,
        relative_path,
        media_type,
        file_status,
        root_status,
    );
}

fn insert_asset(
    base: &Path,
    root: &Path,
    asset_id: &str,
    relative_path: &str,
    media_type: &str,
    file_status: &str,
    root_status: &str,
) {
    fs::create_dir_all(base.join("archive_data")).unwrap();
    let conn = Connection::open(base.join("archive_data").join("archive.db")).unwrap();
    conn.execute(
        "INSERT OR IGNORE INTO library_roots(root_id, root_path, status) VALUES ('root', ?, ?)",
        (root.to_string_lossy().to_string(), root_status),
    )
    .unwrap();
    conn.execute(
        "INSERT INTO assets(asset_id, root_id, relative_path, media_type, file_status) VALUES (?, 'root', ?, ?, ?)",
        (asset_id, relative_path, media_type, file_status),
    )
    .unwrap();
}
