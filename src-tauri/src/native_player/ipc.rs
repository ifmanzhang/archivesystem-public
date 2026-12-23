use serde_json::Value;
use std::time::Duration;

use super::{mpv, NativePlayerState};

impl NativePlayerState {
    pub(super) fn wait_for_ipc(&self, timeout: Duration) -> Result<(), String> {
        mpv::wait_for_ipc(self.pipe_name.as_deref(), timeout)
    }

    pub(super) fn set_property(&self, name: &str, value: Value) -> Result<Value, String> {
        mpv::set_property(self.pipe_name.as_deref(), name, value)
    }

    pub(super) fn get_property(&self, name: &str) -> Result<Value, String> {
        mpv::get_property(self.pipe_name.as_deref(), name)
    }

    pub(super) fn get_property_seconds_ms(&self, name: &str) -> Option<u64> {
        mpv::get_property_seconds_ms(self.pipe_name.as_deref(), name)
    }

    pub(super) fn send_command(&self, command: Value) -> Result<Value, String> {
        mpv::send_command(self.pipe_name.as_deref(), command)
    }
}
