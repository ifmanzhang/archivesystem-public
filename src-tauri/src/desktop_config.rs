use std::time::Duration;

use tauri::webview::Color;

pub(crate) const BACKEND_PORT: u16 = 8001;
pub(crate) const QDRANT_PORT: u16 = 6333;
pub(crate) const WINDOW_BACKGROUND: Color = Color(15, 17, 19, 255);
pub(crate) const PROCESS_STOP_TIMEOUT: Duration = Duration::from_secs(8);
pub(crate) const SHUTDOWN_PREPARE_TIMEOUT: Duration = Duration::from_secs(30);
pub(crate) const SERVICE_LOG_MAX_BYTES: u64 = 32 * 1024 * 1024;
pub(crate) const SERVICE_LOG_BACKUPS: usize = 5;

#[cfg(windows)]
pub(crate) const CREATE_NO_WINDOW: u32 = 0x08000000;

#[cfg(not(windows))]
pub(crate) const CREATE_NO_WINDOW: u32 = 0;
