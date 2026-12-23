use rusqlite::Connection;
use std::path::{Path, PathBuf};

use super::luts::{match_lut_for_values, match_manual_lut};

#[derive(Debug)]
pub(super) struct ResolvedVideo {
    pub(super) source_path: PathBuf,
    pub(super) lut_path: Option<PathBuf>,
    pub(super) lut_name: Option<String>,
}

pub(super) fn resolve_video_asset(root: &Path, asset_id: &str) -> Result<ResolvedVideo, String> {
    let db_path = root.join("archive_data").join("archive.db");
    let conn = Connection::open(&db_path).map_err(|err| format!("无法打开素材库数据库: {err}"))?;
    let (relative_path, media_type, file_status, root_path, root_status, camera_make, camera_model): (
        String,
        String,
        String,
        String,
        String,
        Option<String>,
        Option<String>,
    ) = conn
        .query_row(
            r#"
            SELECT a.relative_path, a.media_type, COALESCE(a.file_status, 'online'),
                   r.root_path, r.status, a.camera_make, a.camera_model
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            WHERE a.asset_id=?
            "#,
            [asset_id],
            |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?, row.get(3)?, row.get(4)?, row.get(5)?, row.get(6)?)),
        )
        .map_err(|_| "未找到视频素材".to_string())?;
    if media_type != "video" {
        return Err("该 asset_id 不是视频素材".to_string());
    }
    if file_status != "online" || root_status != "active" {
        return Err("视频素材当前不在线".to_string());
    }
    let root_path = PathBuf::from(root_path)
        .canonicalize()
        .map_err(|err| format!("无法解析素材根目录: {err}"))?;
    let source_path = root_path
        .join(&relative_path)
        .canonicalize()
        .map_err(|err| format!("无法解析视频文件: {err}"))?;
    if source_path != root_path && !source_path.starts_with(&root_path) {
        return Err("视频路径越过素材根目录，已拒绝播放".to_string());
    }
    if !source_path.is_file() {
        return Err("视频文件不存在".to_string());
    }
    let mut lut_values = vec![relative_path];
    if let Some(value) = camera_make {
        lut_values.push(value);
    }
    if let Some(value) = camera_model {
        lut_values.push(value);
    }
    if let Ok(mut statement) =
        conn.prepare("SELECT value FROM asset_metadata WHERE asset_id=? ORDER BY key")
    {
        if let Ok(rows) = statement.query_map([asset_id], |row| row.get::<_, String>(0)) {
            for value in rows.flatten() {
                lut_values.push(value);
            }
        }
    }
    let manual_lut = conn
        .query_row(
            "SELECT value FROM asset_metadata WHERE asset_id=? AND key='manual_lut_file'",
            [asset_id],
            |row| row.get::<_, String>(0),
        )
        .ok();
    let manual_name = conn
        .query_row(
            "SELECT value FROM asset_metadata WHERE asset_id=? AND key='manual_lut_rule'",
            [asset_id],
            |row| row.get::<_, String>(0),
        )
        .ok();
    let (lut_path, lut_name) = if let Some(file_name) = manual_lut {
        match_manual_lut(root, &file_name, manual_name.as_deref())
    } else {
        match_lut_for_values(root, &lut_values)
    };
    Ok(ResolvedVideo {
        source_path,
        lut_path,
        lut_name,
    })
}
