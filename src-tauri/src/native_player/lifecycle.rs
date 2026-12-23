use serde_json::json;
use std::{
    path::Path,
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

use super::asset_resolver::resolve_video_asset;
use super::window::{create_player_window, hide_and_destroy};
use super::{mpv, NativePlayerState, NativePlayerStatus};

impl NativePlayerState {
    pub fn open(
        &mut self,
        root: &Path,
        parent_hwnd: isize,
        asset_id: &str,
        seek_ms: Option<u64>,
    ) -> Result<NativePlayerStatus, String> {
        let resolved = resolve_video_asset(root, asset_id)?;
        self.close();
        let hwnd = create_player_window(parent_hwnd)?;
        let pipe_name = format!(
            r"\\.\pipe\archivesystem_mpv_{}_{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap_or_default()
                .as_millis()
        );
        let child = match mpv::spawn_mpv(root, hwnd, &pipe_name, &resolved.source_path) {
            Ok(child) => child,
            Err(err) => {
                hide_and_destroy(Some(hwnd));
                return Err(err);
            }
        };
        self.child = Some(child);
        self.pipe_name = Some(pipe_name);
        self.hwnd = Some(hwnd);
        self.current_asset_id = Some(asset_id.to_string());
        self.current_lut_path = resolved.lut_path;
        self.current_lut_name = resolved.lut_name;
        self.lut_enabled = false;
        self.last_error = None;
        if let Err(err) = self.wait_for_ipc(Duration::from_secs(8)) {
            let child_status = self
                .child
                .as_mut()
                .and_then(|child| child.try_wait().ok().flatten())
                .map(|exit| format!("mpv exited before IPC ready: {exit}"))
                .unwrap_or_else(|| "mpv process stayed alive but IPC was not ready".to_string());
            let message = format!("{err}; {child_status}. See archive_data/logs/mpv-native.log");
            self.last_error = Some(message.clone());
            self.close();
            return Err(message);
        }
        if let Some(ms) = seek_ms {
            let _ = self.send_command(json!(["seek", (ms as f64) / 1000.0, "absolute"]));
        }
        let _ = self.set_property("pause", json!(false));
        self.status()
    }

    pub fn close(&mut self) -> NativePlayerStatus {
        let _ = self.send_command(json!(["quit"]));
        if let Some(mut child) = self.child.take() {
            let started = Instant::now();
            while started.elapsed() < Duration::from_secs(3) {
                if child.try_wait().ok().flatten().is_some() {
                    break;
                }
                thread::sleep(Duration::from_millis(80));
            }
            if child.try_wait().ok().flatten().is_none() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
        hide_and_destroy(self.hwnd.take());
        self.pipe_name = None;
        self.current_asset_id = None;
        self.current_lut_path = None;
        self.current_lut_name = None;
        self.lut_enabled = false;
        NativePlayerStatus::default()
    }
}
