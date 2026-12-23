use std::{sync::Mutex, thread};

use crate::desktop_config::{BACKEND_PORT, QDRANT_PORT};
use crate::desktop_paths::{append_shutdown_log, remove_pid_file, repo_root};
use crate::native_player::NativePlayerState;
use crate::process_runtime::{
    close_job_handle, is_port_ready, post_shutdown_prepare, stop_owned_child,
};
use tauri::Manager;

use super::status::current_status;
use super::{ServiceState, ServiceStatus};

pub(crate) fn stop_services(state: &Mutex<ServiceState>) -> Result<ServiceStatus, String> {
    let root = repo_root();
    stop_child_processes(state)?;
    Ok(current_status(&root))
}

pub(crate) fn stop_child_processes(state: &Mutex<ServiceState>) -> Result<(), String> {
    let root = repo_root();
    let mut services = state
        .lock()
        .map_err(|_| "service state lock poisoned".to_string())?;
    let mut stop_errors = Vec::new();
    if let Some(mut backend) = services.backend.take() {
        append_shutdown_log(&root, format!("stopping backend pid={}", backend.id()));
        if matches!(backend.try_wait(), Ok(None)) {
            // Give the owned backend a chance to release caches before its child
            // process handle is used for a forced, identity-safe stop.
            match post_shutdown_prepare() {
                Ok(()) => append_shutdown_log(&root, "backend shutdown prepare acknowledged"),
                Err(err) => append_shutdown_log(
                    &root,
                    format!(
                        "backend shutdown prepare failed; continuing with owned child stop: {err}"
                    ),
                ),
            }
        }
        match stop_owned_child(backend) {
            Ok(()) => remove_pid_file(&root, "backend"),
            Err(err) => {
                append_shutdown_log(&root, format!("backend stop failed: {err}"));
                stop_errors.push(err);
            }
        }
    }
    if let Some(qdrant) = services.qdrant.take() {
        append_shutdown_log(&root, format!("stopping qdrant pid={}", qdrant.id()));
        match stop_owned_child(qdrant) {
            Ok(()) => remove_pid_file(&root, "qdrant"),
            Err(err) => {
                append_shutdown_log(&root, format!("qdrant stop failed: {err}"));
                stop_errors.push(err);
            }
        }
    }
    if let Some(job_handle) = services.job_handle.take() {
        close_job_handle(job_handle);
    }
    log_unowned_listener(&root, "backend", BACKEND_PORT);
    log_unowned_listener(&root, "qdrant", QDRANT_PORT);
    if stop_errors.is_empty() {
        Ok(())
    } else {
        Err(stop_errors.join("; "))
    }
}

pub(crate) fn begin_shutdown(state: &Mutex<ServiceState>) -> bool {
    let Ok(mut services) = state.lock() else {
        return false;
    };
    if services.closing {
        return false;
    }
    services.closing = true;
    true
}

pub(crate) fn cleanup_services_async(app: tauri::AppHandle) {
    thread::spawn(move || {
        let root = repo_root();
        append_shutdown_log(&root, "desktop cleanup started");
        if let Ok(mut player) = app.state::<Mutex<NativePlayerState>>().lock() {
            let _ = player.close();
        }
        let state = app.state::<Mutex<ServiceState>>();
        if let Err(err) = stop_child_processes(state.inner()) {
            append_shutdown_log(&root, format!("owned child cleanup incomplete: {err}"));
        }
        remove_pid_file(&root, "desktop");
        append_shutdown_log(&root, "desktop cleanup finished");
        app.exit(0);
    });
}

fn log_unowned_listener(root: &std::path::Path, role: &str, port: u16) {
    if is_port_ready(port) {
        append_shutdown_log(
            root,
            format!(
                "{role} port {port} remains occupied after owned child cleanup; listener left untouched"
            ),
        );
    }
}
