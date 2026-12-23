use serde_json::{json, Value};
use std::{
    env,
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    thread,
    time::{Duration, Instant},
};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x08000000;

pub(super) fn spawn_mpv(
    root: &Path,
    hwnd: isize,
    pipe_name: &str,
    source_path: &Path,
) -> Result<Child, String> {
    let mpv_exe = find_mpv_exe(root)?;
    let hwdec = env::var("ARCHIVE_MPV_HWDEC").unwrap_or_else(|_| "auto-safe".to_string());
    let gpu_api = env::var("ARCHIVE_MPV_GPU_API").unwrap_or_else(|_| default_gpu_api());
    let vo = env::var("ARCHIVE_MPV_VO").unwrap_or_else(|_| default_vo());
    let use_config = env::var("ARCHIVE_MPV_USE_CONFIG")
        .map(|value| value == "1" || value.eq_ignore_ascii_case("true"))
        .unwrap_or(false);
    let log_paths = prepare_mpv_logs(root, &mpv_exe, source_path, &vo, &gpu_api, &hwdec)?;
    let mut command = Command::new(&mpv_exe);
    #[cfg(windows)]
    command.creation_flags(CREATE_NO_WINDOW);
    command.arg("--no-terminal");
    if !use_config {
        command.arg("--no-config");
    }
    command
        .arg("--idle=yes")
        .arg("--force-window=yes")
        .arg("--keep-open=yes")
        .arg("--osc=no")
        .arg("--input-default-bindings=no")
        .arg("--profile=high-quality")
        .arg("--msg-level=all=v")
        .arg(format!("--log-file={}", log_paths.mpv_log.display()))
        .arg(format!("--vo={vo}"))
        .arg(format!("--hwdec={hwdec}"))
        .arg(format!("--gpu-api={gpu_api}"))
        .arg(format!("--wid={hwnd}"))
        .arg(format!("--input-ipc-server={pipe_name}"))
        .arg(source_path)
        .stdout(Stdio::from(
            log_paths
                .stdio
                .try_clone()
                .map_err(|err| format!("Unable to clone mpv log: {err}"))?,
        ))
        .stderr(Stdio::from(log_paths.stdio));
    command
        .spawn()
        .map_err(|err| format!("Unable to start mpv: {err}"))
}

#[cfg(windows)]
fn default_vo() -> String {
    "gpu-next".to_string()
}

#[cfg(not(windows))]
fn default_vo() -> String {
    "gpu-next".to_string()
}

#[cfg(windows)]
fn default_gpu_api() -> String {
    "d3d11".to_string()
}

#[cfg(not(windows))]
fn default_gpu_api() -> String {
    "auto".to_string()
}

struct MpvLogFiles {
    mpv_log: PathBuf,
    stdio: File,
}

fn prepare_mpv_logs(
    root: &Path,
    mpv_exe: &Path,
    source_path: &Path,
    vo: &str,
    gpu_api: &str,
    hwdec: &str,
) -> Result<MpvLogFiles, String> {
    let log_dir = root.join("archive_data").join("logs");
    fs::create_dir_all(&log_dir)
        .map_err(|err| format!("Unable to create mpv log directory: {err}"))?;
    let mpv_log = log_dir.join("mpv-native.log");
    let launch_log = log_dir.join("mpv-native-launch.log");
    let mut stdio = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&launch_log)
        .map_err(|err| format!("Unable to open mpv launch log: {err}"))?;
    let _ = writeln!(
        stdio,
        "\n--- mpv launch ---\nexe={}\nsource={}\nvo={vo}\ngpu_api={gpu_api}\nhwdec={hwdec}\nmpv_log={}",
        mpv_exe.display(),
        source_path.display(),
        mpv_log.display()
    );
    Ok(MpvLogFiles { mpv_log, stdio })
}

fn find_mpv_exe(root: &Path) -> Result<PathBuf, String> {
    if let Ok(dir) = env::var("ARCHIVE_MPV_DIR") {
        let candidate = PathBuf::from(dir).join("mpv.exe");
        if candidate.exists() {
            return Ok(candidate);
        }
    }
    let candidate = root.join("tools").join("mpv").join("mpv.exe");
    if candidate.exists() {
        return Ok(candidate);
    }
    Err(format!(
        "未找到 mpv.exe，请运行 scripts\\windows\\setup.ps1 或设置 ARCHIVE_MPV_DIR。期望路径: {}",
        candidate.display()
    ))
}

pub(super) fn wait_for_ipc(pipe_name: Option<&str>, timeout: Duration) -> Result<(), String> {
    let started = Instant::now();
    while started.elapsed() < timeout {
        if send_command(pipe_name, json!(["get_property", "mpv-version"])).is_ok() {
            return Ok(());
        }
        thread::sleep(Duration::from_millis(120));
    }
    Err("mpv IPC did not become ready".to_string())
}

pub(super) fn set_property(
    pipe_name: Option<&str>,
    name: &str,
    value: Value,
) -> Result<Value, String> {
    send_command(pipe_name, json!(["set_property", name, value]))
}

pub(super) fn get_property(pipe_name: Option<&str>, name: &str) -> Result<Value, String> {
    let response = send_command(pipe_name, json!(["get_property", name]))?;
    Ok(response.get("data").cloned().unwrap_or(Value::Null))
}

pub(super) fn get_property_seconds_ms(pipe_name: Option<&str>, name: &str) -> Option<u64> {
    get_property(pipe_name, name)
        .ok()
        .and_then(|value| value.as_f64())
        .filter(|value| value.is_finite() && *value >= 0.0)
        .map(|value| (value * 1000.0).round() as u64)
}

pub(super) fn send_command(pipe_name: Option<&str>, command: Value) -> Result<Value, String> {
    let Some(pipe_name) = pipe_name else {
        return Err("mpv IPC is not initialized".to_string());
    };
    let request = json!({ "command": command, "request_id": 1 });
    let mut pipe = OpenOptions::new()
        .read(true)
        .write(true)
        .open(pipe_name)
        .map_err(|err| format!("Unable to connect mpv IPC: {err}"))?;
    pipe.write_all(request.to_string().as_bytes())
        .and_then(|_| pipe.write_all(b"\n"))
        .map_err(|err| format!("Unable to write mpv IPC: {err}"))?;
    let mut buffer = [0_u8; 8192];
    let size = pipe
        .read(&mut buffer)
        .map_err(|err| format!("Unable to read mpv IPC: {err}"))?;
    let text = String::from_utf8_lossy(&buffer[..size]);
    let line = text.lines().next().unwrap_or("{}");
    let value: Value =
        serde_json::from_str(line).map_err(|err| format!("Invalid mpv IPC response: {err}"))?;
    if value
        .get("error")
        .and_then(|item| item.as_str())
        .unwrap_or("success")
        != "success"
    {
        return Err(value["error"]
            .as_str()
            .unwrap_or("mpv command failed")
            .to_string());
    }
    Ok(value)
}
