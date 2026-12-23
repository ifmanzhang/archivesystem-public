use serde_json::json;

use super::window::move_player_window;
use super::{NativePlayerState, NativePlayerStatus};

impl NativePlayerState {
    pub fn set_bounds(
        &mut self,
        x: i32,
        y: i32,
        width: i32,
        height: i32,
    ) -> Result<NativePlayerStatus, String> {
        if let Some(hwnd) = self.hwnd {
            move_player_window(hwnd, x, y, width.max(1), height.max(1))?;
        }
        self.status()
    }

    pub fn play(&mut self) -> Result<NativePlayerStatus, String> {
        self.set_property("pause", json!(false))?;
        self.status()
    }

    pub fn pause(&mut self) -> Result<NativePlayerStatus, String> {
        self.set_property("pause", json!(true))?;
        self.status()
    }

    pub fn seek(&mut self, ms: u64) -> Result<NativePlayerStatus, String> {
        self.send_command(json!(["seek", (ms as f64) / 1000.0, "absolute"]))?;
        self.status()
    }

    pub fn set_volume(&mut self, volume: f64) -> Result<NativePlayerStatus, String> {
        let clamped = if volume.is_finite() {
            volume.clamp(0.0, 100.0)
        } else {
            100.0
        };
        self.set_property("volume", json!(clamped))?;
        self.status()
    }

    pub fn set_muted(&mut self, muted: bool) -> Result<NativePlayerStatus, String> {
        self.set_property("mute", json!(muted))?;
        self.status()
    }
}
