use std::env;

use super::diagnostics::parse_video_params;
use super::window::hide_and_destroy;
use super::{NativePlayerState, NativePlayerStatus};

impl NativePlayerState {
    pub fn status(&mut self) -> Result<NativePlayerStatus, String> {
        let Some(child) = self.child.as_mut() else {
            return Ok(NativePlayerStatus::default());
        };
        if let Ok(Some(exit)) = child.try_wait() {
            self.last_error = Some(format!("mpv exited: {exit}"));
            self.child = None;
            hide_and_destroy(self.hwnd.take());
            return Ok(NativePlayerStatus {
                available: false,
                asset_id: self.current_asset_id.clone(),
                error: self.last_error.clone(),
                ..NativePlayerStatus::default()
            });
        }
        let video_params = self.get_property("video-params").ok();
        let codec = self
            .get_property("video-codec")
            .ok()
            .and_then(|value| value.as_str().map(str::to_string));
        let hwdec_current = self
            .get_property("hwdec-current")
            .ok()
            .and_then(|value| value.as_str().map(str::to_string));
        let dropped_frames = self
            .get_property("frame-drop-count")
            .ok()
            .and_then(|value| value.as_i64());
        let pause = self
            .get_property("pause")
            .ok()
            .and_then(|value| value.as_bool())
            .unwrap_or(false);
        let volume = self
            .get_property("volume")
            .ok()
            .and_then(|value| value.as_f64())
            .unwrap_or(100.0);
        let muted = self
            .get_property("mute")
            .ok()
            .and_then(|value| value.as_bool())
            .unwrap_or(false);
        let time_pos_ms = self.get_property_seconds_ms("time-pos");
        let duration_ms = self.get_property_seconds_ms("duration");
        let hwdec = env::var("ARCHIVE_MPV_HWDEC").unwrap_or_else(|_| "auto-safe".to_string());
        let (resolution, bit_depth, chroma_format) = parse_video_params(video_params.as_ref());
        let decode_path = match hwdec_current.as_deref() {
            Some("") | None | Some("no") => "software",
            Some(_) => "hardware",
        }
        .to_string();
        let lut_failed = self
            .last_error
            .as_deref()
            .map(|value| value.contains("GPU LUT preview unavailable"))
            .unwrap_or(false);
        Ok(NativePlayerStatus {
            available: true,
            playing: !pause,
            asset_id: self.current_asset_id.clone(),
            time_pos_ms,
            duration_ms,
            codec,
            resolution,
            bit_depth,
            chroma_format,
            decode_path,
            renderer: "GPU".to_string(),
            dropped_frames,
            hwdec,
            volume,
            muted,
            lut_enabled: self.lut_enabled,
            lut_available: self.current_lut_path.is_some(),
            lut_name: self.current_lut_name.clone(),
            lut_path_status: if self.lut_enabled {
                "native_gpu".to_string()
            } else if lut_failed {
                "unavailable".to_string()
            } else if self.current_lut_path.is_some() {
                "available".to_string()
            } else {
                "unavailable".to_string()
            },
            filter_path: if self.lut_enabled {
                "mpv-native-lut".to_string()
            } else {
                "none".to_string()
            },
            error: self.last_error.clone(),
        })
    }
}
