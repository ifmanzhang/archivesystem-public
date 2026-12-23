use serde_json::json;

use super::luts::mpv_property_path;
use super::{NativePlayerState, NativePlayerStatus};

impl NativePlayerState {
    pub fn set_lut(&mut self, enabled: bool) -> Result<NativePlayerStatus, String> {
        let _ = self.send_command(json!(["vf", "remove", "@archivesystem_lut"]));
        if enabled {
            let Some(path) = self.current_lut_path.clone() else {
                self.lut_enabled = false;
                self.last_error = Some("No matching local LUT for this video".to_string());
                return self.status();
            };
            if let Err(err) = self.set_property("lut-type", json!("auto")) {
                let _ = self.set_property("lut", json!(""));
                self.lut_enabled = false;
                self.last_error = Some(format!("GPU LUT preview unavailable: {err}"));
                return self.status();
            }
            if let Err(err) = self.set_property("lut", json!(mpv_property_path(&path))) {
                let _ = self.set_property("lut", json!(""));
                self.lut_enabled = false;
                self.last_error = Some(format!("GPU LUT preview unavailable: {err}"));
                return self.status();
            }
            self.lut_enabled = true;
            self.last_error = None;
        } else {
            let _ = self.set_property("lut", json!(""));
            self.lut_enabled = false;
        }
        self.status()
    }
}
