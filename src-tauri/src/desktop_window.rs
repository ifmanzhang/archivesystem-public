use std::{
    thread,
    time::{Duration, SystemTime, UNIX_EPOCH},
};

use tauri::{Manager, Url};

use crate::desktop_config::BACKEND_PORT;

pub(crate) fn desktop_ui_url() -> Result<Url, String> {
    let cache_bust = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_millis())
        .unwrap_or(0);
    Url::parse(&format!(
        "http://127.0.0.1:{BACKEND_PORT}/?desktop_cache_bust={cache_bust}"
    ))
    .map_err(|err| format!("Invalid ArchiveSystem desktop UI URL: {err}"))
}

pub(crate) fn schedule_window_show_fallback(app: tauri::AppHandle) {
    thread::spawn(move || {
        thread::sleep(Duration::from_secs(12));
        if let Some(window) = app.get_webview_window("main") {
            if window.is_visible().unwrap_or(false) {
                return;
            }
            let _ = window.show();
            let _ = window.set_focus();
        }
    });
}
