use std::{
    ffi::OsString,
    fs,
    path::{Path, PathBuf},
    process::Command,
    sync::Mutex,
};

use rusqlite::Connection;
use tauri::Manager;

use crate::desktop_paths::{repo_root, run_dir};
use crate::native_player::{NativePlayerState, NativePlayerStatus};
use crate::service_runtime::{self, ServiceState, ServiceStatus};

#[tauri::command]
pub(crate) fn start_services(
    state: tauri::State<'_, Mutex<ServiceState>>,
) -> Result<ServiceStatus, String> {
    service_runtime::start_services(state.inner())
}

#[tauri::command]
pub(crate) fn stop_services(
    state: tauri::State<'_, Mutex<ServiceState>>,
) -> Result<ServiceStatus, String> {
    service_runtime::stop_services(state.inner())
}

#[tauri::command]
pub(crate) fn service_status() -> ServiceStatus {
    service_runtime::service_status()
}

#[tauri::command]
pub(crate) fn pick_directory(initial_path: Option<String>) -> Option<String> {
    let mut dialog = rfd::FileDialog::new();
    if let Some(path) = initial_path {
        if !path.trim().is_empty() && Path::new(&path).exists() {
            dialog = dialog.set_directory(path);
        }
    }
    dialog
        .pick_folder()
        .map(|path| path.to_string_lossy().into_owned())
}

#[tauri::command]
pub(crate) fn pick_directories(initial_path: Option<String>) -> Vec<String> {
    let mut dialog = rfd::FileDialog::new();
    if let Some(path) = initial_path {
        if !path.trim().is_empty() && Path::new(&path).exists() {
            dialog = dialog.set_directory(path);
        }
    }
    dialog
        .pick_folders()
        .unwrap_or_default()
        .into_iter()
        .map(|path| path.to_string_lossy().into_owned())
        .collect()
}

#[tauri::command]
pub(crate) fn open_log_folder() -> Result<(), String> {
    let log_dir = run_dir(&repo_root());
    fs::create_dir_all(&log_dir)
        .map_err(|err| format!("无法创建日志目录 {}: {err}", log_dir.display()))?;
    Command::new("explorer")
        .arg(&log_dir)
        .spawn()
        .map_err(|err| format!("打开日志目录失败: {err}"))?;
    Ok(())
}

#[tauri::command]
pub(crate) fn open_reports_folder() -> Result<(), String> {
    let reports_dir = repo_root()
        .join("archive_data")
        .join("reports")
        .join("diagnostics");
    fs::create_dir_all(&reports_dir).map_err(|err| {
        format!(
            "cannot create reports directory {}: {err}",
            reports_dir.display()
        )
    })?;
    Command::new("explorer")
        .arg(&reports_dir)
        .spawn()
        .map_err(|err| format!("failed to open reports directory: {err}"))?;
    Ok(())
}

#[tauri::command]
pub(crate) fn reveal_asset_in_explorer(asset_id: String) -> Result<(), String> {
    let path = resolve_asset_path_for_explorer(&repo_root(), &asset_id)?;
    Command::new("explorer")
        .args(explorer_select_args(&path))
        .spawn()
        .map_err(|err| format!("无法在资源管理器中显示素材: {err}"))?;
    Ok(())
}

#[tauri::command]
pub(crate) fn open_folder_in_explorer(
    root_id: String,
    folder_path: Option<String>,
) -> Result<(), String> {
    let path = resolve_folder_path_for_explorer(
        &repo_root(),
        &root_id,
        folder_path.as_deref().unwrap_or(""),
    )?;
    Command::new("explorer")
        .arg(path)
        .spawn()
        .map_err(|err| format!("无法在资源管理器中打开目录: {err}"))?;
    Ok(())
}

fn open_archive_db(root: &Path) -> Result<Connection, String> {
    Connection::open(root.join("archive_data").join("archive.db"))
        .map_err(|err| format!("无法打开本地素材库数据库: {err}"))
}

fn resolve_root_path(conn: &Connection, root_id: &str) -> Result<PathBuf, String> {
    let (root_path, status): (String, String) = conn
        .query_row(
            "SELECT root_path, status FROM library_roots WHERE root_id=?",
            [root_id],
            |row| Ok((row.get(0)?, row.get(1)?)),
        )
        .map_err(|_| "未找到导入目录记录".to_string())?;
    if status != "active" {
        return Err("该导入目录当前不在线".to_string());
    }
    PathBuf::from(root_path)
        .canonicalize()
        .map_err(|err| format!("导入目录不可访问: {err}"))
}

fn join_relative_folder(root_path: &Path, folder_path: &str) -> Result<PathBuf, String> {
    let normalized = folder_path.replace('\\', "/");
    let mut candidate = root_path.to_path_buf();
    for part in normalized.split('/') {
        let part = part.trim();
        if part.is_empty() {
            continue;
        }
        if part == "." || part == ".." || Path::new(part).is_absolute() {
            return Err("目录路径不合法".to_string());
        }
        candidate.push(part);
    }
    let resolved = candidate
        .canonicalize()
        .map_err(|err| format!("目录不可访问: {err}"))?;
    if resolved != root_path && !resolved.starts_with(root_path) {
        return Err("目录路径越过导入根目录边界".to_string());
    }
    if !resolved.is_dir() {
        return Err("目标不是文件夹".to_string());
    }
    Ok(resolved)
}

fn resolve_folder_path_for_explorer(
    root: &Path,
    root_id: &str,
    folder_path: &str,
) -> Result<PathBuf, String> {
    let conn = open_archive_db(root)?;
    let root_path = resolve_root_path(&conn, root_id)?;
    join_relative_folder(&root_path, folder_path)
}

fn resolve_asset_path_for_explorer(root: &Path, asset_id: &str) -> Result<PathBuf, String> {
    let conn = open_archive_db(root)?;
    let (relative_path, file_status, root_path, root_status): (String, String, String, String) =
        conn.query_row(
            r#"
            SELECT a.relative_path, COALESCE(a.file_status, 'online'), r.root_path, r.status
            FROM assets a
            JOIN library_roots r ON r.root_id=a.root_id
            WHERE a.asset_id=?
            "#,
            [asset_id],
            |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?, row.get(3)?)),
        )
        .map_err(|_| "未找到素材记录".to_string())?;
    if file_status != "online" || root_status != "active" {
        return Err("该素材当前不在线".to_string());
    }
    let root_path = PathBuf::from(root_path)
        .canonicalize()
        .map_err(|err| format!("导入目录不可访问: {err}"))?;
    let source_path = root_path
        .join(relative_path)
        .canonicalize()
        .map_err(|err| format!("素材文件不可访问: {err}"))?;
    if source_path != root_path && !source_path.starts_with(&root_path) {
        return Err("素材路径越过导入根目录边界".to_string());
    }
    if !source_path.is_file() {
        return Err("目标不是文件".to_string());
    }
    Ok(source_path)
}

fn explorer_select_args(path: &Path) -> [OsString; 2] {
    [OsString::from("/select,"), path.as_os_str().to_os_string()]
}

#[cfg(test)]
mod tests {
    use super::explorer_select_args;
    use std::{ffi::OsString, path::PathBuf};

    #[test]
    fn explorer_select_args_keep_switch_and_path_separate() {
        let path = PathBuf::from(r"C:\Users\Archive User\照片\RAW file.ARW");
        let args = explorer_select_args(&path);

        assert_eq!(args[0], OsString::from("/select,"));
        assert_eq!(args[1], path.as_os_str());
    }
}

#[tauri::command]
pub(crate) fn native_player_open(
    app: tauri::AppHandle,
    player: tauri::State<'_, Mutex<NativePlayerState>>,
    asset_id: String,
    seek_ms: Option<u64>,
) -> Result<NativePlayerStatus, String> {
    let parent_hwnd = main_window_hwnd(&app)?;
    let mut player = player
        .lock()
        .map_err(|_| "native player state lock failed".to_string())?;
    player.open(&repo_root(), parent_hwnd, &asset_id, seek_ms)
}

#[tauri::command]
pub(crate) fn native_player_set_bounds(
    player: tauri::State<'_, Mutex<NativePlayerState>>,
    x: f64,
    y: f64,
    width: f64,
    height: f64,
    scale_factor: f64,
) -> Result<NativePlayerStatus, String> {
    let factor = if scale_factor.is_finite() && scale_factor > 0.0 {
        scale_factor
    } else {
        1.0
    };
    let mut player = player
        .lock()
        .map_err(|_| "native player state lock failed".to_string())?;
    player.set_bounds(
        (x * factor).round() as i32,
        (y * factor).round() as i32,
        (width * factor).round() as i32,
        (height * factor).round() as i32,
    )
}

#[tauri::command]
pub(crate) fn native_player_play(
    player: tauri::State<'_, Mutex<NativePlayerState>>,
) -> Result<NativePlayerStatus, String> {
    let mut player = player
        .lock()
        .map_err(|_| "native player state lock failed".to_string())?;
    player.play()
}

#[tauri::command]
pub(crate) fn native_player_pause(
    player: tauri::State<'_, Mutex<NativePlayerState>>,
) -> Result<NativePlayerStatus, String> {
    let mut player = player
        .lock()
        .map_err(|_| "native player state lock failed".to_string())?;
    player.pause()
}

#[tauri::command]
pub(crate) fn native_player_seek(
    player: tauri::State<'_, Mutex<NativePlayerState>>,
    ms: u64,
) -> Result<NativePlayerStatus, String> {
    let mut player = player
        .lock()
        .map_err(|_| "native player state lock failed".to_string())?;
    player.seek(ms)
}

#[tauri::command]
pub(crate) fn native_player_set_volume(
    player: tauri::State<'_, Mutex<NativePlayerState>>,
    volume: f64,
) -> Result<NativePlayerStatus, String> {
    let mut player = player
        .lock()
        .map_err(|_| "native player state lock failed".to_string())?;
    player.set_volume(volume)
}

#[tauri::command]
pub(crate) fn native_player_set_muted(
    player: tauri::State<'_, Mutex<NativePlayerState>>,
    muted: bool,
) -> Result<NativePlayerStatus, String> {
    let mut player = player
        .lock()
        .map_err(|_| "native player state lock failed".to_string())?;
    player.set_muted(muted)
}

#[tauri::command]
pub(crate) fn native_player_set_lut(
    player: tauri::State<'_, Mutex<NativePlayerState>>,
    enabled: bool,
) -> Result<NativePlayerStatus, String> {
    let mut player = player
        .lock()
        .map_err(|_| "native player state lock failed".to_string())?;
    player.set_lut(enabled)
}

#[tauri::command]
pub(crate) fn native_player_status(
    player: tauri::State<'_, Mutex<NativePlayerState>>,
) -> Result<NativePlayerStatus, String> {
    let mut player = player
        .lock()
        .map_err(|_| "native player state lock failed".to_string())?;
    player.status()
}

#[tauri::command]
pub(crate) fn native_player_close(
    player: tauri::State<'_, Mutex<NativePlayerState>>,
) -> NativePlayerStatus {
    match player.lock() {
        Ok(mut player) => player.close(),
        Err(_) => NativePlayerStatus::default(),
    }
}

#[cfg(windows)]
fn main_window_hwnd(app: &tauri::AppHandle) -> Result<isize, String> {
    let window = app
        .get_webview_window("main")
        .ok_or_else(|| "ArchiveSystem main window not found".to_string())?;
    let hwnd = window
        .hwnd()
        .map_err(|err| format!("Unable to get main HWND: {err}"))?;
    Ok(hwnd.0 as isize)
}

#[cfg(not(windows))]
fn main_window_hwnd(_app: &tauri::AppHandle) -> Result<isize, String> {
    Err("Native player P0 is only supported on Windows".to_string())
}
