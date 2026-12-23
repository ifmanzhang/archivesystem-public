mod environment;
mod shutdown;
mod startup;
mod status;

use serde::Serialize;

pub(crate) use shutdown::{begin_shutdown, cleanup_services_async, stop_services};
pub(crate) use startup::start_services;
pub(crate) use status::service_status;

#[derive(Default)]
pub(crate) struct ServiceState {
    // Desktop owns process lifetime only; API behavior remains in backend/app.
    pub(crate) backend: Option<std::process::Child>,
    pub(crate) qdrant: Option<std::process::Child>,
    pub(crate) closing: bool,
    pub(crate) job_handle: Option<isize>,
    pub(crate) owner_identity: Option<crate::process_runtime::ProcessFingerprint>,
}

#[derive(Serialize)]
pub(crate) struct ServiceStatus {
    pub(crate) backend_ready: bool,
    pub(crate) qdrant_ready: bool,
    pub(crate) backend_port: u16,
    pub(crate) qdrant_port: u16,
    pub(crate) api_url: String,
    pub(crate) log_dir: String,
    pub(crate) backend_log: String,
    pub(crate) qdrant_log: String,
}
