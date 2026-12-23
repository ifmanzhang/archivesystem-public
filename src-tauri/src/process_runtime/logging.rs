use std::{
    fs::{self, OpenOptions},
    path::{Path, PathBuf},
    process::Stdio,
};

use crate::desktop_config::{SERVICE_LOG_BACKUPS, SERVICE_LOG_MAX_BYTES};

fn rotated_log_path(path: &Path, index: usize) -> PathBuf {
    match path.file_name().and_then(|name| name.to_str()) {
        Some(name) => path.with_file_name(format!("{name}.{index}")),
        None => PathBuf::from(format!("{}.{}", path.display(), index)),
    }
}

fn rotate_log_if_needed(path: &Path) {
    let Ok(metadata) = fs::metadata(path) else {
        return;
    };
    if metadata.len() < SERVICE_LOG_MAX_BYTES {
        return;
    }

    for index in (1..=SERVICE_LOG_BACKUPS).rev() {
        let current = rotated_log_path(path, index);
        if index == SERVICE_LOG_BACKUPS {
            let _ = fs::remove_file(current);
            continue;
        }
        if current.exists() {
            let _ = fs::rename(current, rotated_log_path(path, index + 1));
        }
    }

    let _ = fs::rename(path, rotated_log_path(path, 1));
}

pub(crate) fn append_log(path: &Path) -> Result<Stdio, String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)
            .map_err(|err| format!("Failed to create log directory {}: {err}", parent.display()))?;
    }
    rotate_log_if_needed(path);
    OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .map(Stdio::from)
        .map_err(|err| format!("无法打开日志文件 {}: {err}", path.display()))
}
