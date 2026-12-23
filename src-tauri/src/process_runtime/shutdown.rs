use std::{
    path::Path,
    process::{Child, Stdio},
    thread,
    time::{Duration, Instant},
};

use crate::desktop_config::PROCESS_STOP_TIMEOUT;
use crate::desktop_paths::remove_pid_file;

use super::command_utils::hidden_command;
use super::port_health::is_port_ready;
use super::process_identity::{
    decide_owned_orphan_termination, inspect_process, read_owned_process_record,
    terminate_process_if_matches, ProcessInspection, TerminationDecision, VerifiedTermination,
};

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct OwnedPortCleanupReport {
    pub(crate) terminated: bool,
    pub(crate) message: String,
}

pub(crate) fn stop_owned_child(mut child: Child) -> Result<(), String> {
    match child.try_wait() {
        Ok(Some(_)) => return Ok(()),
        Ok(None) => {}
        Err(err) => {
            return Err(format!(
                "failed to inspect owned child {} before stopping it: {err}",
                child.id()
            ));
        }
    }
    // Child::kill uses the already-open child process handle on Windows. That handle
    // cannot silently retarget a reused PID, unlike invoking taskkill by numeric PID.
    if let Err(err) = child.kill() {
        if matches!(child.try_wait(), Ok(Some(_))) {
            return Ok(());
        }
        return Err(format!("failed to stop owned child {}: {err}", child.id()));
    }
    wait_for_child_exit(&mut child, PROCESS_STOP_TIMEOUT)
}

fn wait_for_child_exit(child: &mut Child, timeout: Duration) -> Result<(), String> {
    let started = Instant::now();
    loop {
        match child.try_wait() {
            Ok(Some(_)) => return Ok(()),
            Ok(None) if started.elapsed() < timeout => {
                thread::sleep(Duration::from_millis(50));
            }
            Ok(None) => {
                return Err(format!(
                    "owned child {} did not exit within {:?}",
                    child.id(),
                    timeout
                ));
            }
            Err(err) => {
                return Err(format!(
                    "failed to confirm owned child {} exit: {err}",
                    child.id()
                ));
            }
        }
    }
}

#[cfg(windows)]
fn pids_listening_on_port(port: u16) -> Result<Vec<u32>, String> {
    let output = hidden_command("netstat")
        .args(["-ano", "-p", "tcp"])
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .output()
        .map_err(|err| format!("failed to inspect port {port} listeners: {err}"))?;
    if !output.status.success() {
        return Err(format!(
            "netstat failed while inspecting port {port}: {}",
            String::from_utf8_lossy(&output.stderr).trim()
        ));
    }
    Ok(parse_listening_pids(
        &String::from_utf8_lossy(&output.stdout),
        port,
    ))
}

#[cfg(not(windows))]
fn pids_listening_on_port(_port: u16) -> Result<Vec<u32>, String> {
    Err("port ownership inspection is only supported on Windows".to_string())
}

fn parse_listening_pids(netstat_output: &str, port: u16) -> Vec<u32> {
    let port_suffix = format!(":{port}");
    let mut pids = Vec::new();
    for line in netstat_output.lines() {
        let parts: Vec<&str> = line.split_whitespace().collect();
        if parts.len() < 5 || !parts[0].eq_ignore_ascii_case("TCP") {
            continue;
        }
        if parts[1].ends_with(&port_suffix) && parts[3].eq_ignore_ascii_case("LISTENING") {
            if let Ok(pid) = parts[4].parse::<u32>() {
                if !pids.contains(&pid) {
                    pids.push(pid);
                }
            }
        }
    }
    pids
}

fn wait_for_port_closed(port: u16, timeout: Duration) -> bool {
    let started = Instant::now();
    while started.elapsed() < timeout {
        if !is_port_ready(port) {
            return true;
        }
        thread::sleep(Duration::from_millis(150));
    }
    !is_port_ready(port)
}

pub(crate) fn stop_owned_orphan_port_process(
    root: &Path,
    role: &str,
    port: u16,
) -> OwnedPortCleanupReport {
    let record = match read_owned_process_record(root, role) {
        Ok(record) => record,
        Err(err) => {
            return OwnedPortCleanupReport {
                terminated: false,
                message: format!(
                    "port {port} left untouched: {} ({err})",
                    TerminationDecision::SkipInvalidRecord.description()
                ),
            };
        }
    };
    let process = record
        .as_ref()
        .map(|record| inspect_process(record.process.pid))
        .unwrap_or(ProcessInspection::NotFound);
    let owner = record
        .as_ref()
        .and_then(|record| record.owner.as_ref())
        .map(|owner| inspect_process(owner.pid))
        .unwrap_or(ProcessInspection::NotFound);
    let listener_pids = pids_listening_on_port(port);
    let decision = decide_owned_orphan_termination(
        role,
        record.as_ref(),
        &process,
        &owner,
        listener_pids.as_deref().ok(),
    );
    if decision != TerminationDecision::TerminateOwnedOrphan {
        let detail = match (&process, &owner, &listener_pids) {
            (ProcessInspection::Unavailable(reason), _, _) => Some(reason.as_str()),
            (_, ProcessInspection::Unavailable(reason), _) => Some(reason.as_str()),
            (_, _, Err(reason)) => Some(reason.as_str()),
            _ => None,
        };
        return OwnedPortCleanupReport {
            terminated: false,
            message: match detail {
                Some(detail) => format!(
                    "port {port} left untouched: {} ({detail})",
                    decision.description()
                ),
                None => format!("port {port} left untouched: {}", decision.description()),
            },
        };
    }

    let record = record.expect("termination decision requires an ownership record");
    match terminate_process_if_matches(&record.process) {
        Ok(VerifiedTermination::Terminated) => {
            let closed = wait_for_port_closed(port, PROCESS_STOP_TIMEOUT);
            remove_pid_file(root, role);
            OwnedPortCleanupReport {
                terminated: true,
                message: if closed {
                    format!(
                        "terminated verified owned orphan {role} pid={} on port {port}",
                        record.process.pid
                    )
                } else {
                    format!(
                        "terminated verified {role} pid={}, but port {port} remains occupied and was left untouched",
                        record.process.pid
                    )
                },
            }
        }
        Ok(VerifiedTermination::ProcessNotFound) => OwnedPortCleanupReport {
            terminated: false,
            message: format!(
                "port {port} left untouched: process {} exited before verified termination",
                record.process.pid
            ),
        },
        Ok(VerifiedTermination::IdentityMismatch) => OwnedPortCleanupReport {
            terminated: false,
            message: format!(
                "port {port} left untouched: PID {} identity changed before verified termination",
                record.process.pid
            ),
        },
        Err(err) => OwnedPortCleanupReport {
            terminated: false,
            message: format!("port {port} left untouched: verified termination failed ({err})"),
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(windows)]
    fn spawn_dummy_listener() -> (std::process::Child, u16) {
        use std::io::{BufRead, BufReader};
        use std::process::Command;

        let script = concat!(
            "$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0); ",
            "$listener.Start(); ",
            "[Console]::Out.WriteLine(([Net.IPEndPoint]$listener.LocalEndpoint).Port); ",
            "[Console]::Out.Flush(); ",
            "Start-Sleep -Seconds 30"
        );
        let mut child = Command::new("powershell")
            .args(["-NoProfile", "-NonInteractive", "-Command", script])
            .stdout(Stdio::piped())
            .spawn()
            .expect("spawn dummy listener");
        let stdout = child.stdout.take().expect("dummy stdout");
        let mut line = String::new();
        BufReader::new(stdout)
            .read_line(&mut line)
            .expect("read dummy listener port");
        let port = line.trim().parse::<u16>().expect("dummy listener port");
        assert!(is_port_ready(port));
        (child, port)
    }

    #[cfg(windows)]
    fn temporary_test_root(label: &str) -> std::path::PathBuf {
        use std::time::{SystemTime, UNIX_EPOCH};

        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("clock")
            .as_nanos();
        let root = std::env::temp_dir().join(format!(
            "archivesystem-{label}-{}-{nonce}",
            std::process::id()
        ));
        std::fs::create_dir_all(&root).expect("test root");
        root
    }

    #[test]
    fn parses_only_listening_pid_for_requested_port() {
        let output = r#"
  TCP    127.0.0.1:8001       0.0.0.0:0       LISTENING       111
  TCP    127.0.0.1:80010      0.0.0.0:0       LISTENING       222
  TCP    127.0.0.1:8001       127.0.0.1:50000  ESTABLISHED     333
  TCP    [::1]:8001           [::]:0           LISTENING       111
"#;
        assert_eq!(parse_listening_pids(output, 8001), vec![111]);
    }

    #[cfg(windows)]
    #[test]
    fn owned_child_exit_wait_is_bounded() {
        use std::process::Command;

        let mut child = Command::new("powershell")
            .args([
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Start-Sleep -Seconds 30",
            ])
            .spawn()
            .expect("spawn sleeping child");
        let started = Instant::now();
        let error = wait_for_child_exit(&mut child, Duration::from_millis(75))
            .expect_err("live child must time out");

        assert!(error.contains("did not exit within"), "{error}");
        assert!(started.elapsed() < Duration::from_secs(2));
        let _ = child.kill();
        let _ = child.wait();
    }

    #[cfg(windows)]
    #[test]
    fn real_untracked_dummy_listener_is_left_running() {
        let (mut child, port) = spawn_dummy_listener();
        let root = temporary_test_root("untracked-listener");
        let report = stop_owned_orphan_port_process(&root, "backend", port);
        assert!(!report.terminated, "{}", report.message);
        assert!(
            child.try_wait().expect("inspect dummy child").is_none(),
            "untracked listener must not be killed"
        );

        let _ = child.kill();
        let _ = child.wait();
        let _ = std::fs::remove_dir_all(root);
    }

    #[cfg(windows)]
    #[test]
    fn live_process_with_stale_fingerprint_is_left_running() {
        use super::super::process_identity::{inspect_process, terminate_process_if_matches};

        let (mut child, _port) = spawn_dummy_listener();
        let mut stale = match inspect_process(child.id()) {
            ProcessInspection::Found(identity) => identity,
            inspection => panic!("dummy identity unavailable: {inspection:?}"),
        };
        stale.creation_time_100ns += 1;
        assert_eq!(
            terminate_process_if_matches(&stale).expect("verified termination decision"),
            VerifiedTermination::IdentityMismatch
        );
        assert!(
            child.try_wait().expect("inspect dummy child").is_none(),
            "stale fingerprint must not kill a live process"
        );
        let _ = child.kill();
        let _ = child.wait();
    }

    #[cfg(windows)]
    #[test]
    fn verified_tracked_orphan_listener_can_be_cleaned_up() {
        use super::super::process_identity::{write_owned_process_record, ProcessFingerprint};

        let (mut child, port) = spawn_dummy_listener();
        let root = temporary_test_root("tracked-orphan-listener");
        let exited_owner = ProcessFingerprint {
            pid: u32::MAX,
            executable: r"C:\ArchiveSystem\archivesystem-desktop.exe".to_string(),
            creation_time_100ns: 1,
        };
        write_owned_process_record(&root, "backend", child.id(), Some(&exited_owner))
            .expect("write ownership record");

        let report = stop_owned_orphan_port_process(&root, "backend", port);
        assert!(report.terminated, "{}", report.message);
        child.wait().expect("wait for verified owned child");
        assert!(!is_port_ready(port));
        let _ = std::fs::remove_dir_all(root);
    }
}
