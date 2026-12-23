use std::{fs, sync::Mutex, time::Duration};

use crate::desktop_config::{BACKEND_PORT, QDRANT_PORT};
use crate::desktop_paths::{
    append_shutdown_log, remove_pid_file, repo_root, run_dir, write_desktop_heartbeat,
};
use crate::process_runtime::{
    append_log, assign_child_to_job, create_kill_on_close_job, current_process_fingerprint,
    find_archive_python_exe, hidden_command, is_port_ready, stop_owned_child,
    stop_owned_orphan_port_process, wait_for_http_status_child, wait_for_port_child,
    write_owned_process_record, ProcessFingerprint,
};

use super::environment::archive_env;
use super::status::current_status;
use super::{ServiceState, ServiceStatus};

pub(crate) fn start_services(state: &Mutex<ServiceState>) -> Result<ServiceStatus, String> {
    let root = repo_root();
    let logs = run_dir(&root);
    fs::create_dir_all(&logs)
        .map_err(|err| format!("failed to create log directory {}: {err}", logs.display()))?;

    let mut services = state
        .lock()
        .map_err(|_| "service state lock poisoned".to_string())?;
    reap_exited_children(&root, &mut services);
    cleanup_stale_ports(&root, &services)?;
    let owner_identity = current_process_fingerprint()?;
    write_owned_process_record(&root, "desktop", owner_identity.pid, None)?;
    services.owner_identity = Some(owner_identity);
    write_desktop_heartbeat(&root);
    services.closing = false;
    if services.job_handle.is_none() {
        services.job_handle = create_kill_on_close_job();
    }

    ensure_qdrant_started(&root, &logs, &mut services)?;
    ensure_backend_started(&root, &logs, &mut services)?;
    Ok(current_status(&root))
}

fn reap_exited_children(root: &std::path::Path, services: &mut ServiceState) {
    if services
        .backend
        .as_mut()
        .and_then(|child| child.try_wait().ok())
        .flatten()
        .is_some()
    {
        services.backend = None;
        remove_pid_file(root, "backend");
    }
    if services
        .qdrant
        .as_mut()
        .and_then(|child| child.try_wait().ok())
        .flatten()
        .is_some()
    {
        services.qdrant = None;
        remove_pid_file(root, "qdrant");
    }
}

fn cleanup_stale_ports(root: &std::path::Path, services: &ServiceState) -> Result<(), String> {
    if services.backend.is_none() && is_port_ready(BACKEND_PORT) {
        cleanup_stale_port(root, "backend", BACKEND_PORT)?;
    }
    if services.qdrant.is_none() && is_port_ready(QDRANT_PORT) {
        cleanup_stale_port(root, "qdrant", QDRANT_PORT)?;
    }
    Ok(())
}

fn cleanup_stale_port(root: &std::path::Path, role: &str, port: u16) -> Result<(), String> {
    let report = stop_owned_orphan_port_process(root, role, port);
    append_shutdown_log(root, &report.message);
    if is_port_ready(port) {
        return Err(format!(
            "cannot start ArchiveSystem {role}: 127.0.0.1:{port} is already occupied; {}",
            report.message
        ));
    }
    Ok(())
}

fn ensure_qdrant_started(
    root: &std::path::Path,
    logs: &std::path::Path,
    services: &mut ServiceState,
) -> Result<(), String> {
    if is_port_ready(QDRANT_PORT) {
        return Ok(());
    }
    let qdrant_exe = root.join("tools").join("qdrant").join("qdrant.exe");
    if !qdrant_exe.exists() {
        return Err(format!(
            "Qdrant executable not found: {}",
            qdrant_exe.display()
        ));
    }
    let mut command = hidden_command(&qdrant_exe);
    command
        .current_dir(root)
        .arg("--config-path")
        .arg(root.join("config").join("qdrant.yaml"))
        .arg("--disable-telemetry")
        .stdout(append_log(&logs.join("qdrant.log"))?)
        .stderr(append_log(&logs.join("qdrant.log"))?);
    let mut child = command
        .spawn()
        .map_err(|err| format!("failed to start Qdrant: {err}"))?;
    assign_child_to_job(services.job_handle, &child);
    if let Err(err) = record_child(root, "qdrant", &child, services.owner_identity.as_ref()) {
        let _ = stop_owned_child(child);
        return Err(err);
    }
    if let Err(err) =
        wait_for_port_child(QDRANT_PORT, Duration::from_secs(30), &mut child, "Qdrant")
    {
        return match stop_owned_child(child) {
            Ok(()) => {
                remove_pid_file(root, "qdrant");
                Err(err)
            }
            Err(stop_err) => Err(format!("{err}; {stop_err}; ownership record retained")),
        };
    }
    services.qdrant = Some(child);
    Ok(())
}

fn ensure_backend_started(
    root: &std::path::Path,
    logs: &std::path::Path,
    services: &mut ServiceState,
) -> Result<(), String> {
    if is_port_ready(BACKEND_PORT) {
        return Ok(());
    }
    let python_exe = find_archive_python_exe()?;
    let mut command = hidden_command(python_exe);
    archive_env(&mut command, root);
    command
        .current_dir(root)
        .args([
            "-m",
            "uvicorn",
            "backend.app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            &BACKEND_PORT.to_string(),
            "--no-access-log",
            "--log-level",
            "info",
        ])
        .stdout(append_log(&logs.join("backend.log"))?)
        .stderr(append_log(&logs.join("backend.log"))?);
    let mut child = command
        .spawn()
        .map_err(|err| format!("failed to start backend: {err}"))?;
    assign_child_to_job(services.job_handle, &child);
    if let Err(err) = record_child(root, "backend", &child, services.owner_identity.as_ref()) {
        let _ = stop_owned_child(child);
        return Err(err);
    }
    if let Err(err) = wait_for_http_status_child(Duration::from_secs(60), &mut child) {
        return match stop_owned_child(child) {
            Ok(()) => {
                remove_pid_file(root, "backend");
                Err(err)
            }
            Err(stop_err) => Err(format!("{err}; {stop_err}; ownership record retained")),
        };
    }
    services.backend = Some(child);
    Ok(())
}

fn record_child(
    root: &std::path::Path,
    role: &str,
    child: &std::process::Child,
    owner: Option<&ProcessFingerprint>,
) -> Result<(), String> {
    let Some(owner) = owner else {
        return Err(format!(
            "cannot record {role}: desktop owner identity is unavailable"
        ));
    };
    write_owned_process_record(root, role, child.id(), Some(owner)).map(|_| ())
}
