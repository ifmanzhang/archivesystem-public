use std::path::Path;

use crate::desktop_config::{BACKEND_PORT, QDRANT_PORT};
use crate::desktop_paths::{repo_root, run_dir};
use crate::process_runtime::is_port_ready;

use super::ServiceStatus;

pub(crate) fn current_status(root: &Path) -> ServiceStatus {
    let logs = run_dir(root);
    ServiceStatus {
        backend_ready: is_port_ready(BACKEND_PORT),
        qdrant_ready: is_port_ready(QDRANT_PORT),
        backend_port: BACKEND_PORT,
        qdrant_port: QDRANT_PORT,
        api_url: format!("http://127.0.0.1:{BACKEND_PORT}"),
        log_dir: logs.to_string_lossy().into_owned(),
        backend_log: logs.join("backend.log").to_string_lossy().into_owned(),
        qdrant_log: logs.join("qdrant.log").to_string_lossy().into_owned(),
    }
}

pub(crate) fn service_status() -> ServiceStatus {
    current_status(&repo_root())
}
