use std::{fs, path::Path};

use serde::{Deserialize, Serialize};

use crate::desktop_config::PROCESS_STOP_TIMEOUT;
use crate::desktop_paths::pid_file;

const PROCESS_RECORD_VERSION: u32 = 1;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct ProcessFingerprint {
    pub(crate) pid: u32,
    pub(crate) executable: String,
    pub(crate) creation_time_100ns: u64,
}

impl ProcessFingerprint {
    pub(crate) fn identifies(&self, other: &Self) -> bool {
        self.pid == other.pid
            && self.creation_time_100ns == other.creation_time_100ns
            && normalize_executable(&self.executable) == normalize_executable(&other.executable)
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum VerifiedTermination {
    Terminated,
    ProcessNotFound,
    IdentityMismatch,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct OwnedProcessRecord {
    pub(crate) version: u32,
    pub(crate) role: String,
    pub(crate) process: ProcessFingerprint,
    pub(crate) owner: Option<ProcessFingerprint>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum ProcessInspection {
    Found(ProcessFingerprint),
    NotFound,
    Unavailable(String),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum TerminationDecision {
    TerminateOwnedOrphan,
    SkipUntracked,
    SkipInvalidRecord,
    SkipProcessNotFound,
    SkipProcessInspectionUnavailable,
    SkipIdentityMismatch,
    SkipOwnerStillRunning,
    SkipOwnerInspectionUnavailable,
    SkipListenerInspectionUnavailable,
    SkipRecordedProcessIsNotListener,
}

impl TerminationDecision {
    pub(crate) fn description(&self) -> &'static str {
        match self {
            Self::TerminateOwnedOrphan => "verified owned orphan",
            Self::SkipUntracked => "no ownership record",
            Self::SkipInvalidRecord => "invalid ownership record",
            Self::SkipProcessNotFound => "recorded process is no longer running",
            Self::SkipProcessInspectionUnavailable => {
                "recorded process identity could not be inspected"
            }
            Self::SkipIdentityMismatch => "PID was reused or process identity changed",
            Self::SkipOwnerStillRunning => "recorded desktop owner is still running",
            Self::SkipOwnerInspectionUnavailable => "desktop owner identity could not be inspected",
            Self::SkipListenerInspectionUnavailable => {
                "port listener identity could not be inspected"
            }
            Self::SkipRecordedProcessIsNotListener => {
                "recorded process does not own the occupied port"
            }
        }
    }
}

pub(crate) fn decide_owned_orphan_termination(
    expected_role: &str,
    record: Option<&OwnedProcessRecord>,
    process: &ProcessInspection,
    owner: &ProcessInspection,
    listener_pids: Option<&[u32]>,
) -> TerminationDecision {
    let Some(record) = record else {
        return TerminationDecision::SkipUntracked;
    };
    if record.version != PROCESS_RECORD_VERSION
        || record.role != expected_role
        || record.process.pid == 0
        || record.process.creation_time_100ns == 0
        || record.process.executable.trim().is_empty()
        || record.owner.is_none()
    {
        return TerminationDecision::SkipInvalidRecord;
    }

    match process {
        ProcessInspection::Found(observed) if record.process.identifies(observed) => {}
        ProcessInspection::Found(_) => return TerminationDecision::SkipIdentityMismatch,
        ProcessInspection::NotFound => return TerminationDecision::SkipProcessNotFound,
        ProcessInspection::Unavailable(_) => {
            return TerminationDecision::SkipProcessInspectionUnavailable;
        }
    }

    let recorded_owner = record.owner.as_ref().expect("owner was checked above");
    match owner {
        ProcessInspection::Found(observed) if recorded_owner.identifies(observed) => {
            return TerminationDecision::SkipOwnerStillRunning;
        }
        ProcessInspection::Unavailable(_) => {
            return TerminationDecision::SkipOwnerInspectionUnavailable;
        }
        ProcessInspection::Found(_) | ProcessInspection::NotFound => {}
    }

    let Some(listener_pids) = listener_pids else {
        return TerminationDecision::SkipListenerInspectionUnavailable;
    };
    if !listener_pids.contains(&record.process.pid) {
        return TerminationDecision::SkipRecordedProcessIsNotListener;
    }

    TerminationDecision::TerminateOwnedOrphan
}

pub(crate) fn current_process_fingerprint() -> Result<ProcessFingerprint, String> {
    match inspect_process(std::process::id()) {
        ProcessInspection::Found(identity) => Ok(identity),
        ProcessInspection::NotFound => {
            Err("current desktop process could not be found".to_string())
        }
        ProcessInspection::Unavailable(reason) => Err(reason),
    }
}

pub(crate) fn write_owned_process_record(
    root: &Path,
    role: &str,
    pid: u32,
    owner: Option<&ProcessFingerprint>,
) -> Result<OwnedProcessRecord, String> {
    let process = match inspect_process(pid) {
        ProcessInspection::Found(process) => process,
        ProcessInspection::NotFound => {
            return Err(format!(
                "cannot record {role} process {pid}: process is not running"
            ));
        }
        ProcessInspection::Unavailable(reason) => {
            return Err(format!("cannot record {role} process {pid}: {reason}"));
        }
    };
    let record = OwnedProcessRecord {
        version: PROCESS_RECORD_VERSION,
        role: role.to_string(),
        process,
        owner: owner.cloned(),
    };
    let encoded = serde_json::to_vec_pretty(&record)
        .map_err(|err| format!("failed to encode {role} ownership record: {err}"))?;
    let path = pid_file(root, role);
    let parent = path
        .parent()
        .ok_or_else(|| format!("ownership record has no parent: {}", path.display()))?;
    fs::create_dir_all(parent)
        .map_err(|err| format!("failed to create {}: {err}", parent.display()))?;
    let temporary_path = path.with_extension("pid.tmp");
    fs::write(&temporary_path, encoded)
        .map_err(|err| format!("failed to write {}: {err}", temporary_path.display()))?;
    if path.exists() {
        fs::remove_file(&path)
            .map_err(|err| format!("failed to replace {}: {err}", path.display()))?;
    }
    fs::rename(&temporary_path, &path)
        .map_err(|err| format!("failed to install {}: {err}", path.display()))?;
    Ok(record)
}

pub(crate) fn read_owned_process_record(
    root: &Path,
    role: &str,
) -> Result<Option<OwnedProcessRecord>, String> {
    let path = pid_file(root, role);
    let encoded = match fs::read(&path) {
        Ok(encoded) => encoded,
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(err) => return Err(format!("failed to read {}: {err}", path.display())),
    };
    serde_json::from_slice(&encoded)
        .map(Some)
        .map_err(|err| format!("invalid ownership record {}: {err}", path.display()))
}

fn normalize_executable(value: &str) -> String {
    value
        .strip_prefix(r"\\?\")
        .unwrap_or(value)
        .replace('/', r"\")
        .to_lowercase()
}

#[cfg(windows)]
pub(crate) fn inspect_process(pid: u32) -> ProcessInspection {
    use windows::Win32::{
        Foundation::{CloseHandle, ERROR_INVALID_PARAMETER, WIN32_ERROR},
        System::Threading::{OpenProcess, PROCESS_QUERY_LIMITED_INFORMATION},
    };

    if pid == 0 {
        return ProcessInspection::NotFound;
    }
    let handle = match unsafe { OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) } {
        Ok(handle) => handle,
        Err(err) if WIN32_ERROR::from_error(&err) == Some(ERROR_INVALID_PARAMETER) => {
            return ProcessInspection::NotFound;
        }
        Err(err) => {
            return ProcessInspection::Unavailable(format!(
                "failed to open process {pid} for identity verification: {err}"
            ));
        }
    };

    let result = unsafe { fingerprint_from_handle(handle, pid) };
    unsafe {
        let _ = CloseHandle(handle);
    }
    match result {
        Ok(identity) => ProcessInspection::Found(identity),
        Err(reason) => ProcessInspection::Unavailable(reason),
    }
}

#[cfg(windows)]
unsafe fn fingerprint_from_handle(
    handle: windows::Win32::Foundation::HANDLE,
    pid: u32,
) -> Result<ProcessFingerprint, String> {
    use windows::core::PWSTR;
    use windows::Win32::{
        Foundation::FILETIME,
        System::Threading::{GetProcessTimes, QueryFullProcessImageNameW, PROCESS_NAME_FORMAT},
    };

    let mut creation_time = FILETIME::default();
    let mut exit_time = FILETIME::default();
    let mut kernel_time = FILETIME::default();
    let mut user_time = FILETIME::default();
    unsafe {
        GetProcessTimes(
            handle,
            &mut creation_time,
            &mut exit_time,
            &mut kernel_time,
            &mut user_time,
        )
    }
    .map_err(|err| format!("failed to read process {pid} creation time: {err}"))?;

    let mut executable_buffer = vec![0_u16; 32_768];
    let mut executable_length = executable_buffer.len() as u32;
    unsafe {
        QueryFullProcessImageNameW(
            handle,
            PROCESS_NAME_FORMAT(0),
            PWSTR(executable_buffer.as_mut_ptr()),
            &mut executable_length,
        )
    }
    .map_err(|err| format!("failed to read process {pid} executable: {err}"))?;
    Ok(ProcessFingerprint {
        pid,
        executable: String::from_utf16_lossy(&executable_buffer[..executable_length as usize]),
        creation_time_100ns: ((creation_time.dwHighDateTime as u64) << 32)
            | creation_time.dwLowDateTime as u64,
    })
}

#[cfg(windows)]
pub(crate) fn terminate_process_if_matches(
    expected: &ProcessFingerprint,
) -> Result<VerifiedTermination, String> {
    use windows::Win32::{
        Foundation::{
            CloseHandle, ERROR_INVALID_PARAMETER, WAIT_FAILED, WAIT_OBJECT_0, WAIT_TIMEOUT,
            WIN32_ERROR,
        },
        System::Threading::{
            OpenProcess, TerminateProcess, WaitForSingleObject, PROCESS_ACCESS_RIGHTS,
            PROCESS_QUERY_LIMITED_INFORMATION, PROCESS_TERMINATE,
        },
    };

    const PROCESS_SYNCHRONIZE: PROCESS_ACCESS_RIGHTS = PROCESS_ACCESS_RIGHTS(0x0010_0000);
    let access = PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE | PROCESS_SYNCHRONIZE;
    let handle = match unsafe { OpenProcess(access, false, expected.pid) } {
        Ok(handle) => handle,
        Err(err) if WIN32_ERROR::from_error(&err) == Some(ERROR_INVALID_PARAMETER) => {
            return Ok(VerifiedTermination::ProcessNotFound);
        }
        Err(err) => {
            return Err(format!(
                "failed to open verified process {} for termination: {err}",
                expected.pid
            ));
        }
    };
    let result = unsafe {
        match fingerprint_from_handle(handle, expected.pid) {
            Ok(observed) if expected.identifies(&observed) => {
                TerminateProcess(handle, 1).map_err(|err| {
                    format!("failed to terminate process {}: {err}", expected.pid)
                })?;
                let wait_result = WaitForSingleObject(
                    handle,
                    PROCESS_STOP_TIMEOUT.as_millis().min(u32::MAX as u128) as u32,
                );
                if wait_result == WAIT_OBJECT_0 {
                    Ok(VerifiedTermination::Terminated)
                } else if wait_result == WAIT_TIMEOUT {
                    Err(format!(
                        "process {} termination was requested but exit was not confirmed within {:?}",
                        expected.pid, PROCESS_STOP_TIMEOUT
                    ))
                } else if wait_result == WAIT_FAILED {
                    Err(format!(
                        "failed to wait for terminated process {}",
                        expected.pid
                    ))
                } else {
                    Err(format!(
                        "unexpected wait result {} for terminated process {}",
                        wait_result.0, expected.pid
                    ))
                }
            }
            Ok(_) => Ok(VerifiedTermination::IdentityMismatch),
            Err(err) => Err(err),
        }
    };
    unsafe {
        let _ = CloseHandle(handle);
    }
    result
}

#[cfg(not(windows))]
pub(crate) fn terminate_process_if_matches(
    _expected: &ProcessFingerprint,
) -> Result<VerifiedTermination, String> {
    Err("verified PID cleanup is only supported by the Windows desktop build".to_string())
}

#[cfg(not(windows))]
pub(crate) fn inspect_process(_pid: u32) -> ProcessInspection {
    ProcessInspection::Unavailable(
        "process identity inspection is only supported by the Windows desktop build".to_string(),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fingerprint(pid: u32, executable: &str, creation_time_100ns: u64) -> ProcessFingerprint {
        ProcessFingerprint {
            pid,
            executable: executable.to_string(),
            creation_time_100ns,
        }
    }

    fn owned_record() -> OwnedProcessRecord {
        OwnedProcessRecord {
            version: PROCESS_RECORD_VERSION,
            role: "backend".to_string(),
            process: fingerprint(4100, r"C:\envs\archivesystem\python.exe", 100),
            owner: Some(fingerprint(
                3100,
                r"C:\ArchiveSystem\archivesystem-desktop.exe",
                90,
            )),
        }
    }

    #[test]
    fn untracked_listener_never_authorizes_termination() {
        let observed =
            ProcessInspection::Found(fingerprint(9999, r"C:\other\dummy-listener.exe", 400));
        let decision = decide_owned_orphan_termination(
            "backend",
            None,
            &observed,
            &ProcessInspection::NotFound,
            Some(&[9999]),
        );
        assert_eq!(decision, TerminationDecision::SkipUntracked);
    }

    #[test]
    fn stale_record_with_reused_pid_never_authorizes_termination() {
        let record = owned_record();
        let reused_pid = ProcessInspection::Found(fingerprint(
            record.process.pid,
            &record.process.executable,
            record.process.creation_time_100ns + 1,
        ));
        let decision = decide_owned_orphan_termination(
            "backend",
            Some(&record),
            &reused_pid,
            &ProcessInspection::NotFound,
            Some(&[record.process.pid]),
        );
        assert_eq!(decision, TerminationDecision::SkipIdentityMismatch);
    }

    #[test]
    fn exact_tracked_orphan_listener_authorizes_termination() {
        let record = owned_record();
        let observed = ProcessInspection::Found(record.process.clone());
        let decision = decide_owned_orphan_termination(
            "backend",
            Some(&record),
            &observed,
            &ProcessInspection::NotFound,
            Some(&[record.process.pid]),
        );
        assert_eq!(decision, TerminationDecision::TerminateOwnedOrphan);
    }

    #[test]
    fn live_desktop_owner_prevents_stale_cleanup() {
        let record = owned_record();
        let observed = ProcessInspection::Found(record.process.clone());
        let owner = ProcessInspection::Found(record.owner.clone().expect("test owner"));
        let decision = decide_owned_orphan_termination(
            "backend",
            Some(&record),
            &observed,
            &owner,
            Some(&[record.process.pid]),
        );
        assert_eq!(decision, TerminationDecision::SkipOwnerStillRunning);
    }
}
