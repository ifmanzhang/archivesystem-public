use std::{
    fs::{self, OpenOptions},
    io::Write,
    path::{Path, PathBuf},
    thread,
    time::{Duration, SystemTime, UNIX_EPOCH},
};

pub(crate) fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("src-tauri must live under the repository root")
        .to_path_buf()
}

pub(crate) fn run_dir(root: &Path) -> PathBuf {
    root.join("archive_data").join("run")
}

pub(crate) fn logs_dir(root: &Path) -> PathBuf {
    root.join("archive_data").join("logs")
}

fn timestamp_ms() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_millis())
        .unwrap_or_default()
}

pub(crate) fn pid_file(root: &Path, name: &str) -> PathBuf {
    run_dir(root).join(format!("{name}.pid"))
}

pub(crate) fn remove_pid_file(root: &Path, name: &str) {
    let _ = fs::remove_file(pid_file(root, name));
}

pub(crate) fn append_shutdown_log(root: &Path, message: impl AsRef<str>) {
    let dir = logs_dir(root);
    let _ = fs::create_dir_all(&dir);
    if let Ok(mut file) = OpenOptions::new()
        .create(true)
        .append(true)
        .open(dir.join("desktop-shutdown.log"))
    {
        let _ = writeln!(file, "{} {}", timestamp_ms(), message.as_ref());
    }
}

pub(crate) fn heartbeat_path(root: &Path) -> PathBuf {
    run_dir(root).join("desktop.heartbeat")
}

pub(crate) fn write_desktop_heartbeat(root: &Path) {
    let dir = run_dir(root);
    let _ = fs::create_dir_all(&dir);
    let _ = fs::write(heartbeat_path(root), timestamp_ms().to_string());
}

pub(crate) fn start_desktop_heartbeat(root: PathBuf) {
    thread::spawn(move || loop {
        write_desktop_heartbeat(&root);
        thread::sleep(Duration::from_secs(2));
    });
}
