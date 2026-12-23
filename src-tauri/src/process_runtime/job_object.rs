use std::process::Child;

#[cfg(windows)]
use std::os::windows::io::AsRawHandle;
#[cfg(windows)]
use windows::Win32::{
    Foundation::{CloseHandle, HANDLE},
    System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    },
};

#[cfg(windows)]
pub(crate) fn create_kill_on_close_job() -> Option<isize> {
    unsafe {
        let job = CreateJobObjectW(None, None).ok()?;
        let mut info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const _,
            std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        )
        .is_err()
        {
            let _ = CloseHandle(job);
            return None;
        }
        Some(job.0 as isize)
    }
}

#[cfg(not(windows))]
pub(crate) fn create_kill_on_close_job() -> Option<isize> {
    None
}

#[cfg(windows)]
pub(crate) fn assign_child_to_job(job_handle: Option<isize>, child: &Child) {
    let Some(job_handle) = job_handle else {
        return;
    };
    unsafe {
        let _ =
            AssignProcessToJobObject(HANDLE(job_handle as *mut _), HANDLE(child.as_raw_handle()));
    }
}

#[cfg(not(windows))]
pub(crate) fn assign_child_to_job(_job_handle: Option<isize>, _child: &Child) {}

#[cfg(windows)]
pub(crate) fn close_job_handle(job_handle: isize) {
    unsafe {
        let _ = CloseHandle(HANDLE(job_handle as *mut _));
    }
}

#[cfg(not(windows))]
pub(crate) fn close_job_handle(_job_handle: isize) {}
