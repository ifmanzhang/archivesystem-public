mod asset_resolver;
mod diagnostics;
mod ipc;
mod lifecycle;
mod lut_control;
mod luts;
mod mpv;
mod status_builder;
mod transport;
mod window;

use serde::Serialize;
use std::{path::PathBuf, process::Child};

#[derive(Debug, Clone, Serialize)]
pub struct NativePlayerStatus {
    pub available: bool,
    pub playing: bool,
    pub asset_id: Option<String>,
    pub time_pos_ms: Option<u64>,
    pub duration_ms: Option<u64>,
    pub codec: Option<String>,
    pub resolution: Option<String>,
    pub bit_depth: Option<String>,
    pub chroma_format: Option<String>,
    pub decode_path: String,
    pub renderer: String,
    pub dropped_frames: Option<i64>,
    pub hwdec: String,
    pub volume: f64,
    pub muted: bool,
    pub lut_enabled: bool,
    pub lut_available: bool,
    pub lut_name: Option<String>,
    pub lut_path_status: String,
    pub filter_path: String,
    pub error: Option<String>,
}

impl Default for NativePlayerStatus {
    fn default() -> Self {
        Self {
            available: false,
            playing: false,
            asset_id: None,
            time_pos_ms: None,
            duration_ms: None,
            codec: None,
            resolution: None,
            bit_depth: None,
            chroma_format: None,
            decode_path: "unknown".to_string(),
            renderer: "unknown".to_string(),
            dropped_frames: None,
            hwdec: "auto-safe".to_string(),
            volume: 100.0,
            muted: false,
            lut_enabled: false,
            lut_available: false,
            lut_name: None,
            lut_path_status: "disabled".to_string(),
            filter_path: "none".to_string(),
            error: None,
        }
    }
}

pub struct NativePlayerState {
    child: Option<Child>,
    pipe_name: Option<String>,
    hwnd: Option<isize>,
    current_asset_id: Option<String>,
    current_lut_path: Option<PathBuf>,
    current_lut_name: Option<String>,
    lut_enabled: bool,
    last_error: Option<String>,
}

impl Default for NativePlayerState {
    fn default() -> Self {
        Self {
            child: None,
            pipe_name: None,
            hwnd: None,
            current_asset_id: None,
            current_lut_path: None,
            current_lut_name: None,
            lut_enabled: false,
            last_error: None,
        }
    }
}

#[cfg(test)]
mod tests;
